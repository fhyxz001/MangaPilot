"""
漫画 REST API 端点（挂载于 `/api/v1/manga`）：
- 配置与概览统计
- 书架扫描（增量/全量、进度、坏包、重复、缺失清理、封面服务）
- 系列与卷/话 CRUD、手动纠错匹配、Bangumi 刮削、ComicInfo.xml 在线读写与批量回写
- 单项转换 CBZ
- qBittorrent 下载完成自动整理入库与手动路径入库
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import Depends, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.responses import Response as FastAPIResponse
from pydantic import BaseModel, Field
from sqlalchemy import Integer, case, cast, desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints import (
    manga_collection,
    manga_follow,
    manga_health,
    manga_quality,
    manga_reader,
    manga_rename,
    manga_social,
    manga_suwayomi,
    manga_u115,
    manga_updates,
    manga_versions,
)
from app.api.response import ResponseAPIRouter
from app.application.manga.bangumi import (
    BangumiCoverHostError,
    BangumiError,
    BangumiNotFound,
    fetch_cover_image,
)
from app.application.manga.ingest import (
    get_ingest_status,
    list_completed_candidates,
)
from app.application.manga.kzz import (
    KzzAuthError,
    KzzError,
    KzzNotFound,
    fetch_explore_detail,
    fetch_explore_image,
    fetch_explore_list,
    load_kzz_settings,
    save_kzz_settings,
)
from app.application.manga.local_delete import local_files, stage_delete
from app.application.manga.metadata import (
    apply_candidate_to_series,
    get_metadata_candidate,
    get_scrape_status,
    read_item_comicinfo,
    search_metadata_candidates,
    sync_series_comicinfo,
    write_item_comicinfo,
)
from app.application.manga.scanner import get_scan_status
from app.application.manga.settings import (
    MangaSettings,
    get_cover_cache_dir,
    load_manga_settings,
    save_manga_settings,
)
from app.db.adapters.manga import METADATA_FIELDS, duplicate_keys, recompute_duplicates, recycle_missing, remember
from app.db.models.manga import MangaHistory, MangaIngestRecord, MangaItem, MangaSeries, MangaTask
from app.db.session import SessionFactory
from app.schemas.response import Response as _SchemaResponse
from app.startup.composition.manga import _gate, control, submit, task_status

router = ResponseAPIRouter()
router.include_router(manga_reader.router)
router.include_router(manga_u115.router)
router.include_router(manga_rename.router)
router.include_router(manga_follow.router)
router.include_router(manga_health.router)
router.include_router(manga_collection.router)
router.include_router(manga_quality.router)
router.include_router(manga_social.router)
router.include_router(manga_updates.router)
router.include_router(manga_versions.router)
router.include_router(manga_suwayomi.router)


def _serialize_series(series: MangaSeries, item_stats: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    stats = item_stats or {}
    return {
        "id": series.id,
        "title": series.title,
        "title_zh": series.title_zh,
        "title_ja": series.title_ja,
        "title_en": series.title_en,
        "aliases": series.aliases or [],
        "authors": series.authors or [],
        "circles": series.circles or [],
        "tags": series.tags or [],
        "status": series.status,
        "reading_status": series.reading_status or "reading",
        "publisher": series.publisher,
        "year": series.year,
        "summary": series.summary,
        "rating": series.rating,
        "language": series.language,
        "cover_url": f"/api/v1/manga/covers/{series.cover_path}" if series.cover_path else None,
        "folder_path": series.folder_path,
        "metadata_source": series.metadata_source,
        "metadata_id": series.metadata_id,
        "metadata_locked": bool(series.metadata_locked),
        "scrape_status": series.scrape_status,
        "scrape_error": series.scrape_error,
        "scrape_attempts": series.scrape_attempts,
        "next_retry_at": series.next_retry_at,
        "last_scrape_at": series.last_scrape_at,
        "metadata_updated_at": series.metadata_updated_at,
        "item_count": int(stats.get("item_count", 0)),
        "corrupt_count": int(stats.get("corrupt_count", 0)),
        "duplicate_count": int(stats.get("duplicate_count", 0)),
        "archived_count": int(stats.get("archived_count", 0)),
        "total_size": int(stats.get("total_size", 0)),
        "created_at": series.created_at,
        "updated_at": series.updated_at,
    }


def _serialize_item(item: MangaItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "series_id": item.series_id,
        "title": item.title,
        "kind": item.kind,
        "volume_no": item.volume_no,
        "chapter_no": item.chapter_no,
        "number_label": item.number_label,
        "file_path": item.file_path,
        "file_name": item.file_name,
        "file_format": item.file_format,
        "file_size": item.file_size,
        "page_count": item.page_count,
        "cover_url": f"/api/v1/manga/covers/{item.cover_path}" if item.cover_path else None,
        "is_corrupt": bool(item.is_corrupt),
        "corrupt_reason": item.corrupt_reason,
        "is_duplicate": bool(item.is_duplicate),
        "duplicate_group": item.duplicate_group,
        "has_comicinfo": bool(item.has_comicinfo),
        "comicinfo": item.comicinfo_json,
        "missing": bool(item.missing),
        "availability": item.availability,
        "review_reason": item.review_reason,
        "resolution": item.resolution,
        "translator": item.translator,
        "manual_binding": item.manual_binding,
        "last_scanned_at": item.last_scanned_at,
        "updated_at": item.updated_at,
    }


class ScanRequest(BaseModel):
    roots: Optional[list[str]] = None
    force: bool = False


class SeriesUpdateRequest(BaseModel):
    title: Optional[str] = None
    title_zh: Optional[str] = None
    title_ja: Optional[str] = None
    title_en: Optional[str] = None
    aliases: Optional[list[str]] = None
    authors: Optional[list[str]] = None
    circles: Optional[list[str]] = None
    tags: Optional[list[str]] = None
    status: Optional[str] = None
    reading_status: Optional[Literal["reading", "completed", "dropped"]] = None
    publisher: Optional[str] = None
    year: Optional[int] = None
    summary: Optional[str] = None
    rating: Optional[float] = None
    language: Optional[str] = None
    metadata_locked: Optional[bool] = None
    sync_comicinfo: bool = True


class SeriesCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=512)
    title_zh: Optional[str] = None
    title_ja: Optional[str] = None
    title_en: Optional[str] = None
    aliases: list[str] = Field(default_factory=list)
    authors: list[str] = Field(default_factory=list)
    circles: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    status: str = "unknown"
    publisher: Optional[str] = None
    year: Optional[int] = None
    summary: Optional[str] = None
    folder_path: Optional[str] = None


class MetadataMatchRequest(BaseModel):
    candidate: dict[str, Any]
    lock: bool = True
    sync_comicinfo: bool = True


class ComicInfoWriteRequest(BaseModel):
    comicinfo: dict[str, Any]


class KzzSettingsUpdateRequest(BaseModel):
    cookie: str = ""


class IngestRunRequest(BaseModel):
    """
    手动入库参数。强制复核与显式创建副本互相独立。
    """
    create_copy: bool = Field(False, description="创建新的独立副本，仅支持手动路径")
    download_hash: Optional[str] = None
    source_path: Optional[str] = None
    torrent_name: Optional[str] = None
    force: bool = False


class ScrapeAllRequest(BaseModel):
    limit: int = Field(default=20, ge=1, le=200)
    force: bool = False


# ==================== 设置与统计 ====================


@router.get("/settings", summary="获取漫画功能配置")
def get_settings(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=load_manga_settings().model_dump())


@router.put("/settings", summary="保存漫画功能配置")
def update_settings(
    payload: MangaSettings,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    saved = save_manga_settings(payload)
    return _SchemaResponse(success=True, message="漫画配置已保存", data=saved.model_dump())


# ==================== 探索（kzz.moe） ====================


@router.get("/explore/settings", summary="获取探索模块 kzz.moe Cookie 配置")
def get_explore_settings(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    settings = load_kzz_settings()
    cookie = settings.cookie or ""
    return _SchemaResponse(
        success=True,
        data={
            "cookie": cookie,
            "cookie_configured": bool(cookie.strip()),
        },
    )


@router.put("/explore/settings", summary="保存探索模块 kzz.moe Cookie 配置")
def update_explore_settings(
    payload: KzzSettingsUpdateRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    settings = save_kzz_settings(payload.cookie)
    return _SchemaResponse(
        success=True,
        message="探索模块 Cookie 已保存",
        data={"cookie": settings.cookie, "cookie_configured": bool(settings.cookie)},
    )


@router.get("/explore/list", summary="获取 kzz.moe 探索海报墙列表")
def explore_list(
    page: int = Query(1, ge=1, le=999),
    category: str = Query("", description="分类，如 幽默/熱血，空为全部"),
    region: str = Query("all", description="地区：all/日本/歐美/港臺/大陸/韓國"),
    status: str = Query("all", description="状态：all/完結/連載"),
    sort: str = Query("sortpoint", description="排序：sortpoint/score/count_push/count_rise/random/newadd/lastupdate"),
    lang: str = Query("all", description="语言：all/chn/cht/chs/jpn/eng/oth"),
    size: str = Query("all", description="篇幅：all/s/m/l"),
    color: bool = Query(False, description="彩色"),
    hd: bool = Query(False, description="高清"),
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        data = fetch_explore_list(
            page,
            category=category,
            region=region,
            status=status,
            sort=sort,
            lang=lang,
            size=size,
            color=color,
            hd=hd,
        )
    except KzzAuthError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    except KzzError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return _SchemaResponse(success=True, data=data)


@router.get("/explore/detail/{comic_id}", summary="获取 kzz.moe 漫画详情")
def explore_detail(
    comic_id: str,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        data = fetch_explore_detail(comic_id)
    except KzzAuthError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    except KzzNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except KzzError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return _SchemaResponse(success=True, data=data)


@router.get("/explore/image", summary="代理加载 kzz.moe 封面图片")
def explore_image(
    url: str = Query(..., min_length=8),
    _: Any = Depends(get_current_active_superuser),
) -> FastAPIResponse:
    try:
        content, content_type = fetch_explore_image(url)
    except KzzError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return FastAPIResponse(
        content=content,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


def _dashboard_stats(session: Session) -> dict[str, Any]:
    """
    汇总在库条目的格式、近 30 天首次入库量与系列占用前十名。

    :param session: 当前统计请求的数据库会话。
    :return: 供漫画管理看板使用的聚合数据。
    """
    active = (MangaItem.missing.is_(False), MangaItem.removed_at.is_(None))
    local_active = (*active, MangaItem.availability != "archived_115")
    size = func.sum(MangaItem.file_size).label("size")
    count = func.count(MangaItem.id).label("count")
    fmt = func.lower(MangaItem.file_format)
    formats = session.execute(
        select(fmt, count, size).where(*active).group_by(fmt).order_by(count.desc(), fmt)
    )
    # 按 UTC+8 午夜划分日期，避免依赖数据库方言和服务器时区。
    today = int((time.time() + 28800) // 86400)
    start = (today - 29) * 86400 - 28800
    days = (MangaItem.created_at - start) / 86400
    # SQLite 整数转换截断正数，PostgreSQL 则会四舍五入。
    day = cast(days if session.get_bind().dialect.name == "sqlite" else func.floor(days), Integer)
    totals = dict(session.execute(
        select(day, count).where(*active, MangaItem.created_at >= start, MangaItem.created_at < start + 30 * 86400)
        .group_by(day)
    ).all())
    top = (
        select(MangaItem.series_id, count, size)
        .where(*local_active, MangaItem.series_id.is_not(None))
        .group_by(MangaItem.series_id)
        .order_by(size.desc(), MangaItem.series_id)
        .limit(10).subquery()
    )
    ranking = session.execute(
        select(MangaSeries.id, MangaSeries.title, MangaSeries.cover_path, top.c["count"], top.c.size)
        .join(top, MangaSeries.id == top.c.series_id).order_by(top.c.size.desc(), MangaSeries.id)
    )
    recent_rows = session.execute(
        select(MangaSeries.id, MangaSeries.title, MangaSeries.title_zh, MangaSeries.cover_path,
               MangaSeries.status, MangaSeries.updated_at, MangaSeries.created_at)
        .order_by(MangaSeries.updated_at.desc(), MangaSeries.id.desc())
        .limit(12)
    ).all()
    recent_ids = [row.id for row in recent_rows]
    recent_counts = dict(session.execute(
        select(MangaItem.series_id, func.count(MangaItem.id))
        .where(*active, MangaItem.series_id.in_(recent_ids))
        .group_by(MangaItem.series_id)
    ).all()) if recent_ids else {}
    return {
        "formats": [{"format": name, "count": n, "size": int(value)} for name, n, value in formats],
        "daily": [
            {"date": time.strftime("%Y-%m-%d", time.gmtime(start + 28800 + i * 86400)), "count": totals.get(i, 0)}
            for i in range(30)
        ],
        "ranking": [
            {"id": sid, "title": title, "cover_url": f"/api/v1/manga/covers/{cover}" if cover else None,
             "count": n, "size": int(value)}
            for sid, title, cover, n, value in ranking
        ],
        "recent_series": [
            {
                "id": row.id,
                "title": row.title_zh or row.title,
                "cover_url": f"/api/v1/manga/covers/{row.cover_path}" if row.cover_path else None,
                "status": row.status,
                "item_count": int(recent_counts.get(row.id, 0)),
                "updated_at": row.updated_at,
                "created_at": row.created_at,
            }
            for row in recent_rows
        ],
    }


@router.get("/stats", summary="漫画书架统计概览")
def get_stats(
    _: Any = Depends(get_current_active_superuser),
    dashboard: bool = False,
) -> _SchemaResponse[dict[str, Any]]:
    """
    查询书架概览，仅在看板请求时计算图表。

    :param _: 当前管理员。
    :param dashboard: 是否附带漫画看板数据。
    :return: 书架统计及任务状态。
    """
    session = SessionFactory()
    try:
        present = MangaItem.missing.is_(False)
        summary = session.execute(select(
            select(func.count(MangaSeries.id)).scalar_subquery().label("series_count"),
            select(func.count(MangaIngestRecord.id)).where(MangaIngestRecord.status == "completed")
            .scalar_subquery().label("ingest_completed"),
            func.count().filter(present).label("item_count"),
            func.count().filter(present, MangaItem.is_corrupt.is_(True)).label("corrupt_count"),
            func.count().filter(present, MangaItem.is_duplicate.is_(True)).label("duplicate_count"),
            func.count().filter(
                MangaItem.missing.is_(True), MangaItem.availability != "archived_115"
            ).label("missing_count"),
            func.count().filter(present, MangaItem.has_comicinfo.is_(True)).label("comicinfo_count"),
            func.coalesce(func.sum(MangaItem.file_size).filter(present), 0).label("total_size"),
        ).where(MangaItem.removed_at.is_(None))).mappings().one()
        return _SchemaResponse(
            success=True,
            data={
                **{key: int(value) for key, value in summary.items()},
                **(_dashboard_stats(session) if dashboard else {}),
                "scan": task_status("scan", get_scan_status()),
                "ingest": task_status("ingest", get_ingest_status()),
                "scrape": task_status("scrape", get_scrape_status()),
            },
        )
    finally:
        session.close()


# ==================== 封面静态资源 ====================


@router.get("/covers/{filename}", summary="读取提取的封面缩略图")
def get_cover(filename: str) -> FileResponse:
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="非法封面文件名")
    target = (get_cover_cache_dir() / safe_name).resolve()
    root = get_cover_cache_dir().resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(status_code=404, detail="封面不存在")
    return FileResponse(target, media_type="image/jpeg")


@router.get("/proxy-image", summary="代理加载外部刮削源封面缩略图（解决 ORB/防盗链拦截）")
def proxy_cover_image(url: str = Query(..., min_length=8)) -> FastAPIResponse:
    try:
        content, ctype = fetch_cover_image(url, timeout=10.0)
        return FastAPIResponse(
            content=content,
            media_type=ctype,
            headers={"Cache-Control": "public, max-age=86400"},
        )
    except BangumiCoverHostError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"拉取外部封面失败：{error}") from error


# ==================== 书架扫描 ====================


@router.post("/scan", summary="启动书架扫描（增量或全量）")
def trigger_scan(
    payload: ScanRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    status = {**get_scan_status(), **submit("scan", payload.model_dump()), "error": None}
    return _SchemaResponse(
        success=True,
        message="全量扫描已入队" if payload.force else "增量扫描已入队",
        data=status,
    )


@router.get("/scan/status", summary="查询书架扫描进度")
def scan_status(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=task_status("scan", get_scan_status()))


@router.delete("/missing", summary="清理已缺失文件记录")
def purge_missing(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        removed = recycle_missing(session)
        session.commit()
        return _SchemaResponse(success=True, message=f"已移入回收站 {removed} 条缺失记录", data={"removed": removed})
    finally:
        session.close()


# ==================== 系列管理 ====================


@router.get("/series", summary="分页查询漫画系列列表")
def list_series(
    q: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    tag: Optional[str] = Query(default=None),
    author: Optional[str] = Query(default=None),
    only_issues: bool = Query(default=False),
    sort: str = Query(default="updated_at"),
    page: int = Query(default=1, ge=1),
    count: int = Query(default=30, ge=1, le=200),
    user: Any = Depends(get_current_active_superuser),
    publisher: str = "",
    language: str = "",
    metadata: str = "",
    file_format: str = "",
    translator: str = "",
    year_from: int | None = None,
    year_to: int | None = None,
    min_rating: float | None = None,
    min_mb: float | None = None,
    max_mb: float | None = None,
    added_days: int | None = None,
    no_cover: bool = False,
    collapse_versions: bool = False,
    reading_status: Optional[str] = None,
    storage: Optional[str] = None,
    max_rating: float | None = None,
) -> _SchemaResponse[dict[str, Any]]:
    """
    组合筛选书架系列，按非缺失文件汇总数量和大小。

    :param q: 书名、简介、别名、作者、社团或标签关键词
    :param status: 连载状态，all 表示不限
    :param reading_status: 阅读状态（reading/completed/dropped），all 表示不限
    :param storage: 存储位置（local/cloud115），all 表示不限
    :param tag: 标签关键词
    :param author: 作者或社团关键词
    :param only_issues: 仅显示包含损坏或重复文件的系列
    :param publisher: 出版社关键词
    :param language: 系列语言代码
    :param metadata: 元数据来源或匹配、锁定状态
    :param file_format: 在库文件格式
    :param translator: 汉化组关键词
    :param year_from: 最早出版年份
    :param year_to: 最晚出版年份
    :param min_rating: 最低评分
    :param max_rating: 最高评分
    :param min_mb: 系列最小容量（MiB）
    :param max_mb: 系列最大容量（MiB）
    :param added_days: 最近有新条目入库的天数窗口
    :param no_cover: 仅显示未设置封面的系列
    :param collapse_versions: 分组内只展示默认阅读版本
    :param sort: 最近阅读、最近更新、最新收录、标题、年份、评分或容量
    :param page: 页码，从 1 开始
    :param count: 每页系列数
    :param user: 当前管理员用户
    :return: 当前页的系列、文件统计及匹配总数
    """
    session = SessionFactory()
    try:
        stmt = select(MangaSeries)
        if collapse_versions:
            from app.startup.composition.manga_rules import hidden_version_ids

            stmt = stmt.where(MangaSeries.id.not_in(hidden_version_ids(session)))
        if status and status != "all":
            stmt = stmt.where(MangaSeries.status == status)
        if reading_status and reading_status != "all":
            stmt = stmt.where(MangaSeries.reading_status == reading_status)

        def array_contains(column, value: str):
            """
            从 JSON 数组解码后匹配，避免 SQLite 的中文转义和跨元素误命中。
            """
            if session.get_bind().dialect.name == "postgresql":
                rows = func.json_array_elements_text(column).table_valued("value").render_derived()
            else:
                rows = func.json_each(column).table_valued("value")
            return select(1).select_from(rows).where(rows.c.value.icontains(value, autoescape=True)).exists()

        if q and q.strip():
            keyword = q.strip()
            stmt = stmt.where(or_(
                *(col.icontains(keyword, autoescape=True) for col in (MangaSeries.title, MangaSeries.title_zh,
                    MangaSeries.title_ja, MangaSeries.title_en, MangaSeries.summary)),
                *(array_contains(col, keyword) for col in (MangaSeries.aliases, MangaSeries.authors,
                                                           MangaSeries.circles, MangaSeries.tags)),
            ))
        if tag and tag.strip():
            stmt = stmt.where(array_contains(MangaSeries.tags, tag.strip()))
        if author and author.strip():
            stmt = stmt.where(or_(array_contains(MangaSeries.authors, author.strip()),
                                  array_contains(MangaSeries.circles, author.strip())))
        if year_from is not None and year_to is not None and year_from > year_to:
            raise HTTPException(status_code=422, detail="起始年份不能大于截止年份")
        if min_mb is not None and max_mb is not None and min_mb > max_mb:
            raise HTTPException(status_code=422, detail="最小容量不能大于最大容量")
        if publisher.strip():
            stmt = stmt.where(MangaSeries.publisher.icontains(publisher.strip(), autoescape=True))
        if language.strip():
            stmt = stmt.where(func.lower(MangaSeries.language) == language.strip().lower())
        if no_cover:
            stmt = stmt.where(func.coalesce(MangaSeries.cover_path, "") == "")
        if year_from is not None:
            stmt = stmt.where(MangaSeries.year >= year_from)
        if year_to is not None:
            stmt = stmt.where(MangaSeries.year <= year_to)
        if min_rating is not None and max_rating is not None and min_rating > max_rating:
            raise HTTPException(status_code=422, detail="最低评分不能大于最高评分")
        if min_rating is not None:
            stmt = stmt.where(MangaSeries.rating >= min_rating)
        if max_rating is not None:
            stmt = stmt.where(MangaSeries.rating <= max_rating)
        if storage == "cloud115":
            stmt = stmt.where(select(MangaItem.id).where(
                MangaItem.series_id == MangaSeries.id,
                MangaItem.removed_at.is_(None),
                MangaItem.availability == "archived_115",
            ).exists())
        elif storage == "local":
            stmt = stmt.where(select(MangaItem.id).where(
                MangaItem.series_id == MangaSeries.id,
                MangaItem.removed_at.is_(None),
                MangaItem.missing.is_(False),
                MangaItem.availability != "archived_115",
            ).exists())
        if metadata in ("matched", "unmatched"):
            stmt = stmt.where((func.coalesce(MangaSeries.metadata_id, "") != "") == (metadata == "matched"))
        elif metadata == "locked":
            stmt = stmt.where(MangaSeries.metadata_locked.is_(True))
        elif metadata == "error":
            stmt = stmt.where(MangaSeries.scrape_status == "error")
        elif metadata:
            stmt = stmt.where(MangaSeries.metadata_source == metadata)

        active = (MangaItem.missing.is_(False), MangaItem.removed_at.is_(None))
        filters = []
        if only_issues:
            filters.append(or_(MangaItem.is_duplicate.is_(True), MangaItem.is_corrupt.is_(True)))
        if file_format:
            filters.append(func.lower(MangaItem.file_format) == file_format.lower())
        if translator.strip():
            filters.append(MangaItem.translator.icontains(translator.strip(), autoescape=True))
        if added_days and added_days > 0:
            filters.append(MangaItem.created_at >= time.time() - added_days * 86400)
        if filters:
            stmt = stmt.where(select(MangaItem.id).where(
                MangaItem.series_id == MangaSeries.id, *active, *filters).exists())
        # 容量针对整部系列，而不是符合格式等筛选条件的部分卷册。
        if min_mb is not None or max_mb is not None or sort == "size":
            sizes = (select(MangaItem.series_id, func.sum(MangaItem.file_size).label("bytes"))
                     .where(*active).group_by(MangaItem.series_id).subquery())
            stmt = stmt.outerjoin(sizes, MangaSeries.id == sizes.c.series_id)
            size = func.coalesce(sizes.c.bytes, 0)
            if min_mb is not None:
                stmt = stmt.where(size >= min_mb * 1048576)
            if max_mb is not None:
                stmt = stmt.where(size <= max_mb * 1048576)
        total = session.scalar(stmt.with_only_columns(func.count(MangaSeries.id))) or 0
        recent = MangaSeries.updated_at.desc()
        order = {"title": (func.lower(MangaSeries.title),),
                 "rating": (MangaSeries.rating.desc().nullslast(), recent),
                 "year": (MangaSeries.year.desc().nullslast(), recent)}.get(sort, (recent,))
        if sort == "size":
            order = (size.desc(), recent)
        elif sort == "created_at":
            order = (MangaSeries.created_at.desc(),)
        elif sort == "last_read":
            from app.db.adapters import manga_reader as reader_store

            uid = getattr(user, "id", None)
            last_read_map: dict[int, float] = {}
            if uid is not None:
                rows = reader_store.recent(uid)
                item_ids = [row["item"] for row in rows]
                if item_ids:
                    item_series = {
                        item_id: (sid, created)
                        for item_id, sid, created in session.execute(
                            select(MangaItem.id, MangaItem.series_id, MangaItem.created_at).where(
                                MangaItem.id.in_(item_ids), MangaItem.series_id.is_not(None)
                            )
                        )
                    }
                    for row in rows:
                        meta = item_series.get(row["item"])
                        if meta and meta[1] == row["created"] and meta[0] not in last_read_map:
                            last_read_map[meta[0]] = float(row["updated"])
            if last_read_map:
                read_ts = case(
                    *[(MangaSeries.id == sid, ts) for sid, ts in last_read_map.items()],
                    else_=-1.0,
                )
                order = (read_ts.desc(), recent)
            else:
                order = (recent,)
        page_rows = list(session.scalars(stmt.order_by(*order, MangaSeries.id.desc()).offset((page - 1) * count).limit(count)))
        totals = (
            select(
                MangaItem.series_id,
                func.count().filter(MangaItem.missing.is_(False)).label("item_count"),
                func.count().filter(
                    MangaItem.missing.is_(False), MangaItem.is_corrupt.is_(True)
                ).label("corrupt_count"),
                func.count().filter(
                    MangaItem.missing.is_(False), MangaItem.is_duplicate.is_(True)
                ).label("duplicate_count"),
                func.coalesce(
                    func.sum(MangaItem.file_size).filter(MangaItem.missing.is_(False)), 0
                ).label("total_size"),
                func.count().filter(MangaItem.availability == "archived_115").label("archived_count"),
            )
            .where(MangaItem.removed_at.is_(None), MangaItem.series_id.in_([row.id for row in page_rows]))
            .group_by(MangaItem.series_id)
        )
        stats_map = {row["series_id"]: dict(row) for row in session.execute(totals).mappings()}

        return _SchemaResponse(
            success=True,
            data={
                "items": [_serialize_series(r, stats_map.get(r.id)) for r in page_rows],
                "total": total,
                "page": page,
                "count": count,
            },
        )
    finally:
        session.close()


@router.get("/series/{series_id}", summary="获取系列详情与卷/话列表")
def get_series_detail(
    series_id: int,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise HTTPException(status_code=404, detail="漫画系列不存在")
        items = session.execute(
            select(MangaItem).where(MangaItem.series_id == series_id, MangaItem.removed_at.is_(None))
        ).scalars().all()
        items.sort(key=lambda i: (
            1 if i.missing else 0,
            i.volume_no if i.volume_no is not None else 1e9,
            i.chapter_no if i.chapter_no is not None else 1e9,
            i.file_name.lower(),
        ))
        stats = {
            "item_count": sum(1 for i in items if not i.missing),
            "corrupt_count": sum(1 for i in items if not i.missing and i.is_corrupt),
            "duplicate_count": sum(1 for i in items if not i.missing and i.is_duplicate),
            "archived_count": sum(1 for i in items if i.availability == "archived_115"),
            "total_size": sum(int(i.file_size or 0) for i in items if not i.missing),
        }
        return _SchemaResponse(
            success=True,
            data={
                "series": _serialize_series(series, stats),
                "gaps": _number_gaps(items),
                "items": [_serialize_item(i) for i in items],
            },
        )
    finally:
        session.close()


@router.post("/series", summary="手动创建漫画系列")
def create_series(
    payload: SeriesCreateRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        now = time.time()
        series = MangaSeries(
            title=payload.title.strip(),
            title_zh=payload.title_zh,
            title_ja=payload.title_ja,
            title_en=payload.title_en,
            aliases=payload.aliases,
            authors=payload.authors,
            circles=payload.circles,
            tags=payload.tags,
            status=payload.status,
            publisher=payload.publisher,
            year=payload.year,
            summary=payload.summary,
            folder_path=payload.folder_path,
            metadata_source="manual",
            metadata_locked=True,
            created_at=now,
            updated_at=now,
        )
        session.add(series)
        session.commit()
        session.refresh(series)
        return _SchemaResponse(success=True, message="已创建漫画系列", data=_serialize_series(series))
    finally:
        session.close()


@router.put("/series/{series_id}", summary="编辑系列元数据并可选同步 ComicInfo.xml")
def update_series(
    series_id: int,
    payload: SeriesUpdateRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise HTTPException(status_code=404, detail="漫画系列不存在")
        remember(session, series, "编辑元数据")
        data = payload.model_dump(exclude_unset=True)
        do_sync = bool(data.pop("sync_comicinfo", True))
        only_reading_status = set(data.keys()) == {"reading_status"}
        for key, val in data.items():
            setattr(series, key, val)
        if only_reading_status:
            do_sync = False
        else:
            series.scrape_error = series.next_retry_at = None
            if "metadata_locked" not in data:
                series.metadata_locked = True
            series.metadata_source = series.metadata_source or "manual"
            series.metadata_updated_at = time.time()
            series.updated_at = time.time()
        session.commit()
        session.refresh(series)
        serialized = _serialize_series(series)
    finally:
        session.close()

    synced = sync_series_comicinfo(series_id) if do_sync else None
    return _SchemaResponse(
        success=True,
        message="元数据已更新" + (f"，已同步 {synced['ok']} 个 ComicInfo.xml" if synced else ""),
        data={"series": serialized, "synced": synced},
    )


class LocalDeleteRequest(BaseModel, extra='forbid'):
    """
    系列或卷册二选一，默认仅预览删除本地索引。
    """

    series_ids: list[int] = Field(default_factory=list, max_length=500, description='选中的系列编号')
    item_ids: list[int] = Field(default_factory=list, max_length=5000, description='选中的卷册编号')
    files: bool = Field(False, description='同时永久删除本地漫画文件')
    token: str = Field('', pattern=r'^(?:[0-9a-f]{64})?$', description='预览摘要，留空不执行')


def _local_selection(session: Session, req: LocalDeleteRequest) -> tuple[list[MangaSeries], list[MangaItem]]:
    """
    严格核对所选编号，不扩大到未选卷册，跳过云归档和已移出书架的条目。
    """
    if bool(req.series_ids) == bool(req.item_ids):
        raise HTTPException(400, '请选择系列或卷册')
    query = select(MangaItem).where(MangaItem.removed_at.is_(None), MangaItem.availability != 'archived_115')
    if req.series_ids:
        query = query.where(MangaItem.series_id.in_(req.series_ids))
    else:
        query = query.where(MangaItem.id.in_(req.item_ids))
    items = list(session.scalars(query.order_by(MangaItem.id)))
    if req.item_ids and len(items) != len(set(req.item_ids)):
        raise HTTPException(409, '卷册不存在、已归档或已移除，请刷新')
    ids = set(req.series_ids) or {item.series_id for item in items if item.series_id is not None}
    series = list(session.scalars(select(MangaSeries).where(MangaSeries.id.in_(ids)).order_by(MangaSeries.id)))
    if len(series) != len(ids):
        raise HTTPException(409, '系列已变化，请刷新')
    return series, items


@router.post('/local-delete', summary='预览或确认删除本地漫画', dependencies=[Depends(get_current_active_superuser)])
def local_delete(req: LocalDeleteRequest) -> _SchemaResponse[dict]:
    """
    以服务端索引生成清单；执行时重新核验，保留含云归档或隔离记录的系列。
    """
    with _gate, SessionFactory() as session:
        if session.scalar(select(MangaTask.id).where(MangaTask.status.in_(['running', 'pausing', 'cancelling'])).limit(1)):
            raise HTTPException(409, '书架任务运行中，请稍后重试')
        series, items = _local_selection(session, req)
        files = {}
        rows = []
        protected = set(session.scalars(select(MangaItem.series_id).where(
            MangaItem.series_id.in_([s.id for s in series]),
            or_(MangaItem.removed_at.is_not(None), MangaItem.availability == 'archived_115'))))
        if not items and all(s.id in protected for s in series):
            raise HTTPException(409, '没有可删除的本地漫画，已保留云归档和回收记录')
        try:
            for item in items:
                if req.files and not item.missing:
                    files.update(local_files(Path(item.file_path), item.file_format, item.file_size, item.mtime_ns))
                rows.append({'id': item.id, 'path': item.file_path, 'missing': item.missing, 'created': item.created_at,
                             'series_id': item.series_id, 'format': item.file_format})
            titles = [(s.id, s.title_zh or s.title, s.created_at) for s in series]
            snapshot = [req.series_ids, req.item_ids, req.files, titles, sorted(protected), rows,
                        [(str(p), st) for p, st in files.items()]]
            token = hashlib.sha256(json.dumps(snapshot).encode()).hexdigest()
            if not req.token:
                return _SchemaResponse(success=True, data={'token': token, 'rows': rows, 'count': len(files),
                                                           'titles': [title for _, title, _ in titles],
                                                           'paths': [str(path) for path in files]})
            if req.token != token:
                raise HTTPException(409, '删除清单已变化，请重新预览')
            with stage_delete(files) as pending:
                changed = {duplicate_keys(item) for item in items}
                for item in items:
                    session.delete(item)
                session.flush()
                remaining = set(session.scalars(select(MangaItem.series_id).where(
                    MangaItem.series_id.in_([s.id for s in series]))))
                removed = [s.id for s in series if s.id not in remaining]
                for entry in session.scalars(select(MangaHistory).where(MangaHistory.series_id.in_(removed))):
                    session.delete(entry)
                for row in series:
                    if row.id in removed:
                        session.delete(row)
                session.flush()
                recompute_duplicates(session, changed)
                session.commit()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(409, '本地文件不存在、被占用或无权限，请重新扫描并检查目录') from exc
        return _SchemaResponse(success=True, data={'removed': removed, 'pending': pending})


@router.delete("/series/{series_id}", summary="删除系列记录（默认不删除磁盘文件）")
def delete_series(
    series_id: int,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise HTTPException(status_code=404, detail="漫画系列不存在")
        items = session.execute(select(MangaItem).where(MangaItem.series_id == series_id)).scalars().all()
        if any(item.availability == 'quarantined' for item in items):
            raise HTTPException(409, '请先在质量与空间中处理该系列的隔离副本')
        changed = {duplicate_keys(item) for item in items}
        for item in items:
            session.delete(item)
        # SQLite 可能复用最大主键，删除索引后旧快照不得出现在新建系列中。
        for entry in session.scalars(select(MangaHistory).where(MangaHistory.series_id == series_id)):
            session.delete(entry)
        session.delete(series)
        session.flush()
        recompute_duplicates(session, changed)
        session.commit()
        return _SchemaResponse(success=True, message=f"已删除系列及 {len(items)} 条索引记录（磁盘文件未动）")
    finally:
        session.close()


# ==================== 条目、坏包、重复、ComicInfo ====================


@router.get("/items", summary="查询漫画卷/话条目（支持坏包/重复/缺失/格式筛选）")
def list_items(
    series_id: Optional[int] = Query(default=None),
    is_corrupt: Optional[bool] = Query(default=None),
    is_duplicate: Optional[bool] = Query(default=None),
    missing: Optional[bool] = Query(default=False),
    file_format: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    count: int = Query(default=50, ge=1, le=200),
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        stmt = select(MangaItem).where(MangaItem.removed_at.is_(None))
        if series_id is not None:
            stmt = stmt.where(MangaItem.series_id == series_id)
        if is_corrupt is not None:
            stmt = stmt.where(MangaItem.is_corrupt.is_(is_corrupt))
        if is_duplicate is not None:
            stmt = stmt.where(MangaItem.is_duplicate.is_(is_duplicate))
        if missing is not None:
            stmt = stmt.where(MangaItem.missing.is_(missing))
        if file_format and file_format != "all":
            stmt = stmt.where(MangaItem.file_format == file_format)
        if q and q.strip():
            stmt = stmt.where(or_(MangaItem.title.icontains(q.strip(), autoescape=True),
                                  MangaItem.file_name.icontains(q.strip(), autoescape=True)))
        total = session.scalar(stmt.with_only_columns(func.count(MangaItem.id))) or 0
        rows = session.scalars(stmt.order_by(MangaItem.updated_at.desc(), MangaItem.id.desc()).limit(count).offset((page - 1) * count))
        return _SchemaResponse(
            success=True,
            data={"items": [_serialize_item(r) for r in rows], "total": total, "page": page, "count": count},
        )
    finally:
        session.close()


@router.get("/duplicates", summary="按分组查询重复漫画条目")
def list_duplicates(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[list[dict[str, Any]]]:
    session = SessionFactory()
    try:
        rows = session.execute(
            select(MangaItem).where(MangaItem.missing.is_(False), MangaItem.is_duplicate.is_(True))
        ).scalars().all()
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            key = r.duplicate_group or "unknown"
            groups.setdefault(key, []).append(_serialize_item(r))
        result = [
            {
                "group": key,
                "reason": (
                    "完全重复（完整文件校验一致）"
                    if key.startswith("hash:")
                    else "含完全重复与同卷不同版本"
                    if key.startswith("mixed:")
                    else "同卷不同版本"
                ),
                "items": items,
            }
            for key, items in sorted(groups.items(), key=lambda kv: -len(kv[1]))
            if len(items) >= 2
        ]
        return _SchemaResponse(success=True, data=result)
    finally:
        session.close()


@router.get("/items/{item_id}/comicinfo", summary="读取条目的 ComicInfo.xml")
def api_read_comicinfo(
    item_id: int,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        return _SchemaResponse(success=True, data=read_item_comicinfo(item_id))
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/items/{item_id}/comicinfo", summary="写入条目的 ComicInfo.xml")
def api_write_comicinfo(
    item_id: int,
    payload: ComicInfoWriteRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        res = write_item_comicinfo(item_id, payload.comicinfo)
        return _SchemaResponse(success=True, message=res["message"], data=res)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RuntimeError as error:
        return _SchemaResponse(success=False, message=str(error))


@router.post("/items/{item_id}/convert-cbz", summary="将单个条目转换为标准 CBZ 并保留 ComicInfo.xml")
def api_convert_item_cbz(
    item_id: int,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    result = submit("convert", {"item_id": item_id}, wait=True)
    return _SchemaResponse(success=result["task_status"] == "completed",
                           message=result.get("error") or result.get("message") or "转换中断", data=result)


# ==================== 元数据刮削 ====================


@router.get("/metadata/search", summary="多源检索漫画元数据候选")
def api_search_metadata(
    q: str = Query(..., min_length=1),
    limit: int = Query(default=8, ge=1, le=20),
    sources: Optional[str] = Query(default=None, description="检索来源，逗号分隔：bangumi、anilist、mangadex"),
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    src_list = [s.strip() for s in sources.split(",") if s.strip()] if sources else None
    candidates, errors = search_metadata_candidates(q.strip(), sources=src_list, limit_per_source=limit)
    return _SchemaResponse(success=True, data={"candidates": candidates, "errors": errors})


@router.get("/metadata/subject/{subject_id}", summary="按来源与条目 ID 获取漫画元数据候选")
def api_get_bangumi_subject(
    subject_id: str,
    _: Any = Depends(get_current_active_superuser),
    source: Literal["bangumi", "anilist", "mangadex"] = "bangumi",
) -> _SchemaResponse[dict[str, Any]]:
    sid = subject_id.strip()
    if source != "mangadex" and not sid.isdigit():
        raise HTTPException(status_code=400, detail="条目 ID 必须为数字")
    try:
        candidate = get_metadata_candidate(source, sid)
        return _SchemaResponse(success=True, data={"candidate": candidate})
    except BangumiNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except BangumiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/series/{series_id}/metadata/match", summary="手动绑定元数据源结果并可选回写 ComicInfo.xml")
def api_match_series_metadata(
    series_id: int,
    payload: MetadataMatchRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        res = apply_candidate_to_series(
            series_id,
            payload.candidate,
            lock=payload.lock,
            manual=True,
            sync_comicinfo=payload.sync_comicinfo,
        )
        return _SchemaResponse(success=True, message="元数据匹配已应用", data=res)
    except BangumiNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except BangumiError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/series/{series_id}/metadata/sync-comicinfo", summary="批量将该系列元数据回写至所有 ComicInfo.xml")
def api_sync_series_comicinfo(
    series_id: int,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        res = sync_series_comicinfo(series_id)
        return _SchemaResponse(
            success=True,
            message=f"同步完成：成功 {res['ok']}，失败 {res['failed']}",
            data=res,
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/metadata/scrape-all", summary="后台批量自动刮削未锁定/未匹配的系列")
def api_scrape_all(
    payload: ScrapeAllRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    status = {**get_scrape_status(), **submit("scrape", payload.model_dump()), "error": None}
    return _SchemaResponse(
        success=True,
        message="刮削任务已入队",
        data=status,
    )


@router.get("/metadata/scrape/status", summary="查询后台批量刮削进度")
def api_scrape_status(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=task_status("scrape", get_scrape_status()))


# ==================== 下载与整理入库 ====================


@router.get("/ingest/candidates", summary="列出 qBittorrent 已完成待入库种子")
def api_ingest_candidates(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    items, warning = list_completed_candidates()
    return _SchemaResponse(
        success=True,
        message=warning or "",
        data={"items": items, "warning": warning, "status": task_status("ingest", get_ingest_status())},
    )


@router.post("/ingest/run", summary="执行 qBittorrent 自动入库或手动本地路径入库")
def api_ingest_run(
    payload: IngestRunRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    if payload.source_path:
        src = Path(payload.source_path)
        name = payload.torrent_name or src.name
        digest = hashlib.sha1(f"{src.resolve()}".encode("utf-8", errors="ignore")).hexdigest()[:16]
        try:
            res = submit("ingest", {"source_path": str(src.resolve()), "download_hash": f"manual:{digest}",
                                    "torrent_name": name, "downloader": "manual", "force": payload.force,
                                    "create_copy": payload.create_copy}, wait=True)
            return _SchemaResponse(
                success=res["task_status"] == "completed",
                message=res.get("error") or res.get("message") or "入库中断",
                data=res,
            )
        except (ValueError, FileNotFoundError) as error:
            return _SchemaResponse(success=False, message=str(error))

    if payload.create_copy:
        raise HTTPException(status_code=400, detail="仅手动入库允许显式创建副本")
    status = submit("ingest", {"download_hash": payload.download_hash, "force": payload.force})
    return _SchemaResponse(success=True, message="下载整理任务已入队", data=status)


@router.get("/ingest/status", summary="查询当前入库任务进度")
def api_ingest_status(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=task_status("ingest", get_ingest_status()))


@router.get("/ingest/records", summary="分页查询入库历史记录")
def api_ingest_records(
    page: int = Query(default=1, ge=1),
    count: int = Query(default=30, ge=1, le=200),
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        rows = session.execute(
            select(MangaIngestRecord).order_by(desc(MangaIngestRecord.updated_at), desc(MangaIngestRecord.id))
            .limit(count).offset((page - 1) * count)
        ).scalars().all()
        total = session.scalar(select(func.count(MangaIngestRecord.id))) or 0
        items = [
            {
                "id": r.id,
                "download_hash": r.download_hash,
                "downloader": r.downloader,
                "torrent_name": r.torrent_name,
                "source_path": r.source_path,
                "series_id": r.series_id,
                "target_paths": r.target_paths or [],
                "status": r.status,
                "stage": r.stage,
                "message": r.message,
                "created_at": r.created_at,
                "updated_at": r.updated_at,
            }
            for r in rows
        ]
        return _SchemaResponse(success=True, data={"items": items, "total": total, "page": page, "count": count})
    finally:
        session.close()


def _number_gaps(items: list[MangaItem]) -> dict[str, list[str]]:
    """
    按卷和话分别从 1 检查至已收录最大整数编号，番外小数不填洞，不推测未发行尾卷。
    """
    result = {}
    for label, field in (("volumes", "volume_no"), ("chapters", "chapter_no")):
        numbers = {int(n) for item in items if not item.missing and (n := getattr(item, field)) is not None
                   and n > 0 and float(n).is_integer()}
        previous = 0
        gaps = []
        for number in sorted(numbers):
            if number > previous + 1:
                gaps.append(str(previous + 1) if number == previous + 2 else f"{previous + 1}–{number - 1}")
            previous = number
        result[label] = gaps
    return result


class BindRequest(BaseModel):
    """
    选择若干条目或一个待合并的完整系列，绑定至已有或新建系列。
    """
    item_ids: list[int] = Field(default_factory=list, max_length=500, description="选中的条目编号")
    source_id: int | None = Field(None, gt=0, description="整体合并的来源系列")
    target_id: int | None = Field(None, gt=0, description="目标系列编号")
    title: str = Field("", max_length=512, description="拆分或整理时的新系列标题")


@router.post("/organize", summary="人工归属、合并或拆分漫画系列，不移动磁盘文件")
def organize(payload: BindRequest, _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    """
    人工绑定在后续全量扫描中保持有效，整体合并时采用目标系列的元数据。
    """
    if bool(payload.item_ids) == bool(payload.source_id) or bool(payload.title.strip()) == bool(payload.target_id):
        raise HTTPException(400, "请分别指定唯一来源和目标")
    with SessionFactory() as db:
        source = db.get(MangaSeries, payload.source_id) if payload.source_id else None
        if payload.source_id and (not source or payload.source_id == payload.target_id):
            raise HTTPException(400, "来源系列不存在或与目标相同")
        stmt = select(MangaItem).where(MangaItem.series_id == payload.source_id if source else MangaItem.id.in_(payload.item_ids))
        rows = list(db.scalars(stmt))
        if any(row.availability == 'quarantined' for row in rows):
            raise HTTPException(409, '请先处理隔离副本，再调整系列归属')
        if not rows or (not source and len(rows) != len(set(payload.item_ids))):
            raise HTTPException(409, "条目已变更，请刷新后重试")
        if payload.target_id:
            target = db.get(MangaSeries, payload.target_id)
            if not target:
                raise HTTPException(404, "目标系列不存在")
        else:
            target = MangaSeries(title=payload.title.strip(), metadata_source="manual", metadata_locked=True,
                                 cover_path=rows[0].cover_path)
            db.add(target)
            db.flush()
        action = f"合并系列：{source.title}" if source else f"人工归属 {len(rows)} 项"
        db.add(MangaHistory(series_id=target.id, action=action[:64], snapshot={
            "bindings": {str(row.id): row.series_id for row in rows},
        }))
        changed = {duplicate_keys(row) for row in rows}
        for row in rows:
            row.series_id = target.id
            row.manual_binding = True
            row.review_reason = None
            row.updated_at = time.time()
            changed.add(duplicate_keys(row))
        if source:
            remember(db, source, "合并前元数据")
            db.flush()
            for entry in db.scalars(select(MangaHistory).where(MangaHistory.series_id == source.id)):
                entry.series_id = target.id
                entry.action = f"来源 #{source.id} · {entry.action}"[:64]
            for rec in db.scalars(select(MangaIngestRecord).where(MangaIngestRecord.series_id == source.id)):
                rec.series_id = target.id
            db.flush()
            db.delete(source)
        target.updated_at = time.time()
        recompute_duplicates(db, changed)
        result = {"series_id": target.id, "count": len(rows)}
        db.commit()
        return _SchemaResponse(success=True, data=result, message="已更新系列归属，磁盘文件未改动")


@router.get("/review", summary="分页查询待整理文件、无法确认的刮削结果与回收站")
def review_items(view: Literal["review", "recycle"] = "review", page: int = Query(1, ge=1),
                 count: int = Query(30, ge=1, le=100),
                 _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    """
    聚合文件和系列问题，保留来源路径供人工核实。
    """
    with SessionFactory() as db:
        stmt = select(MangaItem, MangaSeries.scrape_error).outerjoin(MangaSeries, MangaItem.series_id == MangaSeries.id)
        if view == "recycle":
            stmt = stmt.where(MangaItem.removed_at.is_not(None), MangaItem.availability != 'quarantined')
        else:
            stmt = stmt.where(MangaItem.removed_at.is_(None), or_(
                MangaItem.series_id.is_(None), MangaItem.review_reason.is_not(None),
                MangaItem.availability != "available", MangaSeries.scrape_error.is_not(None)))
        total = db.scalar(select(func.count()).select_from(stmt.with_only_columns(MangaItem.id).subquery()))
        rows = db.execute(stmt.order_by(MangaItem.updated_at.desc(), MangaItem.id).offset((page - 1) * count).limit(count))
        return _SchemaResponse(success=True, data={"total": total, "items": [
            {**_serialize_item(row), "review_reason": row.review_reason or error} for row, error in rows]})


@router.post("/items/{item_id}/restore", summary="还原回收站索引，等待下一次扫描核验")
def restore_item(item_id: int, _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    """
    恢复只针对索引记录，不声明磁盘文件已可用。
    """
    with SessionFactory() as db:
        row = db.get(MangaItem, item_id)
        if not row or not row.removed_at:
            raise HTTPException(404, "回收站中没有此条目")
        if row.availability == 'quarantined':
            raise HTTPException(409, '隔离文件请从质量与空间面板恢复')
        row.removed_at, row.missing_scans, row.missing, row.availability = None, 0, False, "pending_verify"
        db.commit()
        return _SchemaResponse(success=True, message="索引已还原，等待扫描核验")


@router.get("/series/{series_id}/history", summary="查看系列操作与修改前快照")
def history(series_id: int, _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[list[dict[str, Any]]]:
    """
    返回最近一百次系列操作，按操作时间倒序。
    """
    with SessionFactory() as db:
        rows = db.scalars(select(MangaHistory).where(MangaHistory.series_id == series_id).order_by(MangaHistory.id.desc()).limit(100))
        return _SchemaResponse(success=True, data=[{"id": row.id, "action": row.action, "created_at": row.created_at,
                                                   "snapshot": row.snapshot} for row in rows])


@router.post("/series/{series_id}/history/{history_id}/restore", summary="还原指定元数据快照并锁定")
def restore_history(series_id: int, history_id: int,
                    _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    """
    先保存当前版本再还原，禁止自动回写磁盘。
    """
    with SessionFactory() as db:
        record = db.get(MangaHistory, history_id)
        series = db.get(MangaSeries, series_id)
        if not series or not record or record.series_id != series_id or "title" not in record.snapshot:
            raise HTTPException(404, "未找到元数据快照")
        remember(db, series, "还原前元数据")
        for field in METADATA_FIELDS:
            if field in record.snapshot:
                setattr(series, field, record.snapshot[field])
        series.metadata_locked = True
        series.updated_at = series.metadata_updated_at = time.time()
        db.commit()
        return _SchemaResponse(success=True, message="已还原并锁定元数据，未回写磁盘")


@router.get("/tasks", summary="查询漫画任务中心与操作历史")
def list_tasks(page: int = Query(1, ge=1), count: int = Query(20, ge=1, le=100),
               _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    """
    按最新任务优先分页，不公开可重放参数。
    """
    with SessionFactory() as db:
        rows = db.scalars(select(MangaTask).order_by(MangaTask.id.desc()).offset((page - 1) * count).limit(count))
        return _SchemaResponse(success=True, data={"total": db.scalar(select(func.count(MangaTask.id))), "items": [
            {"id": r.id, "kind": r.kind, "status": r.status, "progress": r.progress, "error": r.error,
             "created_at": r.created_at, "updated_at": r.updated_at} for r in rows]})


@router.post("/tasks/{kind}", summary="启动重复检测或封面维护任务")
def maintain(kind: Literal["duplicate", "cover"],
             _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    """
    显式维护任务与扫描共用队列。
    """
    return _SchemaResponse(success=True, data=submit(kind, {}), message="已加入任务队列")


@router.post("/tasks/{task_id}/{action}", summary="暂停、取消、恢复或重试漫画任务")
def manage_task(task_id: int, action: Literal["pause", "resume", "cancel", "retry"],
                _: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    """
    任务只在安全检查点中断。
    """
    try:
        control(task_id, action)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    return _SchemaResponse(success=True, message="任务状态已更新")
