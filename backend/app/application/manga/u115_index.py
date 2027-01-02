"""115 云书架本地索引：低频防风控抓取已配置的漫画目录，供云书架与 3D 书架零请求展示。"""

from __future__ import annotations

import hashlib
import json
import random
import sqlite3
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pytz

from app.application.manga.parser import (
    IMAGE_EXTENSIONS,
    MANGA_ARCHIVE_EXTENSIONS,
    natural_sort_key,
    parse_manga_path,
)
from app.application.manga.progress import TaskInterrupted, checkpoint
from app.application.manga.settings import MangaSettings, U115MangaDir, get_manga_config_dir, load_manga_settings
from app.application.manga.shelf_matching import clamp_bay_index, classify_bay, parse_bay_rules
from app.application.manga.u115_cover import cached_cover_url, cover_path
from app.application.storage import StorageHelper
from app.chain.storage import StorageChain
from app.runtime.log import logger
from app.schemas.file import FileItem

# 单次索引最大目录列举次数与连续错误熔断阈值，防止误配根目录触发 115 风控。
MAX_REQUESTS_PER_RUN = 500
MAX_CONSECUTIVE_ERRORS = 3
_IGNORED_DIRS = frozenset({"@eadir", "#recycle", ".trashes", ".git", "__macosx", "lost+found", ".stfolder"})

_state_lock = threading.Lock()
_sleep_fn = time.sleep


def cloud_id(value: str) -> int:
    """与 115 云书架阅读接口保持一致的 52 位标识。"""
    return int(hashlib.sha256(value.encode()).hexdigest()[:13], 16) or 1


def u115_account() -> tuple[str, str]:
    """返回首个 115 存储引用及账号隔离标识。"""
    storage = StorageHelper().get_storage("u115")
    if not storage or storage.type != "u115":
        return "u115", ""
    conf = storage.config or {}
    reference = storage.id or "u115"
    if not conf.get("refresh_token"):
        return reference, ""
    return reference, str(conf.get("reader_scope") or conf.get("user_id") or reference)


@contextmanager
def _store() -> Iterator[sqlite3.Connection]:
    """打开独立的 115 索引 SQLite 库，短连接避免跨线程共享。"""
    path = get_manga_config_dir() / "manga-u115-index.sqlite3"
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS index_series (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                root_cid TEXT NOT NULL,
                root_name TEXT NOT NULL,
                folder_cid TEXT NOT NULL,
                title TEXT NOT NULL,
                raw_name TEXT NOT NULL,
                path TEXT NOT NULL,
                author TEXT,
                year INTEGER,
                tags TEXT NOT NULL DEFAULT '[]',
                book_count INTEGER NOT NULL DEFAULT 0,
                picture_count INTEGER NOT NULL DEFAULT 0,
                total_size INTEGER NOT NULL DEFAULT 0,
                first_book_id INTEGER,
                first_book_cid TEXT,
                updated_at REAL NOT NULL,
                indexed_at REAL NOT NULL,
                UNIQUE(scope, root_cid, folder_cid, raw_name)
            );
            CREATE INDEX IF NOT EXISTS ix_u115_series_scope_updated
                ON index_series(scope, updated_at DESC, id DESC);
            CREATE INDEX IF NOT EXISTS ix_u115_series_scope_root
                ON index_series(scope, root_cid);

            CREATE TABLE IF NOT EXISTS index_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                series_id INTEGER NOT NULL,
                root_cid TEXT NOT NULL,
                book_id INTEGER NOT NULL,
                file_id TEXT NOT NULL,
                parent_cid TEXT NOT NULL,
                name TEXT NOT NULL,
                title TEXT NOT NULL,
                kind TEXT NOT NULL,
                size INTEGER NOT NULL DEFAULT 0,
                modify_time REAL,
                sort_order INTEGER NOT NULL DEFAULT 0,
                UNIQUE(scope, parent_cid, book_id)
            );
            CREATE INDEX IF NOT EXISTS ix_u115_items_series
                ON index_items(series_id, sort_order, id);

            CREATE TABLE IF NOT EXISTS index_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        yield db


def _get_meta(db: sqlite3.Connection, key: str, default: str = "") -> str:
    row = db.execute("SELECT value FROM index_meta WHERE key=?", (key,)).fetchone()
    return str(row["value"]) if row else default


def _set_meta(db: sqlite3.Connection, values: dict[str, Any]) -> None:
    for key, val in values.items():
        text = json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
        db.execute(
            "INSERT INTO index_meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, text),
        )


def _load_json_meta(db: sqlite3.Connection, key: str, fallback: Any) -> Any:
    raw = _get_meta(db, key, "")
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback


def prune_removed_roots(scope: str, active_cids: set[str]) -> int:
    """清理已从配置中移除的旧漫画目录索引记录，不访问 115 接口。"""
    if not scope:
        return 0
    removed = 0
    with _store() as db:
        existing_roots = [
            str(r[0])
            for r in db.execute(
                "SELECT DISTINCT root_cid FROM index_series WHERE scope=?", (scope,)
            ).fetchall()
        ]
        for stale in existing_roots:
            if stale not in active_cids:
                db.execute("DELETE FROM index_items WHERE scope=? AND root_cid=?", (scope, stale))
                db.execute("DELETE FROM index_series WHERE scope=? AND root_cid=?", (scope, stale))
                removed += 1
    return removed


def clear_index(scope: str | None = None) -> None:
    """清理指定账号或全部 115 本地索引（断开授权时调用）。"""
    with _store() as db:
        if scope:
            db.execute("DELETE FROM index_items WHERE scope=?", (scope,))
            db.execute("DELETE FROM index_series WHERE scope=?", (scope,))
        else:
            db.execute("DELETE FROM index_items")
            db.execute("DELETE FROM index_series")
        _set_meta(
            db,
            {
                "last_sync_at": "",
                "last_sync_day": "",
                "last_sync_status": "idle",
                "last_sync_error": "",
                "last_sync_requests": "0",
                "last_sync_failures": [],
            },
        )


