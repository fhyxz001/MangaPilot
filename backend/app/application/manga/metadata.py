"""
漫画元数据刮削服务（Bangumi、AniList、MangaDex、MangaUpdates、Kitsu）。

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

from sqlalchemy import func, or_, select, update

from app.application.manga.archive import compute_fast_hash, compute_full_hash
from app.application.manga.bangumi import (
    BangumiError,
    BangumiNotFound,
    _resolve_api_base,
    download_cover_to_cache,
    fetch_bangumi_candidate,
    get_bangumi_api_key,
    search_bangumi_candidates,
    title_match_score,
)
from app.application.manga.comicinfo import (
    comicinfo_from_series_and_item,
    read_comicinfo,
    write_comicinfo,
)
from app.application.manga.metadata_cache import cached_candidates
from app.application.manga.metadata_sources import SOURCES, fetch_candidates, normalize_id
from app.application.manga.progress import checkpoint
from app.application.manga.scanner import _file_stamp
from app.application.manga.settings import load_manga_settings
from app.db.adapters.manga import duplicate_keys, recompute_duplicates, remember
from app.db.models.manga import MangaIngestRecord, MangaItem, MangaSeries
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
    """按来源检索，允许单源失败；手动搜索按标题匹配度合并展示。"""
    keyword = str(query or "").strip()
    if not keyword:
        return [], {"all": "搜索关键词不能为空"}
    limit = max(1, min(int(limit_per_source), 20))
    candidates, errors = [], {}
    for source in dict.fromkeys(s.strip().lower() for s in sources or SOURCES):
        if source not in SOURCES:
            errors[source] = "不支持的数据源"
            continue
        try:
            candidates.extend(_load_source(source, keyword=keyword, limit=limit))
        except BangumiNotFound:
            continue
        except Exception as error:
            logger.warning(f"{source} 检索异常：{error}")
            errors[source] = str(error) or "元数据检索失败"
    for item in candidates:
        item["confidence"] = title_match_score(keyword, item)
        item["needs_review"] = item["confidence"] < AUTO_MATCH_THRESHOLD
    candidates.sort(key=lambda item: (item["confidence"], item.get("source") == "bangumi"), reverse=True)
    return candidates, errors


def _load_source(source: str, *, sid: str = "", keyword: str = "", limit: int = 1) -> list[dict]:
    """隔离不同代理和凭据的缓存，详情与搜索分开保存。"""
    token = ""
    scope = ()
    if source == "bangumi":
        token = get_bangumi_api_key() or load_manga_settings().bangumi_token
        scope = (_resolve_api_base(), token)

    def fetch() -> list[dict]:
        """仅在缓存未命中时访问外部服务；Bangumi 在线异常时可回退本地 Archive。"""
        if source != "bangumi":
            return fetch_candidates(source, sid=sid, keyword=keyword, limit=limit)
        try:
            if sid:
                return [fetch_bangumi_candidate(sid, token=token)]
            return search_bangumi_candidates(keyword, limit=limit, token=token)
        except BangumiNotFound:
            raise
        except BangumiError:
            from app.application.manga.bangumi_archive import get_archive_subject, search_archive_books

            if sid and sid.isdigit():
                archived = get_archive_subject(int(sid))
                if archived is not None:
                    return [archived]
            elif keyword:
                archived_rows = search_archive_books(keyword, limit=limit)
                if archived_rows:
                    return archived_rows
            raise

    return cached_candidates(source, (scope, sid, keyword, limit), fetch, detail=bool(sid))


def get_metadata_candidate(source: str, subject_id: str) -> dict[str, Any]:
    """按来源和条目 ID 查询详情，绑定时只使用服务端返回的元数据。"""
    source = source.strip().lower()
    sid = normalize_id(source, str(subject_id).strip())
    rows = _load_source(source, sid=sid)
    if not rows or str(rows[0].get("id")) != sid:
        raise BangumiNotFound("漫画条目不存在或编号不符")
    return rows[0]


def get_bangumi_subject_candidate(subject_id: str) -> dict[str, Any]:
    """按 Bangumi 条目 ID 拉取候选，供前端精确匹配使用。"""
    return get_metadata_candidate("bangumi", subject_id)


def apply_candidate_to_series(
    series_id: int,
    candidate: dict[str, Any],
    *,
    lock: bool = True,
    sync_comicinfo: bool = True,
    manual: bool = False,
    ai_picked: bool = False,
) -> dict[str, Any]:
    """将指定源的完整详情应用到系列记录，下载封面并可选批量回写 ComicInfo.xml。"""
    automatic = not lock and not manual
    candidate = get_metadata_candidate(str(candidate.get("source") or "bangumi"), str(candidate.get("id") or ""))
    session = SessionFactory()
    try:
        if automatic:
            # 网络检索与最终写入之间用户可能锁定；同事务条件更新在 SQLite 上也取得写锁。
            guarded = session.execute(update(MangaSeries).where(
                MangaSeries.id == series_id, MangaSeries.metadata_locked.is_(False)
            ).values(id=MangaSeries.id))
            if not guarded.rowcount:
                return {"series_id": series_id, "skipped": True, "reason": "系列已锁定或不存在"}
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise ValueError(f"未找到系列 ID={series_id}")
        if automatic:
            score = max(title_match_score(title, candidate) for title in (series.title, series.title_zh, series.title_ja, series.title_en) if title)
            changed_binding = series.metadata_id and (
                str(candidate.get("id")) != series.metadata_id or candidate["source"] != (series.metadata_source or "bangumi")
            )
            if (not ai_picked and score < AUTO_MATCH_THRESHOLD) or changed_binding:
                return {"series_id": series_id, "skipped": True, "reason": "刷新后候选与原系列不符"}
            # 自动任务只补空缺。源和编号仍需成对保存，防止下一轮改绑其他作品。
            candidate = dict(candidate)
            for field in ("title_zh", "title_ja", "title_en", "publisher", "year", "summary", "rating", "language"):
                if getattr(series, field) not in (None, ""):
                    candidate.pop(field, None)
            if series.status != "unknown":
                candidate.pop("status", None)
            for field in ("authors", "circles", "tags"):
                if candidate.get(field):
                    candidate[field] = [*(getattr(series, field) or []), *candidate[field]]
        remember(session, series, "自动刮削" if automatic else "手动匹配")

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
            categories = [tag for tag in series.tags or [] if str(tag).startswith('分类：')]
            series.tags = list(dict.fromkeys([str(t) for t in candidate["tags"] if t] + categories))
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
        if not automatic:
            series.metadata_locked = lock
        series.scrape_status = "matched"
        series.scrape_error = series.next_retry_at = None
        current_cover = series.cover_path or ""
        overwrite_with_bangumi = (
            automatic
            and candidate.get("source") == "bangumi"
            and not current_cover.startswith("custom-")
        )
        preserve_cover = (
            current_cover.startswith("custom-")
            if (not automatic or overwrite_with_bangumi)
            else bool(current_cover)
        )
        applied_at = series.metadata_updated_at = time.time()
        series.updated_at = time.time()
        session.commit()
    finally:
        session.close()

    # 封面下载失败不影响元数据入库；新的封面文件名带 URL 摘要，避免浏览器缓存旧图
    cover_downloaded = False
    if not preserve_cover and (candidate.get("remote_cover_url") or candidate.get("cover_url")):
        try:
            remote_url = candidate.get("remote_cover_url") or candidate.get("cover_url")
            filename = download_cover_to_cache(
                series_id,
                str(remote_url),
                timeout=8.0,
            )
            if filename:
                session = SessionFactory()
                try:
                    stmt = update(MangaSeries).where(
                        MangaSeries.id == series_id, MangaSeries.metadata_updated_at == applied_at,
                        or_(MangaSeries.cover_path.is_(None), ~MangaSeries.cover_path.startswith("custom-")),
                    )
                    if automatic:
                        stmt = stmt.where(MangaSeries.metadata_locked.is_(False))
                        if not overwrite_with_bangumi:
                            stmt = stmt.where(func.coalesce(MangaSeries.cover_path, "") == "")
                    cover_downloaded = bool(session.execute(stmt.values(cover_path=filename)).rowcount)
                    session.commit()
                finally:
                    session.close()
        except Exception as error:
            logger.warning(f"系列 {series_id} 封面缓存失败：{error}")

    sync_result = sync_series_comicinfo(series_id, expected=applied_at) if sync_comicinfo else None
    return {
        "series_id": series_id,
        "synced": sync_result,
        "cover_downloaded": cover_downloaded,
    }


def _refresh_written(session, item: MangaItem, info: dict, changed: set) -> None:
    """
    回写后更新快速指纹、完整指纹与关联入库凭证，防止误报重复或创建副本。
    """
    changed.add(duplicate_keys(item))
    path = Path(item.file_path)
    item.has_comicinfo, item.comicinfo_json = True, info
    item.file_size, item.mtime_ns = _file_stamp(path)
    item.content_hash = compute_fast_hash(path)
    item.full_hash = compute_full_hash(path)
    item.updated_at = time.time()
    changed.add(duplicate_keys(item))
    for rec in session.scalars(select(MangaIngestRecord).where(MangaIngestRecord.series_id == item.series_id)):
        if item.file_path in (rec.target_paths or []):
            rec.fingerprints = {
                key: {**value, "target": item.full_hash} if value["path"] == item.file_path else value
                for key, value in (rec.fingerprints or {}).items()
            }


def sync_series_comicinfo(series_id: int, *, expected: float | None = None) -> dict[str, Any]:
    """
    仅回写正常且未被后续编辑替代的系列，保留翻译者、备注等已有字段。
    """
    policy = load_manga_settings().storage_policy
    messages = []
    ok_count = 0
    changed = set()
    with SessionFactory() as session:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise ValueError(f"未找到系列 ID={series_id}")
        if policy == "original" or (expected and expected != series.metadata_updated_at):
            return {"ok": 0, "failed": 0, "messages": ["原始收藏或元数据已更新，跳过同步"]}
        items = session.scalars(select(MangaItem).where(
            MangaItem.series_id == series_id, MangaItem.missing.is_(False), MangaItem.availability == "available",
            MangaItem.is_corrupt.is_(False)))
        for item in items:
            path = Path(item.file_path)
            try:
                info = {**(read_comicinfo(path) or {}), **comicinfo_from_series_and_item(series, item)}
                ok, message = write_comicinfo(path, info, policy=policy)
                if ok:
                    _refresh_written(session, item, info, changed)
                    ok_count += 1
                else:
                    messages.append(f"{item.file_name}: {message}")
            except OSError as error:
                messages.append(f"{item.file_name}: {error}")
        if changed:
            recompute_duplicates(session, changed)
        session.commit()
    return {"ok": ok_count, "failed": len(messages), "messages": messages[:20]}


def _select_scrape_targets(limit: int, force: bool, series_id: int | None = None, retry_only: bool = False) -> list[tuple[int, str, list[str]]]:
    """
    优先从未尝试的系列，其次为到期重试；强制刷新也不能越过锁。
    """
    with SessionFactory() as db:
        stmt = select(MangaSeries).where(MangaSeries.metadata_locked.is_(False))
        if retry_only:
            stmt = stmt.where(MangaSeries.next_retry_at <= time.time(), MangaSeries.scrape_status == "error",
                              MangaSeries.scrape_attempts < 5)
        if series_id is not None:
            stmt = stmt.where(MangaSeries.id == series_id)
        if not force:
            stmt = stmt.where(or_(MangaSeries.metadata_id.is_(None), MangaSeries.metadata_id == ""),
                              or_(MangaSeries.next_retry_at.is_(None), MangaSeries.next_retry_at <= time.time()))
        stmt = stmt.order_by(MangaSeries.last_scrape_at.asc().nullsfirst(), MangaSeries.id).limit(min(200, max(1, limit)))
        return [(row.id, row.title, list(dict.fromkeys(t for t in (row.title, row.title_zh, row.title_ja, row.title_en) if t)))
                for row in db.scalars(stmt)]


def has_due_retries() -> bool:
    """
    定时器仅自动重试到期的临时错误，不反复提交低分或歧义作品。
    """
    return bool(_select_scrape_targets(1, False, retry_only=True))


def _auto_match(sid: int, title: str, queries: list[str], sync: bool, use_ai: bool = False) -> dict:
    """
    入库与批量任务共用匹配、冲突处理和指数退避。开启 use_ai 时会在未命中或歧义时调用 AI 清洗与消歧。
    """
    result = {"series_id": sid, "title": title, "status": "missed", "message": "没有匹配结果"}
    try:
        # 同一作品跨源 ID 各异，只在单源内部做歧义判断；已绑定的系列仅刷新原条目。
        with SessionFactory() as db:
            series = db.get(MangaSeries, sid)
            bound = series and series.metadata_id and {
                "source": series.metadata_source or "bangumi", "id": series.metadata_id,
            }
        failures = {}
        ambiguous = False
        ai_cleaned: dict | None = None
        ai_attempted = False
        preferred = load_manga_settings().preferred_sources
        order = dict.fromkeys(key for key in [*preferred, *SOURCES] if key in SOURCES)
        for source in ([bound["source"]] if bound else order):
            best = bound
            low_pool: list[dict] = []
            if not best:
                queue = list(queries)
                seen_queries = {q.strip().lower() for q in queue if q and q.strip()}
                idx = 0
                while idx < len(queue):
                    query = queue[idx]
                    idx += 1
                    candidates, errors = search_metadata_candidates(query, sources=[source], limit_per_source=5)
                    if errors:
                        failures.update(errors)
                        break
                    if candidates:
                        ranked = sorted(((max(title_match_score(q, c) for q in queue), c) for c in candidates),
                                        key=lambda pair: pair[0], reverse=True)
                        score, first = ranked[0]
                        result.update(score=score, matched_title=first.get("title"))
                        if score >= AUTO_MATCH_THRESHOLD and not any(
                            score - other < .05 and c["id"] != first["id"] for other, c in ranked[1:]
                        ):
                            best = first
                            break
                        if score < AUTO_MATCH_THRESHOLD:
                            result.update(status="low_confidence", message="标题匹配度不足")
                        else:
                            ambiguous = True
                        for _, cand in ranked:
                            if not any(existing["id"] == cand["id"] for existing in low_pool):
                                low_pool.append(cand)
                    if not best and idx >= len(queue) and use_ai and not ai_attempted:
                        ai_attempted = True
                        try:
                            from app.adapters.external.manga_identify import clean_scrape_query

                            ai_cleaned = clean_scrape_query(title)
                            for alt in (ai_cleaned["query"], *ai_cleaned["alt_queries"]):
                                if alt and alt.strip().lower() not in seen_queries:
                                    seen_queries.add(alt.strip().lower())
                                    queue.append(alt.strip())
                        except (ValueError, OSError):
                            pass
                if not best and use_ai and low_pool:
                    try:
                        from app.adapters.external.manga_identify import pick_best_candidate

                        picked = pick_best_candidate(
                            title,
                            low_pool,
                            author=ai_cleaned.get("author") if ai_cleaned else None,
                            year=ai_cleaned.get("year") if ai_cleaned else None,
                        )
                        if picked is not None:
                            best = low_pool[picked]
                            ambiguous = False
                            result["ai_picked"] = True
                    except (ValueError, OSError):
                        pass
            if not best:
                continue
            try:
                applied = apply_candidate_to_series(
                    sid,
                    best,
                    lock=False,
                    sync_comicinfo=sync,
                    ai_picked=bool(result.get("ai_picked")),
                )
            except BangumiError as error:
                failures[source] = str(error)
                continue
            if applied.get("skipped"):
                result.update(status="skipped", message=applied["reason"])
                if not bound and applied["reason"] == "刷新后候选与原系列不符":
                    continue
            else:
                result.update(status="matched", message="已匹配", metadata_source=source, metadata_id=best["id"])
            break
        else:
            if ambiguous:
                result.update(status="ambiguous", message="多个相近候选，请手动匹配")
            elif failures:
                result.update(status="error", message="；".join(f"{key}: {msg}" for key, msg in failures.items()))
    except Exception as error:
        result.update(status="error", message=str(error))
    with SessionFactory() as db:
        row = db.get(MangaSeries, sid)
        if row and not row.metadata_locked:
            now = time.time()
            success = result["status"] == "matched"
            db.execute(update(MangaSeries).where(MangaSeries.id == sid, MangaSeries.metadata_locked.is_(False)).values(
                scrape_attempts=MangaSeries.scrape_attempts + 1, last_scrape_at=now, scrape_status=result["status"],
                scrape_error=None if success else result["message"],
                next_retry_at=None if success else now + min(86400, 600 * 2 ** min(8, row.scrape_attempts)),
            ))
            db.commit()
    return result


def scrape_unmatched_series(*, limit: int = 20, force: bool = False, series_id: int | None = None,
                            sync: bool | None = None, retry_only: bool = False, use_ai: bool = False) -> dict[str, Any]:
    """
    按队列顺序处理一批系列，单系列错误不影响后续任务。
    """
    if sync is None:
        sync = load_manga_settings().auto_sync_comicinfo
    targets = _select_scrape_targets(limit, force, series_id, retry_only)
    details = []
    matched = 0
    _update_scrape_state(running=True, started_at=time.time(), finished_at=None, total=len(targets), processed=0,
                         matched=0, missed=0, details=[], error=None)
    try:
        for index, (sid, title, queries) in enumerate(targets, start=1):
            checkpoint(processed=index - 1, total=len(targets), current_title=title)
            _update_scrape_state(current_title=title)
            result = _auto_match(sid, title, queries, sync, use_ai=use_ai)
            matched += int(result["status"] == "matched")
            details.append(result)
            _update_scrape_state(processed=index, matched=matched, missed=index - matched, details=details[-100:])
        return {"processed": len(details), "matched": matched, "missed": len(details) - matched, "details": details}
    finally:
        _update_scrape_state(running=False, current_title="", finished_at=time.time())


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
        info = {**(read_comicinfo(path) or {}), **info}
        ok, msg = write_comicinfo(path, info, policy=load_manga_settings().storage_policy)
        if not ok:
            raise RuntimeError(msg)
        changed = set()
        _refresh_written(session, item, info, changed)
        recompute_duplicates(session, changed)
        session.commit()
        return {"ok": True, "message": msg}
    finally:
        session.close()
