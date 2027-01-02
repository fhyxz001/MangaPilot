"""
Bangumi Archive 离线数据导入与查询。

支持从官方 ``bangumi/Archive`` 发布包（``subject.jsonlines`` 与
``subject-relations.jsonlines``）流式导入到本地独立索引
``bangumi-archive.sqlite3``，提供零限流的条目关联查询、离线元数据兜底检索
以及离线榜单浏览。
"""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from app.application.manga.bangumi import (
    SUBJECT_TYPE_LABELS,
    USER_AGENT,
    _resolve_proxy,
    title_match_score,
)
from app.application.manga.progress import checkpoint
from app.application.manga.settings import get_manga_config_dir
from app.runtime.log import logger
from app.runtime.settings import get_runtime_setting

ARCHIVE_DB_NAME = "bangumi-archive.sqlite3"
LATEST_META_URL = "https://raw.githubusercontent.com/bangumi/Archive/master/aux/latest.json"
_ALLOWED_DOWNLOAD_HOSTS = frozenset({
    "github.com",
    "raw.githubusercontent.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "codeload.github.com",
})
_BATCH_SIZE = 5000

# Bangumi 通用及书籍条目关联类型编号到中文说明的映射（对应 bangumi/common subject_relations.yml）
RELATION_TYPE_LABELS: dict[int, str] = {
    1: "改编",
    2: "前传",
    3: "续集",
    4: "总集篇",
    5: "全集",
    6: "番外篇",
    7: "角色出演",
    8: "相同世界观",
    9: "不同世界观",
    10: "不同演绎",
    11: "衍生",
    12: "主线故事",
    99: "其他",
    1001: "系列",
    1002: "单行本",
    1003: "画集",
    1004: "前传",
    1005: "续集",
    1006: "番外篇",
    1007: "主线故事",
    1008: "相同世界观",
    1009: "不同世界观",
    1010: "不同演绎",
    1011: "衍生",
    1012: "角色出演",
    1013: "改编",
    1099: "其他",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY,
    type INTEGER NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    name_cn TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL DEFAULT '',
    score REAL,
    rank INTEGER,
    nsfw INTEGER NOT NULL DEFAULT 0,
    series INTEGER NOT NULL DEFAULT 0,
    platform INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS relations (
    subject_id INTEGER NOT NULL,
    related_subject_id INTEGER NOT NULL,
    relation_type INTEGER NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (subject_id, related_subject_id, relation_type)
);
"""

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_rel_subject ON relations(subject_id, sort_order);",
    "CREATE INDEX IF NOT EXISTS idx_rel_related ON relations(related_subject_id);",
    "CREATE INDEX IF NOT EXISTS idx_subj_book_rank ON subjects(type, series, nsfw, rank);",
    "CREATE INDEX IF NOT EXISTS idx_subj_book_score ON subjects(type, series, nsfw, score DESC);",
    "CREATE INDEX IF NOT EXISTS idx_subj_book_date ON subjects(type, series, nsfw, date DESC);",
)

_YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")
_archive_lock = threading.RLock()


class BangumiArchiveError(RuntimeError):
    """
    Bangumi Archive 下载、解析或查询失败时抛出。
    """


def archive_db_path() -> Path:
    """
    返回本地 Bangumi Archive SQLite 文件路径。

    :return: 配置目录下的 ``bangumi-archive.sqlite3`` 路径
    """
    return get_manga_config_dir() / ARCHIVE_DB_NAME


def is_archive_installed() -> bool:
    """
    检查本地是否已导入可用的 Bangumi Archive 索引库。

    :return: 数据库文件存在且非空时返回 True
    """
    path = archive_db_path()
    return path.is_file() and path.stat().st_size > 0


@contextmanager
def _open_readonly() -> Iterator[Optional[sqlite3.Connection]]:
    """
    以只读模式打开本地 Archive SQLite；未导入时产出 None。

    :yields: SQLite 连接或 None
    """
    path = archive_db_path()
    if not path.is_file() or path.stat().st_size <= 0:
        yield None
        return
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        yield conn


def _github_proxy_prefix() -> str:
    """
    读取可选的 GitHub 代理前缀配置。

    :return: 规范化后的代理前缀，未配置时为空字符串
    """
    try:
        raw = str(get_runtime_setting("GITHUB_PROXY", "") or "").strip()
    except Exception:
        raw = ""
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = f"https://{raw}"
    return raw.rstrip("/") + "/"


def _proxied_github_url(url: str) -> tuple[str, set[str]]:
    """
    按系统 ``GITHUB_PROXY`` 构造下载地址与允许重定向域名白名单。

    :param url: 原始 GitHub 下载地址
    :return: ``(目标 URL, 允许域名集合)``
    """
    allowed = set(_ALLOWED_DOWNLOAD_HOSTS)
    prefix = _github_proxy_prefix()
    if prefix:
        proxy_host = (urlsplit(prefix).hostname or "").lower()
        if proxy_host:
            allowed.add(proxy_host)
            return f"{prefix}{url}", allowed
    return url, allowed


def _relation_label(relation_type: Any) -> str:
    """
    将 Archive 关联编号或文本转为中文关系名称。

    :param relation_type: 整数编号或关系文本
    :return: 中文关系名称
    """
    if isinstance(relation_type, str) and relation_type.strip() and not relation_type.strip().isdigit():
        return relation_type.strip()
    try:
        code = int(relation_type)
    except (TypeError, ValueError):
        return "关联"
    return RELATION_TYPE_LABELS.get(code, "关联")


def _extract_tags(raw_tags: Any) -> list[str]:
    """
    从 Archive ``subject.jsonlines`` 的 ``tags`` 字段提取按热度排序的前 16 个标签名。

    :param raw_tags: 原始标签列表
    :return: 去重后的标签名列表
    """
    if not isinstance(raw_tags, list):
        return []
    pairs: list[tuple[int, str]] = []
    for item in raw_tags:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            try:
                count = int(item.get("count") or 0)
            except (TypeError, ValueError):
                count = 0
            if name:
                pairs.append((count, name))
        elif isinstance(item, str) and item.strip():
            pairs.append((0, item.strip()))
    pairs.sort(key=lambda pair: (-pair[0], pair[1]))
    return list(dict.fromkeys(name for _, name in pairs))[:16]


def _parse_subject_line(line: str) -> Optional[tuple[Any, ...]]:
    """
    解析单行 ``subject.jsonlines`` 为数据库插入元组。

    :param line: 单行 JSON 文本
    :return: 字段元组或 None
    """
    text = line.strip()
    if not text:
        return None
    try:
        row = json.loads(text)
    except ValueError:
        return None
    if not isinstance(row, dict):
        return None
    try:
        sid = int(row["id"])
        stype = int(row.get("type") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    if sid <= 0:
        return None
    score_raw = row.get("score")
    if score_raw is None and isinstance(row.get("rating"), dict):
        score_raw = row["rating"].get("score")
    try:
        score = float(score_raw) if score_raw not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        score = None
    rank_raw = row.get("rank")
    if rank_raw is None and isinstance(row.get("rating"), dict):
        rank_raw = row["rating"].get("rank")
    try:
        rank = int(rank_raw) if rank_raw not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        rank = None
    try:
        platform = int(row.get("platform") or 0)
    except (TypeError, ValueError):
        platform = 0
    tags_json = json.dumps(_extract_tags(row.get("tags")), ensure_ascii=False)
    summary = str(row.get("summary") or "").strip()[:1200]
    return (
        sid,
        stype,
        str(row.get("name") or "").strip()[:512],
        str(row.get("name_cn") or "").strip()[:512],
        str(row.get("date") or "").strip()[:32],
        score,
        rank,
        1 if row.get("nsfw") else 0,
        1 if row.get("series") else 0,
        platform,
        summary,
        tags_json,
    )


def _parse_relation_line(line: str) -> Optional[tuple[int, int, int, int]]:
    """
    解析单行 ``subject-relations.jsonlines`` 为数据库插入元组。

    :param line: 单行 JSON 文本
    :return: ``(subject_id, related_subject_id, relation_type, sort_order)`` 或 None
    """
    text = line.strip()
    if not text:
        return None
    try:
        row = json.loads(text)
    except ValueError:
        return None
    if not isinstance(row, dict):
        return None
    try:
        sid = int(row["subject_id"])
        rel_id = int(row["related_subject_id"])
        rel_type = int(row.get("relation_type") or 0)
        order = int(row.get("order") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    if sid <= 0 or rel_id <= 0:
        return None
    return (sid, rel_id, rel_type, order)


@contextmanager
def _open_source_streams(
    source_path: Path,
) -> Iterator[tuple[Iterable[str], Iterable[str]]]:
    """
    从本地 ``.zip`` 压缩包或解压目录打开 ``subject.jsonlines`` 与 ``subject-relations.jsonlines`` 文本流。

    :param source_path: 压缩包路径或包含 jsonlines 文件的目录路径
    :yields: ``(subject 行迭代器, relation 行迭代器)``
    :raises BangumiArchiveError: 缺少必要文件或归档损坏
    """
    if source_path.is_dir():
        subj_file = source_path / "subject.jsonlines"
        rel_file = source_path / "subject-relations.jsonlines"
        if not subj_file.is_file() or not rel_file.is_file():
            raise BangumiArchiveError("目录中缺少 subject.jsonlines 或 subject-relations.jsonlines")
        with (
            subj_file.open("r", encoding="utf-8", errors="replace") as sf,
            rel_file.open("r", encoding="utf-8", errors="replace") as rf,
        ):
            yield sf, rf
        return

    if not source_path.is_file():
        raise BangumiArchiveError(f"找不到 Bangumi Archive 文件：{source_path}")
    try:
        zf = zipfile.ZipFile(source_path, "r")
    except zipfile.BadZipFile as error:
        raise BangumiArchiveError("Bangumi Archive 压缩包已损坏或格式不受支持") from error
    with zf:
        names = zf.namelist()
        subj_member = next((n for n in names if Path(n).name == "subject.jsonlines"), None)
        rel_member = next((n for n in names if Path(n).name == "subject-relations.jsonlines"), None)
        if not subj_member or not rel_member:
            raise BangumiArchiveError("压缩包内缺少 subject.jsonlines 或 subject-relations.jsonlines")
        with (
            zf.open(subj_member, "r") as raw_sf,
            zf.open(rel_member, "r") as raw_rf,
            io.TextIOWrapper(raw_sf, encoding="utf-8", errors="replace") as sf,
            io.TextIOWrapper(raw_rf, encoding="utf-8", errors="replace") as rf,
        ):
            yield sf, rf


def _download_latest_archive(dest_zip: Path) -> tuple[str, str]:
    """
    通过官方 ``aux/latest.json`` 下载最新 Bangumi Archive 发布压缩包。

    :param dest_zip: 本地暂存 zip 文件路径
    :return: ``(发布版本标识, 原始下载地址)``
    :raises BangumiArchiveError: 元信息拉取或流式下载失败
    """
    proxy = _resolve_proxy()
    client_kwargs: dict[str, Any] = {
        "headers": {"User-Agent": USER_AGENT, "Accept": "application/json"},
        "timeout": httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0),
        "follow_redirects": True,
    }
    if proxy:
        client_kwargs["proxy"] = proxy

    meta_url, allowed_hosts = _proxied_github_url(LATEST_META_URL)
    checkpoint(stage="fetch_meta", current_title="正在查询最新 Bangumi Archive 版本")
    try:
        with httpx.Client(**client_kwargs) as client:
            meta_resp = client.get(meta_url)
            meta_resp.raise_for_status()
            meta = meta_resp.json()
    except Exception as error:
        raise BangumiArchiveError(f"无法获取 Bangumi Archive 最新版本信息：{error}") from error

    if not isinstance(meta, dict):
        raise BangumiArchiveError("Bangumi Archive 版本描述格式异常")
    download_url = str(meta.get("browser_download_url") or meta.get("url") or "").strip()
    release_tag = str(meta.get("name") or meta.get("tag_name") or "").strip()
    if not download_url:
        raise BangumiArchiveError("Bangumi Archive 版本描述缺少下载地址")

    parsed = urlsplit(download_url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in _ALLOWED_DOWNLOAD_HOSTS:
        raise BangumiArchiveError("Bangumi Archive 下载地址不在允许的 GitHub 域名内")

    target_url, allowed_hosts = _proxied_github_url(download_url)
    checkpoint(stage="downloading", current_title=f"正在下载 {release_tag or 'Bangumi Archive'}")
    try:
        with httpx.Client(**client_kwargs) as client:
            with client.stream("GET", target_url) as response:
                response.raise_for_status()
                final_host = (urlsplit(str(response.url)).hostname or "").lower()
                if final_host not in allowed_hosts:
                    raise BangumiArchiveError("下载重定向目标不在允许域名内")
                total_bytes = int(response.headers.get("content-length") or 0)
                downloaded = 0
                last_report = 0.0
                with dest_zip.open("wb") as handle:
                    for chunk in response.iter_bytes(chunk_size=1024 * 256):
                        if not chunk:
                            continue
                        handle.write(chunk)
                        downloaded += len(chunk)
                        now = time.monotonic()
                        if now - last_report >= 0.8:
                            last_report = now
                            mb = downloaded / (1024 * 1024)
                            total_mb = total_bytes / (1024 * 1024) if total_bytes else 0
                            label = (
                                f"已下载 {mb:.1f} / {total_mb:.1f} MiB"
                                if total_mb > 0
                                else f"已下载 {mb:.1f} MiB"
                            )
                            checkpoint(
                                stage="downloading",
                                current_title=label,
                                downloaded_bytes=downloaded,
                                total_bytes=total_bytes,
                            )
    except BangumiArchiveError:
        raise
    except Exception as error:
        raise BangumiArchiveError(f"下载 Bangumi Archive 失败：{error}") from error
    return release_tag or dest_zip.name, download_url


def _build_sqlite_from_source(
    source_path: Path,
    *,
    release_tag: str,
    source_label: str,
) -> dict[str, Any]:
    """
    将 jsonlines 数据流式写入临时 SQLite 并在构建索引后原子替换目标数据库。

    :param source_path: 压缩包或目录路径
    :param release_tag: 版本标签
    :param source_label: 来源描述（``github`` 或本地文件名）
    :return: 导入完成后的统计快照
    """
    target_db = archive_db_path()
    target_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = target_db.with_suffix(".sqlite3.tmp")
    if tmp_db.exists():
        tmp_db.unlink()

    subject_count = 0
    book_count = 0
    relation_count = 0
    try:
        with closing(sqlite3.connect(tmp_db, timeout=30)) as conn:
            conn.execute("PRAGMA synchronous = OFF;")
            conn.execute("PRAGMA journal_mode = OFF;")
            conn.execute("PRAGMA temp_store = MEMORY;")
            conn.executescript(_SCHEMA)

            with _open_source_streams(source_path) as (subject_stream, relation_stream):
                batch: list[tuple[Any, ...]] = []
                for line in subject_stream:
                    parsed = _parse_subject_line(line)
                    if parsed is None:
                        continue
                    batch.append(parsed)
                    subject_count += 1
                    if parsed[1] == 1:
                        book_count += 1
                    if len(batch) >= _BATCH_SIZE:
                        conn.executemany(
                            "INSERT OR REPLACE INTO subjects VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            batch,
                        )
                        batch.clear()
                        if subject_count % 25000 == 0:
                            checkpoint(
                                stage="importing_subjects",
                                current_title=f"已导入条目 {subject_count:,}",
                                subjects=subject_count,
                                books=book_count,
                            )
                if batch:
                    conn.executemany(
                        "INSERT OR REPLACE INTO subjects VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        batch,
                    )
                    batch.clear()

                rel_batch: list[tuple[int, int, int, int]] = []
                for line in relation_stream:
                    parsed_rel = _parse_relation_line(line)
                    if parsed_rel is None:
                        continue
                    rel_batch.append(parsed_rel)
                    relation_count += 1
                    if len(rel_batch) >= _BATCH_SIZE:
                        conn.executemany(
                            "INSERT OR IGNORE INTO relations VALUES (?,?,?,?)",
                            rel_batch,
                        )
                        rel_batch.clear()
                        if relation_count % 50000 == 0:
                            checkpoint(
                                stage="importing_relations",
                                current_title=f"已导入条目关联 {relation_count:,}",
                                subjects=subject_count,
                                relations=relation_count,
                            )
                if rel_batch:
                    conn.executemany(
                        "INSERT OR IGNORE INTO relations VALUES (?,?,?,?)",
                        rel_batch,
                    )
                    rel_batch.clear()

            if subject_count == 0:
                raise BangumiArchiveError("未解析到任何 Bangumi 条目，请核对归档文件内容")

            checkpoint(stage="indexing", current_title="正在建立离线索引")
            for stmt in _INDEXES:
                conn.execute(stmt)

            imported_at = time.time()
            meta_rows = [
                ("imported_at", str(imported_at)),
                ("release_tag", release_tag),
                ("source", source_label),
                ("subject_count", str(subject_count)),
                ("book_count", str(book_count)),
                ("relation_count", str(relation_count)),
            ]
            conn.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)", meta_rows)
            conn.commit()

        with _archive_lock:
            os.replace(tmp_db, target_db)
    except Exception:
        if tmp_db.exists():
            try:
                tmp_db.unlink()
            except OSError:
                pass
        raise

    logger.info(
        f"Bangumi Archive 导入完成：{subject_count} 条目（书籍 {book_count}），{relation_count} 条关联"
    )
    return archive_status()


def sync_bangumi_archive(*, local_path: str = "") -> dict[str, Any]:
    """
    从官方 GitHub 发布包或本地文件导入 Bangumi Archive 离线数据库。

    :param local_path: 可选本地 ``.zip`` 归档或目录路径；留空时自动在线下载最新版本
    :return: 导入完成后的状态摘要
    :raises BangumiArchiveError: 路径无效、下载失败或数据损坏
    """
    cleaned = str(local_path or "").strip()
    if cleaned:
        path = Path(cleaned).expanduser()
        if not path.is_absolute():
            raise BangumiArchiveError("本地归档路径必须为绝对路径")
        resolved = path.resolve()
        if not resolved.exists():
            raise BangumiArchiveError(f"找不到指定路径：{resolved}")
        return _build_sqlite_from_source(
            resolved,
            release_tag=resolved.name,
            source_label="local",
        )

    with tempfile.TemporaryDirectory(prefix="mangapilot-bgm-archive-") as temp_dir:
        zip_path = Path(temp_dir) / "archive.zip"
        release_tag, _ = _download_latest_archive(zip_path)
        return _build_sqlite_from_source(
            zip_path,
            release_tag=release_tag,
            source_label="github",
        )


def clear_archive() -> bool:
    """
    删除本地 Bangumi Archive 离线数据库文件。

    :return: 文件存在并成功移除时返回 True
    """
    with _archive_lock:
        path = archive_db_path()
        if not path.exists():
            return False
        path.unlink()
        return True


def archive_status() -> dict[str, Any]:
    """
    读取本地 Bangumi Archive 状态与统计信息。

    :return: 安装状态、条目数、关联数、版本标签与文件体积
    """
    path = archive_db_path()
    empty = {
        "installed": False,
        "subject_count": 0,
        "book_count": 0,
        "relation_count": 0,
        "imported_at": None,
        "release_tag": "",
        "source": "",
        "db_size": 0,
    }
    if not path.is_file():
        return empty
    try:
        with _archive_lock, _open_readonly() as conn:
            if conn is None:
                return empty
            meta = {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM meta")}
            return {
                "installed": True,
                "subject_count": int(meta.get("subject_count") or 0),
                "book_count": int(meta.get("book_count") or 0),
                "relation_count": int(meta.get("relation_count") or 0),
                "imported_at": float(meta["imported_at"]) if meta.get("imported_at") else None,
                "release_tag": str(meta.get("release_tag") or ""),
                "source": str(meta.get("source") or ""),
                "db_size": path.stat().st_size,
            }
    except sqlite3.Error as error:
        logger.warning(f"读取 Bangumi Archive 状态失败：{error}")
        return empty


def get_archive_relations(subject_id: int) -> Optional[list[dict[str, Any]]]:
    """
    从本地 Bangumi Archive 查询指定条目的关联作品列表。

    :param subject_id: Bangumi 数字条目 ID
    :return: 归一化关联列表；未安装或 Archive 中不存在该主条目时返回 None
    """
    try:
        sid = int(subject_id)
    except (TypeError, ValueError):
        return None
    if sid <= 0:
        return None
    try:
        with _archive_lock, _open_readonly() as conn:
            if conn is None:
                return None
            exists = conn.execute("SELECT 1 FROM subjects WHERE id = ? LIMIT 1", (sid,)).fetchone()
            if exists is None:
                return None
            rows = conn.execute(
                """
                SELECT
                    r.related_subject_id AS id,
                    r.relation_type AS relation_type,
                    r.sort_order AS sort_order,
                    s.type AS type,
                    s.name AS name,
                    s.name_cn AS name_cn,
                    s.date AS date,
                    s.score AS score,
                    s.rank AS rank,
                    s.series AS series,
                    s.platform AS platform
                FROM relations r
                JOIN subjects s ON s.id = r.related_subject_id
                WHERE r.subject_id = ?
                ORDER BY r.sort_order ASC, r.relation_type ASC, s.rank IS NULL, s.rank ASC, r.related_subject_id ASC
                """,
                (sid,),
            ).fetchall()
    except sqlite3.Error as error:
        logger.warning(f"查询 Bangumi Archive 关联失败：{error}")
        return None

    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        rel_id = str(row["id"])
        relation = _relation_label(row["relation_type"])
        key = (rel_id, relation)
        if key in seen:
            continue
        seen.add(key)
        stype = int(row["type"] or 0)
        name_ja = str(row["name"] or "").strip()
        name_cn = str(row["name_cn"] or "").strip()
        results.append({
            "id": rel_id,
            "type": stype,
            "type_label": SUBJECT_TYPE_LABELS.get(stype, "其他"),
            "relation": relation,
            "is_volume_edition": int(row["relation_type"] or 0) == 1002 or relation in {"单行本", "單行本"},
            "name": name_ja,
            "name_cn": name_cn,
            "title": name_cn or name_ja or f"条目 #{rel_id}",
            "cover_url": None,
            "remote_cover_url": None,
            "score": round(float(row["score"]), 1) if row["score"] else None,
            "rank": int(row["rank"]) if row["rank"] else None,
            "date": str(row["date"] or ""),
            "url": f"https://bgm.tv/subject/{rel_id}",
            "source": "archive",
        })
    return results


def _row_to_candidate(row: sqlite3.Row) -> dict[str, Any]:
    """
    将 Archive 书籍行转换为与在线 Bangumi 候选兼容的元数据字典。

    :param row: ``subjects`` 表查询行
    :return: 书架刮削候选字典
    """
    sid = str(row["id"])
    name_ja = str(row["name"] or "").strip()
    name_cn = str(row["name_cn"] or "").strip()
    date_str = str(row["date"] or "")
    year_match = _YEAR_RE.search(date_str)
    year = int(year_match.group(1)) if year_match else None
    try:
        tags = json.loads(row["tags"] or "[]")
        if not isinstance(tags, list):
            tags = []
    except ValueError:
        tags = []
    aliases = list(dict.fromkeys(t for t in (name_cn, name_ja) if t))
    return {
        "source": "bangumi",
        "id": sid,
        "title": name_cn or name_ja or f"条目 #{sid}",
        "title_zh": name_cn or None,
        "title_ja": name_ja or None,
        "title_en": None,
        "aliases": aliases,
        "authors": [],
        "circles": [],
        "tags": [str(t) for t in tags if str(t).strip()],
        "status": "unknown",
        "publisher": None,
        "year": year,
        "summary": str(row["summary"] or ""),
        "rating": round(float(row["score"]), 1) if row["score"] else None,
        "rating_rank": int(row["rank"]) if row["rank"] else None,
        "rating_total": None,
        "volumes": None,
        "chapters": None,
        "cover_url": None,
        "remote_cover_url": None,
        "language": "ja",
        "url": f"https://bgm.tv/subject/{sid}",
        "from_archive": True,
    }


def get_archive_subject(subject_id: int) -> Optional[dict[str, Any]]:
    """
    按条目 ID 从本地 Archive 读取书籍候选（用于在线接口限流或断网时兜底）。

    :param subject_id: Bangumi 数字条目 ID
    :return: 候选字典或 None
    """
    try:
        sid = int(subject_id)
    except (TypeError, ValueError):
        return None
    try:
        with _archive_lock, _open_readonly() as conn:
            if conn is None:
                return None
            row = conn.execute(
                "SELECT * FROM subjects WHERE id = ? AND type = 1 LIMIT 1",
                (sid,),
            ).fetchone()
            return _row_to_candidate(row) if row is not None else None
    except sqlite3.Error:
        return None


def search_archive_books(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    """
    按关键词在本地 Bangumi Archive 中离线检索书籍条目。

    :param query: 检索关键词
    :param limit: 返回数量上限
    :return: 按匹配度排序的候选列表
    """
    keyword = str(query or "").strip()
    if not keyword:
        return []
    safe_limit = max(1, min(int(limit), 20))
    escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    try:
        with _archive_lock, _open_readonly() as conn:
            if conn is None:
                return []
            rows = conn.execute(
                """
                SELECT * FROM subjects
                WHERE type = 1
                  AND (name_cn LIKE ? ESCAPE '\\' OR name LIKE ? ESCAPE '\\')
                ORDER BY series DESC, rank IS NULL, rank ASC, score DESC
                LIMIT ?
                """,
                (pattern, pattern, safe_limit * 4),
            ).fetchall()
    except sqlite3.Error as error:
        logger.warning(f"检索 Bangumi Archive 失败：{error}")
        return []
    candidates = [_row_to_candidate(row) for row in rows]
    candidates.sort(
        key=lambda item: (
            title_match_score(keyword, item),
            float(item.get("rating") or 0.0),
        ),
        reverse=True,
    )
    return candidates[:safe_limit]


def browse_archive_books(
    *,
    sort: str = "rank",
    page: int = 1,
    limit: int = 24,
    category: str = "",
    book_cat: str = "1001",
    year: str = "",
) -> Optional[dict[str, Any]]:
    """
    从本地 Bangumi Archive 分页查询书籍排行（作为在线 Bangumi 排行限流或离线时的兜底）。

    :param sort: 排序方式（``rank``、``score``、``date``）
    :param page: 从 1 开始的页码
    :param limit: 每页条数
    :param category: 可选标签关键词
    :param book_cat: 书籍分类号（``1001`` 漫画、``1002`` 小说、``1003`` 画集、``all`` 全部）
    :param year: 可选年份前缀（如 ``2025``）
    :return: 探索页列表格式字典；未安装 Archive 时返回 None
    """
    safe_page = max(1, int(page or 1))
    safe_limit = max(1, min(int(limit or 24), 48))
    offset = (safe_page - 1) * safe_limit
    clauses = ["type = 1", "nsfw = 0", "series = 1"]
    params: list[Any] = []
    if book_cat in {"1001", "1002", "1003"}:
        clauses.append("platform = ?")
        params.append(int(book_cat))
    clean_cat = str(category or "").strip()
    if clean_cat:
        escaped_cat = clean_cat.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        clauses.append("tags LIKE ? ESCAPE '\\'")
        params.append(f'%"{escaped_cat}"%')
    clean_year = str(year or "").strip()
    if re.fullmatch(r"(19|20)\d{2}", clean_year):
        clauses.append("date LIKE ?")
        params.append(f"{clean_year}%")

    where_sql = " AND ".join(clauses)
    if sort == "score":
        order_sql = "score IS NULL, score DESC, rank IS NULL, rank ASC, id DESC"
    elif sort == "date":
        order_sql = "date = '', date DESC, rank IS NULL, rank ASC, id DESC"
    else:
        order_sql = "rank IS NULL, rank ASC, score DESC, id DESC"

    try:
        with _archive_lock, _open_readonly() as conn:
            if conn is None:
                return None
            total = int(conn.execute(f"SELECT COUNT(*) FROM subjects WHERE {where_sql}", params).fetchone()[0])
            rows = conn.execute(
                f"SELECT * FROM subjects WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                [*params, safe_limit, offset],
            ).fetchall()
    except sqlite3.Error as error:
        logger.warning(f"浏览 Bangumi Archive 排行失败：{error}")
        return None

    items = []
    for row in rows:
        sid = str(row["id"])
        name_ja = str(row["name"] or "").strip()
        name_cn = str(row["name_cn"] or "").strip()
        items.append({
            "comic_id": sid,
            "source": "bangumi",
            "title": name_cn or name_ja or f"条目 #{sid}",
            "authors": [],
            "cover_url": "",
            "last_update": str(row["date"] or ""),
            "score": round(float(row["score"]), 1) if row["score"] else None,
            "rank": int(row["rank"]) if row["rank"] else None,
            "status": "",
            "language": "日语",
            "source_url": f"https://bgm.tv/subject/{sid}",
            "from_archive": True,
        })
    total_pages = max(1, (total + safe_limit - 1) // safe_limit) if total else 0
    return {
        "source": "bangumi",
        "items": items,
        "total_pages": total_pages,
        "current_page": safe_page,
        "page": safe_page,
        "from_archive": True,
    }