def get_index_status(scope: str | None = None) -> dict[str, Any]:
    """返回本地索引统计与上次同步元信息，不访问 115 接口。"""
    settings = load_manga_settings()
    if scope is None:
        _, scope = u115_account()
    with _store() as db:
        if scope:
            row = db.execute(
                "SELECT COUNT(*) AS series_count, "
                "COALESCE(SUM(book_count), 0) AS book_count, "
                "COALESCE(SUM(total_size), 0) AS total_size "
                "FROM index_series WHERE scope=?",
                (scope,),
            ).fetchone()
        else:
            row = None
        last_sync_raw = _get_meta(db, "last_sync_at", "")
        last_sync_at = float(last_sync_raw) if last_sync_raw else None
        last_status = _get_meta(db, "last_sync_status", "idle")
        last_error = _get_meta(db, "last_sync_error", "")
        last_day = _get_meta(db, "last_sync_day", "")
        last_requests = int(_get_meta(db, "last_sync_requests", "0") or 0)
        failures = _load_json_meta(db, "last_sync_failures", [])
    return {
        "configured_dirs": [item.model_dump() for item in settings.u115_manga_dirs],
        "auto_enabled": settings.u115_index_auto_enabled,
        "hour": settings.u115_index_hour,
        "minute": settings.u115_index_minute,
        "request_delay_ms": settings.u115_index_request_delay_ms,
        "max_depth": settings.u115_index_max_depth,
        "series_count": int(row["series_count"]) if row else 0,
        "book_count": int(row["book_count"]) if row else 0,
        "total_size": int(row["total_size"]) if row else 0,
        "last_sync_at": last_sync_at,
        "last_sync_day": last_day,
        "last_sync_status": last_status,
        "last_sync_error": last_error or None,
        "last_sync_requests": last_requests,
        "failures": failures if isinstance(failures, list) else [],
    }


def _serialize_series_row(row: sqlite3.Row) -> dict[str, Any]:
    try:
        tags = json.loads(row["tags"] or "[]")
    except (TypeError, ValueError):
        tags = []
    return {
        "id": int(row["id"]),
        "cover_url": cached_cover_url(cover_path(row["scope"], dict(row))),
        "root_cid": str(row["root_cid"]),
        "root_name": str(row["root_name"]),
        "folder_cid": str(row["folder_cid"]),
        "title": str(row["title"]),
        "raw_name": str(row["raw_name"]),
        "path": str(row["path"]),
        "author": row["author"] or "",
        "year": int(row["year"]) if row["year"] is not None else None,
        "tags": tags if isinstance(tags, list) else [],
        "book_count": int(row["book_count"]),
        "picture_count": int(row["picture_count"]),
        "total_size": int(row["total_size"]),
        "first_book_id": int(row["first_book_id"]) if row["first_book_id"] is not None else None,
        "first_book_cid": str(row["first_book_cid"] or row["folder_cid"]),
        "updated_at": float(row["updated_at"]),
        "indexed_at": float(row["indexed_at"]),
    }


def _latest_progress_by_book(progress_rows: Sequence[Mapping[str, Any]] | None) -> dict[int, dict[str, Any]]:
    """
    从进度记录中提取 115 条目（``created == 0.0``）的最新阅读状态。

    :param progress_rows: 由接口层传入的负值用户进度记录，按更新时间倒序排列
    :return: 以 ``book_id`` 为键的最新进度映射
    """
    result: dict[int, dict[str, Any]] = {}
    if not progress_rows:
        return result
    for row in progress_rows:
        if float(row["created"]) != 0.0:
            continue
        book_id = int(row["item"])
        if book_id in result:
            continue
        page = int(row["page"] or 0)
        total = int(row["total"] or 0)
        finished = bool(row["finished"])
        ratio = 1.0 if finished else (round(min(1.0, max(0.0, page / total)), 4) if total > 0 else 0.0)
        result[book_id] = {
            "page": page,
            "total": total,
            "finished": finished,
            "updated": float(row["updated"] or 0.0),
            "progress": ratio,
        }
    return result


def _series_reading_meta(
    db: sqlite3.Connection,
    scope: str,
    series_ids: Sequence[int],
    progress_by_book: Mapping[int, Mapping[str, Any]],
) -> dict[int, dict[str, Any]]:
    """
    将 115 条目进度汇总到系列维度，计算完读状态与最近阅读时间。

    :param db: 本地 115 索引连接
    :param scope: 账号隔离标识
    :param series_ids: 待汇总的系列编号列表
    :param progress_by_book: 以 ``book_id`` 为键的最新进度映射
    :return: 以 ``series_id`` 为键的阅读汇总信息
    """
    if not series_ids:
        return {}
    items_by_series: dict[int, list[int]] = {}
    rows = db.execute(
        "SELECT series_id, book_id FROM index_items WHERE scope=? AND series_id IN (SELECT value FROM json_each(?))",
        (scope, json.dumps([int(sid) for sid in series_ids])),
    ).fetchall()
    for row in rows:
        items_by_series.setdefault(int(row["series_id"]), []).append(int(row["book_id"]))
    meta: dict[int, dict[str, Any]] = {}
    for sid in series_ids:
        book_ids = items_by_series.get(int(sid), [])
        readable_count = len(book_ids)
        finished_count = 0
        latest_updated: float | None = None
        latest_progress: float | None = None
        has_progress = False
        for bid in book_ids:
            entry = progress_by_book.get(bid)
            if not entry:
                continue
            has_progress = True
            if entry["finished"]:
                finished_count += 1
            updated = float(entry["updated"])
            if latest_updated is None or updated > latest_updated:
                latest_updated = updated
                latest_progress = float(entry["progress"])
        if readable_count > 0 and finished_count >= readable_count:
            read_state = "completed"
        elif has_progress:
            read_state = "reading"
        else:
            read_state = "unread"
        meta[int(sid)] = {
            "read_state": read_state,
            "finished_count": finished_count,
            "readable_count": readable_count,
            "last_read_at": latest_updated,
            "progress": latest_progress,
        }
    return meta


