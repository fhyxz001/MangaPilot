"""
漫画元数据刮削服务（Bangumi 单源）。

能力：
- 通过 Bangumi API 检索候选条目并归一化标题/别名/作者/社团/标签/连载状态/册数/话数/评分
- 手动匹配时按条目 ID 重新拉取详情，下载封面缓存到本地并回写 ComicInfo.xml
- 批量自动刮削未匹配系列（标题相似度阈值过滤、后台线程执行并暴露进度）
- 手动/在线读取与写入 ComicInfo.xml
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select

from app.application.manga.bangumi import (
    BangumiError,
    BangumiNotFound,
    download_cover_to_cache,
    get_bangumi_api_key,
    fetch_bangumi_candidate,
    remove_cached_cover,
    search_bangumi_candidates,
    title_match_score,
)
from app.application.manga.comicinfo import (
    comicinfo_from_series_and_item,
    read_comicinfo,
    write_comicinfo,
)
from app.application.manga.settings import load_manga_settings
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.runtime.log import logger

# 自动刮削接受的最低标题匹配度（宁可漏配留给手动纠错，也不误配）
AUTO_MATCH_THRESHOLD = 0.82

_scrape_lock = threading.Lock()
_scrape_state: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "total": 0,
    "processed": 0,
    "matched": 0,
    "missed": 0,
    "current_title": "",
    "error": None,
    "details": [],
}


def get_scrape_status() -> dict[str, Any]:
    """返回当前或最近一次后台刮削任务状态快照。"""
    with _scrape_lock:
        snapshot = dict(_scrape_state)
        snapshot["details"] = list(_scrape_state.get("details") or [])
        return snapshot


def _update_scrape_state(**kwargs: Any) -> None:
    with _scrape_lock:
        _scrape_state.update(kwargs)


def search_metadata_candidates(
    query: str,
    *,
    sources: Optional[list[str]] = None,
    limit_per_source: int = 8,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """
    从 Bangumi 检索漫画元数据候选，返回 (candidates, errors_by_source)。

    ``sources`` 仅作兼容保留：显式传入且不包含 bangumi 时返回不支持提示。
    """
    keyword = str(query or "").strip()
    if not keyword:
        return [], {"bangumi": "搜索关键词不能为空"}
    if sources:
        keys = {str(s).strip().lower() for s in sources if str(s).strip()}
        if keys and "bangumi" not in keys:
            return [], {"bangumi": "当前仅支持 Bangumi 数据源"}
    settings = load_manga_settings()
    try:
        candidates = search_bangumi_candidates(
            keyword,
            limit=max(1, min(int(limit_per_source), 20)),
            token=get_bangumi_api_key() or settings.bangumi_token,
        )
        return candidates, {}
    except BangumiNotFound:
        return [], {}
    except BangumiError as error:
        logger.warning(f"Bangumi 检索 '{keyword}' 失败：{error}")
        return [], {"bangumi": str(error)}
    except Exception as error:
        logger.warning(f"Bangumi 检索 '{keyword}' 出现异常：{error}")
        return [], {"bangumi": str(error)}


def get_bangumi_subject_candidate(subject_id: str) -> dict[str, Any]:
    """按 Bangumi 条目 ID 拉取候选，供前端精确匹配使用。"""
    settings = load_manga_settings()
    return fetch_bangumi_candidate(subject_id, token=get_bangumi_api_key() or settings.bangumi_token)


def _refresh_bangumi_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """应用前按 Bangumi ID 刷新完整条目详情，失败时回退到前端提交的候选。"""
    source = str(candidate.get("source") or "bangumi").strip().lower()
    subject_id = str(candidate.get("id") or "").strip()
    if source != "bangumi" or not subject_id:
        return candidate
    settings = load_manga_settings()
    try:
        fresh = fetch_bangumi_candidate(subject_id, token=get_bangumi_api_key() or settings.bangumi_token)
        # 以 Bangumi 最新详情为准，避免前端候选数据过期
        return {**candidate, **fresh}
    except BangumiNotFound:
        return candidate
    except Exception as error:
        logger.warning(f"刷新 Bangumi 条目 {subject_id} 详情失败，使用候选数据：{error}")
        return candidate


def apply_candidate_to_series(
    series_id: int,
    candidate: dict[str, Any],
    *,
    lock: bool = True,
    sync_comicinfo: bool = True,
) -> dict[str, Any]:
    """将选中的 Bangumi 候选应用到系列记录，下载封面并可选批量回写 ComicInfo.xml。"""
    candidate = _refresh_bangumi_candidate(candidate)
    settings = load_manga_settings()
    session = SessionFactory()
    old_cover: Optional[str] = None
    try:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise ValueError(f"未找到系列 ID={series_id}")
        old_cover = series.cover_path

        if candidate.get("title_zh"):
            series.title_zh = str(candidate["title_zh"])
        if candidate.get("title_ja"):
            series.title_ja = str(candidate["title_ja"])
        if candidate.get("title_en"):
            series.title_en = str(candidate["title_en"])
        if candidate.get("aliases"):
            series.aliases = list(dict.fromkeys([
                *(series.aliases or []),
                *[str(a) for a in candidate["aliases"] if a],
            ]))
        if candidate.get("authors"):
            series.authors = list(dict.fromkeys([str(a) for a in candidate["authors"] if a]))
        if candidate.get("circles"):
            series.circles = list(dict.fromkeys([str(c) for c in candidate["circles"] if c]))
        if candidate.get("tags"):
            series.tags = list(dict.fromkeys([str(t) for t in candidate["tags"] if t]))
        status = str(candidate.get("status") or "unknown").strip().lower()
        if status and status != "unknown":
            series.status = status
        if candidate.get("publisher"):
            series.publisher = str(candidate["publisher"])
        if candidate.get("year"):
            try:
                series.year = int(candidate["year"])
            except (TypeError, ValueError):
                pass
        if candidate.get("summary"):
            series.summary = str(candidate["summary"])
        if candidate.get("rating") is not None:
            try:
                series.rating = float(candidate["rating"])
            except (TypeError, ValueError):
                pass
        if candidate.get("language"):
            series.language = str(candidate["language"])
        if candidate.get("source"):
            series.metadata_source = str(candidate["source"])
        if candidate.get("id"):
            series.metadata_id = str(candidate["id"])
        series.metadata_locked = bool(lock)
        series.metadata_updated_at = time.time()
        series.updated_at = time.time()
        session.commit()
    finally:
        session.close()

    # 封面下载失败不影响元数据入库；新的封面文件名带 URL 摘要，避免浏览器缓存旧图
    cover_downloaded = False
    if candidate.get("remote_cover_url") or candidate.get("cover_url"):
        try:
            remote_url = candidate.get("remote_cover_url") or candidate.get("cover_url")
            filename = download_cover_to_cache(
                series_id,
                str(remote_url),
                token=get_bangumi_api_key() or settings.bangumi_token,
            )
            if filename:
                session = SessionFactory()
                try:
                    series = session.get(MangaSeries, series_id)
                    if series is not None:
                        series.cover_path = filename
                        session.commit()
                finally:
                    session.close()
                if old_cover and old_cover != filename and old_cover.startswith("bangumi-"):
                    remove_cached_cover(old_cover)
                cover_downloaded = True
        except Exception as error:
            logger.warning(f"系列 {series_id} 封面缓存失败：{error}")

    sync_result = sync_series_comicinfo(series_id) if sync_comicinfo else None
    return {
        "series_id": series_id,
        "synced": sync_result,
        "cover_downloaded": cover_downloaded,
    }


def sync_series_comicinfo(series_id: int) -> dict[str, Any]:
    """将系列的当前元数据批量写入该系列所有非缺失条目的 ComicInfo.xml。"""
    session = SessionFactory()
    ok_count = 0
    fail_count = 0
    messages: list[str] = []
    try:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise ValueError(f"未找到系列 ID={series_id}")
        items = session.execute(
            select(MangaItem).where(
                MangaItem.series_id == series_id,
                MangaItem.missing.is_(False),
                MangaItem.is_corrupt.is_(False),
            )
        ).scalars().all()
        for item in items:
            path = Path(item.file_path)
            if not path.exists():
                fail_count += 1
                messages.append(f"{item.file_name}: 文件不存在")
                continue
            info = comicinfo_from_series_and_item(series, item)
            ok, msg = write_comicinfo(path, info)
            if ok:
                ok_count += 1
                item.has_comicinfo = True
                item.comicinfo_json = info
                # 同步刷新 mtime_ns，避免下次增量扫描误判为外部变更
                try:
                    st = path.stat()
                    item.mtime_ns = int(st.st_mtime_ns)
                    item.file_size = 0 if path.is_dir() else int(st.st_size)
                except OSError:
                    pass
                item.updated_at = time.time()
            else:
                fail_count += 1
                messages.append(f"{item.file_name}: {msg}")
        session.commit()
    finally:
        session.close()
    return {"ok": ok_count, "failed": fail_count, "messages": messages[:20]}


def _select_scrape_targets(limit: int, force: bool) -> list[tuple[int, str, list[str]]]:
    """查询待刮削系列，返回 (id, 主标题, 可用检索标题列表)。"""
    session = SessionFactory()
    try:
        rows = session.execute(
            select(MangaSeries)
            .where(MangaSeries.metadata_locked.is_(False))
            .order_by(MangaSeries.id.asc())
        ).scalars().all()
        targets: list[tuple[int, str, list[str]]] = []
        for row in rows:
            if not force and row.metadata_id and row.metadata_source not in {None, "comicinfo"}:
                continue
            queries = list(dict.fromkeys(
                str(title).strip()
                for title in (row.title, row.title_zh, row.title_ja)
                if title and str(title).strip()
            ))
            if not queries:
                continue
            targets.append((row.id, row.title, queries))
            if len(targets) >= max(1, min(limit, 200)):
                break
        return targets
    finally:
        session.close()


def scrape_unmatched_series(*, limit: int = 20, force: bool = False) -> dict[str, Any]:
    """
    批量自动刮削未锁定系列。

    - 默认仅处理未匹配（无 metadata_id 或来源为 comicinfo）的系列
    - force=True 时刷新全部未锁定系列（包括已绑定 Bangumi 的系列）
    - 按标题相似度选择最佳候选，低于阈值记为未命中，避免误匹配
    """
    settings = load_manga_settings()
    targets = _select_scrape_targets(limit, force)
    matched = 0
    missed = 0
    details: list[dict[str, Any]] = []
    _update_scrape_state(
        total=len(targets),
        processed=0,
        matched=0,
        missed=0,
        details=[],
        current_title="",
    )

    for index, (sid, display_title, queries) in enumerate(targets, start=1):
        _update_scrape_state(current_title=display_title)
        candidates: list[dict[str, Any]] = []
        errors: dict[str, str] = {}
        for query in queries:
            candidates, errors = search_metadata_candidates(query, limit_per_source=5)
            if candidates:
                break
        if not candidates:
            missed += 1
            details.append({
                "series_id": sid,
                "title": display_title,
                "status": "missed",
                "errors": errors,
            })
            _update_scrape_state(processed=index, matched=matched, missed=missed, details=details[-100:])
            continue

        scored = sorted(
            candidates,
            key=lambda c: title_match_score(display_title, c),
            reverse=True,
        )
        best = scored[0]
        score = max(title_match_score(query, best) for query in queries)
        if score < AUTO_MATCH_THRESHOLD:
            missed += 1
            details.append({
                "series_id": sid,
                "title": display_title,
                "status": "low_confidence",
                "score": score,
                "matched_title": best.get("title"),
                "source": best.get("source"),
            })
            _update_scrape_state(processed=index, matched=matched, missed=missed, details=details[-100:])
            continue

        try:
            apply_candidate_to_series(
                sid,
                best,
                lock=False,
                sync_comicinfo=settings.auto_sync_comicinfo,
            )
            matched += 1
            details.append({
                "series_id": sid,
                "title": display_title,
                "status": "matched",
                "source": best.get("source"),
                "metadata_id": best.get("id"),
                "matched_title": best.get("title"),
                "score": score,
            })
        except Exception as error:
            missed += 1
            details.append({
                "series_id": sid,
                "title": display_title,
                "status": "error",
                "message": str(error),
            })
        _update_scrape_state(processed=index, matched=matched, missed=missed, details=details[-100:])

    finish_details = details
    return {
        "processed": len(targets),
        "matched": matched,
        "missed": missed,
        "details": finish_details,
    }


def start_scrape_background(*, limit: int = 20, force: bool = False) -> dict[str, Any]:
    """在后台线程启动批量刮削，立即返回当前进度快照。"""
    with _scrape_lock:
        if _scrape_state.get("running"):
            snapshot = dict(_scrape_state)
            snapshot["details"] = list(_scrape_state.get("details") or [])
            return snapshot
        _scrape_state.update({
            "running": True,
            "started_at": time.time(),
            "finished_at": None,
            "total": 0,
            "processed": 0,
            "matched": 0,
            "missed": 0,
            "current_title": "",
            "error": None,
            "details": [],
        })

    def _worker() -> None:
        try:
            result = scrape_unmatched_series(limit=limit, force=force)
            _update_scrape_state(
                total=result["processed"],
                processed=result["processed"],
                matched=result["matched"],
                missed=result["missed"],
                details=result["details"][-100:],
            )
        except Exception as error:
            logger.error(f"后台批量刮削失败：{error}")
            _update_scrape_state(error=str(error))
        finally:
            _update_scrape_state(
                running=False,
                current_title="",
                finished_at=time.time(),
            )

    threading.Thread(target=_worker, name="manga-meta-scrape", daemon=True).start()
    return get_scrape_status()


def read_item_comicinfo(item_id: int) -> dict[str, Any]:
    """读取条目当前磁盘上的 ComicInfo.xml（若无则回退生成建议模板）。"""
    session = SessionFactory()
    try:
        item = session.get(MangaItem, item_id)
        if item is None:
            raise ValueError(f"未找到条目 ID={item_id}")
        live = read_comicinfo(Path(item.file_path))
        series = session.get(MangaSeries, item.series_id) if item.series_id else None
        suggested = comicinfo_from_series_and_item(series, item) if series else {}
        return {
            "item_id": item.id,
            "file_name": item.file_name,
            "file_format": item.file_format,
            "has_comicinfo": live is not None,
            "comicinfo": live if live is not None else suggested,
        }
    finally:
        session.close()


def write_item_comicinfo(item_id: int, info: dict[str, Any]) -> dict[str, Any]:
    """写入自定义 ComicInfo.xml 到指定条目并刷新索引。"""
    session = SessionFactory()
    try:
        item = session.get(MangaItem, item_id)
        if item is None:
            raise ValueError(f"未找到条目 ID={item_id}")
        path = Path(item.file_path)
        ok, msg = write_comicinfo(path, info)
        if not ok:
            raise RuntimeError(msg)
        item.has_comicinfo = True
        item.comicinfo_json = info
        try:
            st = path.stat()
            item.mtime_ns = int(st.st_mtime_ns)
            item.file_size = 0 if path.is_dir() else int(st.st_size)
        except OSError:
            pass
        item.updated_at = time.time()
        session.commit()
        return {"ok": True, "message": msg}
    finally:
        session.close()