def list_indexed_series(
    scope: str,
    *,
    q: str = "",
    root_cid: str = "",
    sort: str = "updated_at",
    page: int = 1,
    count: int = 24,
    ids: list[int] | None = None,
    shelf_filter: str | None = None,
    category: int | None = None,
    rules: str | None = None,
    default_bay: int = 0,
    with_facets: bool = False,
    progress_rows: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    从本地 SQLite 索引分页查询 115 漫画系列，绝不触发网盘请求。

    支持按编号列表、阅读状态、未刮削（无缓存封面）、自定义分区规则筛选以及分面统计。

    :param scope: 账号隔离标识
    :param q: 书名、目录名、作者或路径关键词
    :param root_cid: 根目录编号过滤
    :param sort: 排序键（updated_at/title/size/books/indexed_at/last_read/random）
    :param page: 页码，从 1 开始
    :param count: 每页条数，1 至 100
    :param ids: 可选的索引系列编号列表
    :param shelf_filter: 筛选状态（all/unread/reading/completed/unscraped）
    :param category: 可选分区筛选（0..3）
    :param rules: JSON 数组格式的 4 分区关键词规则
    :param default_bay: 未命中关键词时的默认分区（0..3）
    :param with_facets: 为 True 时在基础筛选集上返回各分区与状态计数
    :param progress_rows: 可选的 115 负值用户进度记录，用于阅读状态筛选和排序
    :return: 分页系列列表、总数与可选分面统计
    """
    safe_page = max(1, int(page))
    safe_count = max(1, min(100, int(count)))
    if not scope:
        payload: dict[str, Any] = {"items": [], "total": 0, "page": safe_page, "count": safe_count}
        if with_facets:
            payload["facets"] = {"bays": [0, 0, 0, 0], "unscraped": 0, "reading": 0, "completed": 0, "unread": 0}
        return payload

    clauses = ["scope=?"]
    params: list[Any] = [scope]
    keyword = q.strip()
    if keyword:
        like = f"%{keyword}%"
        clauses.append("(title LIKE ? OR raw_name LIKE ? OR COALESCE(author, '') LIKE ? OR path LIKE ?)")
        params.extend([like, like, like, like])
    root = root_cid.strip()
    if root:
        clauses.append("root_cid=?")
        params.append(root)
    if ids is not None:
        if not ids:
            payload = {"items": [], "total": 0, "page": safe_page, "count": safe_count}
            if with_facets:
                payload["facets"] = {"bays": [0, 0, 0, 0], "unscraped": 0, "reading": 0, "completed": 0, "unread": 0}
            return payload
        clauses.append("id IN (SELECT value FROM json_each(?))")
        params.append(json.dumps([int(sid) for sid in ids]))

    where = " AND ".join(clauses)
    order_map = {
        "updated_at": "updated_at DESC, id DESC",
        "title": "title COLLATE NOCASE ASC, id ASC",
        "size": "total_size DESC, id DESC",
        "books": "book_count DESC, id DESC",
        "indexed_at": "indexed_at DESC, id DESC",
        "random": "RANDOM()",
    }
    parsed_rules = parse_bay_rules(rules)
    safe_default_bay = clamp_bay_index(default_bay)
    active_filter = (shelf_filter or "all").strip().lower()
    needs_full_eval = (
        with_facets
        or active_filter not in ("", "all")
        or category is not None
        or sort == "last_read"
    )
    progress_by_book = _latest_progress_by_book(progress_rows)
    offset = (safe_page - 1) * safe_count

    with _store() as db:
        if not needs_full_eval:
            total = int(db.execute(f"SELECT COUNT(*) FROM index_series WHERE {where}", params).fetchone()[0])
            order = order_map.get(sort, order_map["updated_at"])
            rows = db.execute(
                f"SELECT * FROM index_series WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
                [*params, safe_count, offset],
            ).fetchall()
            serialized = [_serialize_series_row(row) for row in rows]
            read_meta = _series_reading_meta(db, scope, [item["id"] for item in serialized], progress_by_book)
            for item in serialized:
                meta = read_meta.get(item["id"], {})
                item["bay_index"] = classify_bay(
                    item["tags"],
                    item["title"],
                    item["raw_name"],
                    item["path"],
                    rules=parsed_rules,
                    default_bay=safe_default_bay,
                )
                item["last_read_at"] = meta.get("last_read_at")
                item["finished_count"] = int(meta.get("finished_count", 0))
                item["progress"] = meta.get("progress")
            return {"items": serialized, "total": total, "page": safe_page, "count": safe_count}

        all_rows = db.execute(f"SELECT * FROM index_series WHERE {where}", params).fetchall()
        all_items = [_serialize_series_row(row) for row in all_rows]
        read_meta = _series_reading_meta(db, scope, [item["id"] for item in all_items], progress_by_book)

    bays = [0, 0, 0, 0]
    unscraped_count = 0
    state_counts = {"reading": 0, "completed": 0, "unread": 0}
    filtered: list[dict[str, Any]] = []
    for item in all_items:
        bay = classify_bay(
            item["tags"],
            item["title"],
            item["raw_name"],
            item["path"],
            rules=parsed_rules,
            default_bay=safe_default_bay,
        )
        meta = read_meta.get(item["id"], {})
        read_state = str(meta.get("read_state", "unread"))
        is_unscraped = not bool(item["cover_url"])
        item["bay_index"] = bay
        item["last_read_at"] = meta.get("last_read_at")
        item["finished_count"] = int(meta.get("finished_count", 0))
        item["progress"] = meta.get("progress")

        bays[bay] += 1
        if is_unscraped:
            unscraped_count += 1
        if read_state in state_counts:
            state_counts[read_state] += 1

        if category is not None and bay != category:
            continue
        if active_filter == "unscraped" and not is_unscraped:
            continue
        if active_filter in ("unread", "reading", "completed") and read_state != active_filter:
            continue
        filtered.append(item)

    if sort == "title":
        filtered.sort(key=lambda r: (str(r["title"]).lower(), r["id"]))
    elif sort == "size":
        filtered.sort(key=lambda r: (-int(r["total_size"]), -int(r["id"])))
    elif sort == "books":
        filtered.sort(key=lambda r: (-int(r["book_count"]), -int(r["id"])))
    elif sort == "indexed_at":
        filtered.sort(key=lambda r: (-float(r["indexed_at"]), -int(r["id"])))
    elif sort == "last_read":
        filtered.sort(
            key=lambda r: (
                -(float(r["last_read_at"]) if r["last_read_at"] is not None else -1.0),
                -float(r["updated_at"]),
                -int(r["id"]),
            )
        )
    elif sort == "random":
        random.shuffle(filtered)
    else:
        filtered.sort(key=lambda r: (-float(r["updated_at"]), -int(r["id"])))

    result: dict[str, Any] = {
        "items": filtered[offset : offset + safe_count],
        "total": len(filtered),
        "page": safe_page,
        "count": safe_count,
    }
    if with_facets:
        result["facets"] = {
            "bays": bays,
            "unscraped": unscraped_count,
            "reading": state_counts["reading"],
            "completed": state_counts["completed"],
            "unread": state_counts["unread"],
        }
    return result


def get_indexed_recent(
    scope: str,
    progress_rows: Sequence[Mapping[str, Any]],
    *,
    limit: int = 24,
) -> list[dict[str, Any]]:
    """
    将 115 负值用户的阅读进度与本地索引关联，返回最近阅读的 115 系列列表。

    仅返回确实存在 ``created == 0.0`` 阅读记录的系列；未读完的系列优先排列，同组内按最近阅读时间倒序。
    若最新阅读卷已完读且后续存在未完读卷，则在 ``next_item_id`` 与 ``next_title`` 中返回下一卷。

    :param scope: 账号隔离标识
    :param progress_rows: 负值用户全部进度记录，按更新时间倒序
    :param limit: 返回条数上限，默认 24，限制在 1 至 50
    :return: 最近阅读的 115 系列记录列表
    """
    if not scope or not progress_rows:
        return []
    safe_limit = max(1, min(50, int(limit)))
    progress_by_book = _latest_progress_by_book(progress_rows)
    if not progress_by_book:
        return []
    with _store() as db:
        matched_rows = db.execute(
            "SELECT DISTINCT series_id FROM index_items WHERE scope=? AND book_id IN (SELECT value FROM json_each(?))",
            (scope, json.dumps(list(progress_by_book.keys()))),
        ).fetchall()
        series_ids = [int(r["series_id"]) for r in matched_rows]
        if not series_ids:
            return []
        series_rows = db.execute(
            "SELECT * FROM index_series WHERE scope=? AND id IN (SELECT value FROM json_each(?))",
            (scope, json.dumps(series_ids)),
        ).fetchall()
        series_map = {int(r["id"]): _serialize_series_row(r) for r in series_rows}
        item_rows = db.execute(
            """SELECT * FROM index_items WHERE scope=? AND series_id IN (SELECT value FROM json_each(?))
               ORDER BY series_id ASC, sort_order ASC, id ASC""",
            (scope, json.dumps(series_ids)),
        ).fetchall()

    items_by_series: dict[int, list[sqlite3.Row]] = {}
    for row in item_rows:
        items_by_series.setdefault(int(row["series_id"]), []).append(row)

    unfinished: list[dict[str, Any]] = []
    finished_with_next: list[dict[str, Any]] = []
    for sid, items in items_by_series.items():
        series = series_map.get(sid)
        if not series:
            continue
        latest_item: sqlite3.Row | None = None
        latest_prog: dict[str, Any] | None = None
        finished_ids: set[int] = set()
        for item in items:
            bid = int(item["book_id"])
            prog = progress_by_book.get(bid)
            if not prog:
                continue
            if prog["finished"]:
                finished_ids.add(bid)
            if latest_prog is None or prog["updated"] > latest_prog["updated"]:
                latest_prog = prog
                latest_item = item
        if latest_item is None or latest_prog is None:
            continue
        next_item: sqlite3.Row | None = None
        latest_idx = next(
            (idx for idx, it in enumerate(items) if int(it["book_id"]) == int(latest_item["book_id"])),
            -1,
        )
        if latest_idx >= 0:
            for candidate in items[latest_idx + 1 :]:
                if int(candidate["book_id"]) not in finished_ids:
                    next_item = candidate
                    break
        entry = {
            "id": sid,
            "series_id": sid,
            "series": series["title"],
            "book_id": int(latest_item["book_id"]),
            "cid": str(latest_item["parent_cid"]),
            "title": str(latest_item["title"] or latest_item["name"]),
            "cover_url": series["cover_url"],
            "page": int(latest_prog["page"]),
            "total": int(latest_prog["total"]),
            "finished": bool(latest_prog["finished"]),
            "progress": float(latest_prog["progress"]),
            "updated": float(latest_prog["updated"]),
            "finished_count": len(finished_ids),
            "readable_count": len(items),
            "next_item_id": int(next_item["book_id"]) if next_item is not None else None,
            "next_title": str(next_item["title"] or next_item["name"]) if next_item is not None else None,
        }
        if not latest_prog["finished"]:
            unfinished.append(entry)
        elif next_item is not None:
            finished_with_next.append(entry)

    unfinished.sort(key=lambda r: (-float(r["updated"]), -int(r["series_id"])))
    finished_with_next.sort(key=lambda r: (-float(r["updated"]), -int(r["series_id"])))
    return [*unfinished, *finished_with_next][:safe_limit]


def get_indexed_volumes_batch(
    scope: str,
    series_ids: list[int],
    progress_rows: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """
    批量返回 115 索引系列的真实卷册清单及对应阅读进度。

    仅输出真实存在于 ``index_items`` 的条目，绝不凭空生成缺卷占位条目。

    :param scope: 账号隔离标识
    :param series_ids: 目标索引系列编号列表
    :param progress_rows: 可选的负值用户进度记录
    :return: 以系列编号字符串为键的卷册映射
    """
    if not scope or not series_ids:
        return {}
    progress_by_book = _latest_progress_by_book(progress_rows)
    with _store() as db:
        rows = db.execute(
            """SELECT * FROM index_items WHERE scope=? AND series_id IN (SELECT value FROM json_each(?))
               ORDER BY series_id ASC, sort_order ASC, id ASC""",
            (scope, json.dumps([int(sid) for sid in series_ids])),
        ).fetchall()
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        sid = int(row["series_id"])
        bid = int(row["book_id"])
        entry: dict[str, Any] = {
            "id": bid,
            "file_id": str(row["file_id"]),
            "cid": str(row["parent_cid"]),
            "label": str(row["title"] or row["name"]),
            "name": str(row["name"]),
            "kind": str(row["kind"]),
            "size": int(row["size"]),
            "gap": False,
            "disabled": False,
        }
        prog = progress_by_book.get(bid)
        if prog:
            entry["page"] = int(prog["page"])
            entry["total"] = int(prog["total"])
            entry["finished"] = bool(prog["finished"])
            entry["progress"] = float(prog["progress"])
        grouped.setdefault(sid, []).append(entry)
    return {
        str(sid): {"volumes": grouped.get(int(sid), []), "gap_count": 0}
        for sid in series_ids
        if int(sid) in grouped
    }


def get_indexed_series_detail(scope: str, series_id: int) -> dict[str, Any] | None:
    """获取单个索引系列及其中所有可读卷/话，绝不触发网盘请求。"""
    if not scope:
        return None
    with _store() as db:
        series_row = db.execute(
            "SELECT * FROM index_series WHERE id=? AND scope=?",
            (int(series_id), scope),
        ).fetchone()
        if not series_row:
            return None
        item_rows = db.execute(
            "SELECT * FROM index_items WHERE series_id=? AND scope=? ORDER BY sort_order ASC, id ASC",
            (int(series_id), scope),
        ).fetchall()
    items = [
        {
            "id": int(r["book_id"]),
            "file_id": str(r["file_id"]),
            "cid": str(r["parent_cid"]),
            "name": str(r["name"]),
            "title": str(r["title"]),
            "kind": str(r["kind"]),
            "size": int(r["size"]),
            "modify_time": float(r["modify_time"]) if r["modify_time"] is not None else None,
        }
        for r in item_rows
    ]
    return {"series": _serialize_series_row(series_row), "items": items}


def _today_str(tz_name: str | None = None) -> str:
    if tz_name:
        try:
            return datetime.now(pytz.timezone(tz_name)).strftime("%Y-%m-%d")
        except Exception:
            pass
    return datetime.now().strftime("%Y-%m-%d")


def is_daily_sync_due(settings: MangaSettings | None = None, *, tz_name: str | None = None) -> bool:
    """判断今日定时索引更新是否到期（每天最多自动触发一次）。"""
    cfg = settings or load_manga_settings()
    if not cfg.u115_index_auto_enabled or not cfg.u115_manga_dirs:
        return False
    _, scope = u115_account()
    if not scope:
        return False
    now_dt = datetime.now()
    if tz_name:
        try:
            now_dt = datetime.now(pytz.timezone(tz_name))
        except Exception:
            pass
    if (now_dt.hour, now_dt.minute) < (cfg.u115_index_hour, cfg.u115_index_minute):
        return False
    today = now_dt.strftime("%Y-%m-%d")
    with _store() as db:
        last_day = _get_meta(db, "last_sync_day", "")
    return last_day != today


def _split_children(children: list[FileItem]) -> tuple[list[FileItem], list[FileItem], list[FileItem]]:
    """把目录直接子项拆分为：子目录、漫画归档、图片文件。"""
    folders, archives, images = [], [], []
    for item in sorted(children, key=lambda row: natural_sort_key(row.name or "")):
        if not item.fileid or not item.name:
            continue
        name_lower = item.name.lower()
        if item.type == "dir":
            if name_lower.startswith(".") or name_lower in _IGNORED_DIRS:
                continue
            folders.append(item)
        else:
            ext = Path(item.name).suffix.lower()
            if ext in MANGA_ARCHIVE_EXTENSIONS:
                archives.append(item)
            elif ext in IMAGE_EXTENSIONS:
                images.append(item)
    return folders, archives, images


def _book_entry_from_archive(parent_cid: str, item: FileItem, order: int) -> dict[str, Any]:
    return {
        "book_id": cloud_id("file:" + str(item.fileid)),
        "file_id": str(item.fileid),
        "parent_cid": parent_cid,
        "name": item.name or "",
        "title": Path(item.name or "").stem or (item.name or ""),
        "kind": "archive",
        "size": int(item.size or 0),
        "modify_time": float(item.modify_time) if item.modify_time else None,
        "sort_order": order,
    }


def _book_entry_from_pictures(folder_cid: str, folder_name: str, images: list[FileItem], order: int) -> dict[str, Any]:
    latest = max((float(img.modify_time) for img in images if img.modify_time), default=0.0) or None
    return {
        "book_id": cloud_id("dir:" + folder_cid),
        "file_id": folder_cid,
        "parent_cid": folder_cid,
        "name": f"{folder_name} · {len(images)} 页",
        "title": folder_name,
        "kind": "pictures",
        "size": sum(int(img.size or 0) for img in images),
        "modify_time": latest,
        "sort_order": order,
        "picture_count": len(images),
    }


def _parse_series_meta(raw_name: str, rel_path: str = "") -> tuple[str, str, int | None, list[str]]:
    """复用本地解析器提取系列标题、作者、年份和标签提示。"""
    try:
        parsed = parse_manga_path(Path(raw_name), root=None)
        title = (parsed.series_title or raw_name).strip() or raw_name
        return title, (parsed.author_hint or ""), parsed.year_hint, list(parsed.tags_hint or [])
    except Exception:
        return raw_name, "", None, []


class _Crawler:
    """带限流、抖动、请求预算和熔断保护的 115 目录抓取器。"""

    def __init__(self, chain: StorageChain, reference: str, settings: MangaSettings) -> None:
        self.chain = chain
        self.reference = reference
        self.delay_sec = max(0.3, settings.u115_index_request_delay_ms / 1000.0)
        self.max_depth = settings.u115_index_max_depth
        self.min_images = max(1, settings.ingest_min_images)
        self.requests = 0
        self.consecutive_errors = 0
        self.aborted_reason = ""
        self.failures: list[dict[str, str]] = []
        self._first_request = True

    def _pace(self) -> None:
        """每次列举前按配置间隔休眠，并允许任务随时暂停或取消。"""
        if self._first_request:
            self._first_request = False
            return
        jitter = random.uniform(0.85, 1.25)
        remaining = self.delay_sec * jitter
        while remaining > 0:
            step = min(0.25, remaining)
            _sleep_fn(step)
            remaining -= step
            checkpoint(stage="indexing_115", requests=self.requests)

    def list_dir(self, cid: str, display_path: str) -> list[FileItem] | None:
        """严格读取单个目录；超预算或连续失败时触发熔断。"""
        if self.aborted_reason:
            return None
        if self.requests >= MAX_REQUESTS_PER_RUN:
            self.aborted_reason = f"单次请求已达安全上限（{MAX_REQUESTS_PER_RUN} 次），已暂停防止风控"
            return None
        self._pace()
        self.requests += 1
        folder = FileItem(
            storage=self.reference,
            fileid=cid,
            path="/" if cid == "0" else f"/{cid}/",
            type="dir",
        )
        try:
            children = self.chain.list_files_strict(folder)
            self.consecutive_errors = 0
            return children
        except Exception as exc:
            self.consecutive_errors += 1
            self.failures.append({"path": display_path, "cid": cid, "error": str(exc)})
            logger.warning(f"【115 索引】读取目录失败 {display_path} ({cid})：{exc}")
            if self.consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                self.aborted_reason = "115 连续读取失败，已自动熔断保护账号"
            return None

    def scan_root(self, root_dir: U115MangaDir) -> tuple[list[dict[str, Any]], bool]:
        """扫描单个已配置的漫画根目录，返回 (系列列表, 是否完整成功)。"""
        root_path = (root_dir.path or f"/{root_dir.name}").rstrip("/") or "/"
        root_failures_before = len(self.failures)
        root_children = self.list_dir(root_dir.cid, root_path)
        if root_children is None:
            return [], False

        series_records: list[dict[str, Any]] = []
        subfolders, archives, images = _split_children(root_children)

        # 根目录直接放置的归档文件，按解析出的系列名归组。
        if archives:
            grouped: dict[str, list[FileItem]] = {}
            for item in archives:
                title, _, _, _ = _parse_series_meta(Path(item.name or "").stem, item.name or "")
                grouped.setdefault(title, []).append(item)
            for title, items in grouped.items():
                entries = [
                    _book_entry_from_archive(root_dir.cid, item, idx)
                    for idx, item in enumerate(sorted(items, key=lambda r: natural_sort_key(r.name or "")))
                ]
                raw_name = items[0].name or title
                _, author, year, tags = _parse_series_meta(raw_name, raw_name)
                series_records.append(
                    _make_series_record(
                        root_dir=root_dir,
                        folder_cid=root_dir.cid,
                        title=title,
                        raw_name=raw_name,
                        path=f"{root_path}/{title}" if len(items) > 1 else f"{root_path}/{raw_name}",
                        author=author,
                        year=year,
                        tags=tags,
                        items=entries,
                    )
                )

        # 根目录本身是纯图片集。
        if len(images) >= self.min_images and not archives and not subfolders:
            entry = _book_entry_from_pictures(root_dir.cid, root_dir.name, images, 0)
            title, author, year, tags = _parse_series_meta(root_dir.name, root_path)
            series_records.append(
                _make_series_record(
                    root_dir=root_dir,
                    folder_cid=root_dir.cid,
                    title=title,
                    raw_name=root_dir.name,
                    path=root_path,
                    author=author,
                    year=year,
                    tags=tags,
                    items=[entry],
                    picture_count=len(images),
                )
            )

        for folder in subfolders:
            if self.aborted_reason:
                break
            checkpoint(
                stage="indexing_115",
                current_title=folder.name or "",
                requests=self.requests,
                series_found=len(series_records),
            )
            self._visit_folder(
                root_dir=root_dir,
                folder=folder,
                display_path=f"{root_path}/{folder.name}",
                depth=1,
                out=series_records,
            )

        complete = not self.aborted_reason and len(self.failures) == root_failures_before
        return series_records, complete

    def _visit_folder(
        self,
        *,
        root_dir: U115MangaDir,
        folder: FileItem,
        display_path: str,
        depth: int,
        out: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """递归识别漫画系列文件夹与分类目录。

        若返回字典，表示该目录是纯图片卷目录，可供父目录聚合为同一系列。
        """
        cid = str(folder.fileid or "")
        name = folder.name or cid
        if not cid:
            return None
        children = self.list_dir(cid, display_path)
        if children is None:
            return None

        subfolders, archives, images = _split_children(children)
        if depth >= self.max_depth:
            if archives or len(images) >= self.min_images:
                items = [_book_entry_from_archive(cid, item, i) for i, item in enumerate(archives)]
                picture_count = 0
                if len(images) >= self.min_images:
                    items.append(_book_entry_from_pictures(cid, name, images, len(items)))
                    picture_count = len(images)
                title, author, year, tags = _parse_series_meta(name, name)
                out.append(
                    _make_series_record(
                        root_dir=root_dir,
                        folder_cid=cid,
                        title=title,
                        raw_name=name,
                        path=display_path,
                        author=author,
                        year=year,
                        tags=tags,
                        items=items,
                        picture_count=picture_count,
                    )
                )
            return None

        # 情况 1：目录内直接包含漫画归档 -> 作为一个系列；子目录若为纯图片卷也归入该系列。
        if archives:
            items = [_book_entry_from_archive(cid, item, i) for i, item in enumerate(archives)]
            picture_count = 0
            if len(images) >= self.min_images:
                items.append(_book_entry_from_pictures(cid, name, images, len(items)))
                picture_count = len(images)
            for sub in subfolders:
                if self.aborted_reason:
                    break
                pic_vol = self._visit_folder(
                    root_dir=root_dir,
                    folder=sub,
                    display_path=f"{display_path}/{sub.name}",
                    depth=depth + 1,
                    out=out,
                )
                if pic_vol:
                    pic_vol["sort_order"] = len(items)
                    picture_count += int(pic_vol.pop("picture_count", 0))
                    items.append(pic_vol)
            title, author, year, tags = _parse_series_meta(name, name)
            out.append(
                _make_series_record(
                    root_dir=root_dir,
                    folder_cid=cid,
                    title=title,
                    raw_name=name,
                    path=display_path,
                    author=author,
                    year=year,
                    tags=tags,
                    items=items,
                    picture_count=picture_count,
                )
            )
            return None

        # 情况 2：纯叶子图片目录 -> 向上返回供父目录判断是否聚合成多卷系列。
        if not subfolders and len(images) >= self.min_images:
            return _book_entry_from_pictures(cid, name, images, 0)

        # 情况 3：包含子目录的中间目录 -> 递归探索；若直接子目录是纯图片卷，则在本层聚合成系列。
        child_pic_vols: list[dict[str, Any]] = []
        child_emitted_before = len(out)
        for sub in subfolders:
            if self.aborted_reason:
                break
            pic_vol = self._visit_folder(
                root_dir=root_dir,
                folder=sub,
                display_path=f"{display_path}/{sub.name}",
                depth=depth + 1,
                out=out,
            )
            if pic_vol:
                child_pic_vols.append(pic_vol)

        if child_pic_vols:
            items = []
            picture_count = 0
            if len(images) >= self.min_images:
                pic_entry = _book_entry_from_pictures(cid, name, images, 0)
                picture_count += int(pic_entry.pop("picture_count", 0))
                items.append(pic_entry)
            for vol in child_pic_vols:
                vol["sort_order"] = len(items)
                picture_count += int(vol.pop("picture_count", 0))
                items.append(vol)
            title, author, year, tags = _parse_series_meta(name, name)
            out.append(
                _make_series_record(
                    root_dir=root_dir,
                    folder_cid=cid,
                    title=title,
                    raw_name=name,
                    path=display_path,
                    author=author,
                    year=year,
                    tags=tags,
                    items=items,
                    picture_count=picture_count,
                )
            )
        elif len(images) >= self.min_images and len(out) == child_emitted_before:
            entry = _book_entry_from_pictures(cid, name, images, 0)
            pic_count = int(entry.pop("picture_count", 0))
            title, author, year, tags = _parse_series_meta(name, name)
            out.append(
                _make_series_record(
                    root_dir=root_dir,
                    folder_cid=cid,
                    title=title,
                    raw_name=name,
                    path=display_path,
                    author=author,
                    year=year,
                    tags=tags,
                    items=[entry],
                    picture_count=pic_count,
                )
            )
        return None


def _make_series_record(
    *,
    root_dir: U115MangaDir,
    folder_cid: str,
    title: str,
    raw_name: str,
    path: str,
    author: str,
    year: int | None,
    tags: list[str],
    items: list[dict[str, Any]],
    picture_count: int = 0,
) -> dict[str, Any]:
    clean_items = []
    total_pics = picture_count
    for idx, entry in enumerate(items):
        copy = dict(entry)
        total_pics = max(total_pics, 0)
        copy_pic = copy.pop("picture_count", 0)
        if not picture_count and copy_pic:
            total_pics += int(copy_pic)
        copy["sort_order"] = idx
        clean_items.append(copy)
    latest = max((float(item["modify_time"]) for item in clean_items if item.get("modify_time")), default=0.0)
    now = time.time()
    first = clean_items[0] if clean_items else None
    return {
        "root_cid": root_dir.cid,
        "root_name": root_dir.name,
        "folder_cid": folder_cid,
        "title": title,
        "raw_name": raw_name,
        "path": path,
        "author": author,
        "year": year,
        "tags": tags,
        "book_count": len(clean_items),
        "picture_count": total_pics,
        "total_size": sum(int(item["size"]) for item in clean_items),
        "first_book_id": first["book_id"] if first else None,
        "first_book_cid": first["parent_cid"] if first else folder_cid,
        "updated_at": latest or now,
        "indexed_at": now,
        "items": clean_items,
    }


def _replace_root_records(db: sqlite3.Connection, scope: str, root_cid: str, records: list[dict[str, Any]]) -> None:
    """原子替换单个根目录的索引记录；失败目录不会调用本函数，从而保留旧索引。"""
    db.execute("DELETE FROM index_items WHERE scope=? AND root_cid=?", (scope, root_cid))
    db.execute("DELETE FROM index_series WHERE scope=? AND root_cid=?", (scope, root_cid))
    for rec in records:
        cursor = db.execute(
            """
            INSERT INTO index_series (
                scope, root_cid, root_name, folder_cid, title, raw_name, path,
                author, year, tags, book_count, picture_count, total_size,
                first_book_id, first_book_cid, updated_at, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                scope,
                rec["root_cid"],
                rec["root_name"],
                rec["folder_cid"],
                rec["title"],
                rec["raw_name"],
                rec["path"],
                rec["author"],
                rec["year"],
                json.dumps(rec["tags"], ensure_ascii=False),
                rec["book_count"],
                rec["picture_count"],
                rec["total_size"],
                rec["first_book_id"],
                rec["first_book_cid"],
                rec["updated_at"],
                rec["indexed_at"],
            ),
        )
        series_id = int(cursor.lastrowid or 0)
        for item in rec["items"]:
            db.execute(
                """
                INSERT OR REPLACE INTO index_items (
                    scope, series_id, root_cid, book_id, file_id, parent_cid,
                    name, title, kind, size, modify_time, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scope,
                    series_id,
                    rec["root_cid"],
                    item["book_id"],
                    item["file_id"],
                    item["parent_cid"],
                    item["name"],
                    item["title"],
                    item["kind"],
                    item["size"],
                    item["modify_time"],
                    item["sort_order"],
                ),
            )


def run_index_sync(
    *,
    root_cids: list[str] | None = None,
    manual: bool = False,
    tz_name: str | None = None,
) -> dict[str, Any]:
    """执行 115 漫画目录索引更新，供任务队列调用。"""
    settings = load_manga_settings()
    reference, scope = u115_account()
    if not scope:
        raise ValueError("请先授权 115 网盘")
    configured = settings.u115_manga_dirs
    if not configured:
        raise ValueError("请先配置至少一个 115 漫画目录")

    if root_cids:
        target_set = {str(cid).strip() for cid in root_cids if str(cid).strip()}
        targets = [d for d in configured if d.cid in target_set]
        if not targets:
            raise ValueError("指定的目录不在已配置的 115 漫画目录列表中")
    else:
        targets = list(configured)

    crawler = _Crawler(StorageChain(), reference, settings)
    total_series_added = 0
    total_books_added = 0
    updated_roots = 0
    kept_old_roots = 0

    try:
        for idx, root_dir in enumerate(targets):
            if crawler.aborted_reason:
                kept_old_roots += len(targets) - idx
                break
            checkpoint(
                stage="indexing_115",
                processed=idx,
                total=len(targets),
                current_title=root_dir.name,
                requests=crawler.requests,
            )
            records, complete = crawler.scan_root(root_dir)
            if complete:
                with _store() as db:
                    _replace_root_records(db, scope, root_dir.cid, records)
                updated_roots += 1
                total_series_added += len(records)
                total_books_added += sum(r["book_count"] for r in records)
            else:
                kept_old_roots += 1

        # 全量更新时清理已从配置中移除的旧目录索引。
        if not root_cids and not crawler.aborted_reason:
            active_cids = {d.cid for d in configured}
            with _store() as db:
                existing_roots = [
                    str(r[0])
                    for r in db.execute(
                        "SELECT DISTINCT root_cid FROM index_series WHERE scope=?", (scope,)
                    ).fetchall()
                ]
                for stale in existing_roots:
                    if stale not in active_cids:
                        db.execute("DELETE FROM index_items WHERE scope=? AND root_cid=?", (scope, stale))
                        db.execute("DELETE FROM index_series WHERE scope=? AND root_cid=?", (scope, stale))
    except TaskInterrupted:
        with _store() as db:
            _set_meta(
                db,
                {
                    "last_sync_status": "interrupted",
                    "last_sync_requests": str(crawler.requests),
                },
            )
        raise

    now = time.time()
    status = "completed"
    error_msg = ""
    if crawler.aborted_reason:
        status = "partial" if updated_roots else "failed"
        error_msg = crawler.aborted_reason
    elif crawler.failures:
        status = "partial" if updated_roots else "failed"
        error_msg = f"{len(crawler.failures)} 个目录读取失败，失败目录已保留旧索引"

    with _store() as db:
        meta_update: dict[str, Any] = {
            "last_sync_at": str(now),
            "last_sync_status": status,
            "last_sync_error": error_msg,
            "last_sync_requests": str(crawler.requests),
            "last_sync_failures": crawler.failures[:30],
        }
        # 只要完成了本次尝试且不是未开始就失败，就记为今日已执行，防止定时器反复重试触发风控。
        if not manual or status in {"completed", "partial"}:
            meta_update["last_sync_day"] = _today_str(tz_name)
        _set_meta(db, meta_update)

    summary_msg = f"已更新 {updated_roots}/{len(targets)} 个漫画目录（{total_series_added} 部系列，{total_books_added} 卷/话，{crawler.requests} 次请求）"
    if kept_old_roots:
        summary_msg += f"，{kept_old_roots} 个目录保留旧索引"
    checkpoint(
        stage="finished",
        processed=len(targets),
        total=len(targets),
        current_title="",
        requests=crawler.requests,
    )
    return {
        "manual": manual,
        "status": status,
        "updated_roots": updated_roots,
        "total_roots": len(targets),
        "kept_old_roots": kept_old_roots,
        "series_count": total_series_added,
        "book_count": total_books_added,
        "requests": crawler.requests,
        "failures": crawler.failures[:30],
        "warning": error_msg if status == "partial" else None,
        "error": error_msg if status == "failed" else None,
        "message": summary_msg,
    }
