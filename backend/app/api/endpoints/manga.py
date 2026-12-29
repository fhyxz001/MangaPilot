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
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from fastapi import Depends, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.responses import Response as FastAPIResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.archive import convert_to_cbz
from app.application.manga.bangumi import BangumiError, BangumiNotFound
from app.application.manga.comicinfo import comicinfo_from_series_and_item
from app.application.manga.ingest import (
    get_ingest_status,
    ingest_source_path,
    list_completed_candidates,
    start_qbittorrent_ingest_background,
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
from app.application.manga.metadata import (
    apply_candidate_to_series,
    get_bangumi_subject_candidate,
    get_scrape_status,
    read_item_comicinfo,
    search_metadata_candidates,
    start_scrape_background,
    sync_series_comicinfo,
    write_item_comicinfo,
)
from app.application.manga.scanner import (
    get_scan_status,
    recompute_duplicates,
    run_shelf_scan,
    start_shelf_scan_background,
)
from app.application.manga.settings import (
    MangaSettings,
    get_cover_cache_dir,
    load_manga_settings,
    save_manga_settings,
)
from app.db.models.manga import MangaIngestRecord, MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.schemas.response import Response as _SchemaResponse

router = ResponseAPIRouter()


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
        "metadata_updated_at": series.metadata_updated_at,
        "item_count": int(stats.get("item_count", 0)),
        "corrupt_count": int(stats.get("corrupt_count", 0)),
        "duplicate_count": int(stats.get("duplicate_count", 0)),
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


@router.get("/stats", summary="漫画书架统计概览")
def get_stats(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        series_count = session.execute(select(func.count(MangaSeries.id))).scalar() or 0
        item_count = session.execute(
            select(func.count(MangaItem.id)).where(MangaItem.missing.is_(False))
        ).scalar() or 0
        corrupt_count = session.execute(
            select(func.count(MangaItem.id)).where(MangaItem.missing.is_(False), MangaItem.is_corrupt.is_(True))
        ).scalar() or 0
        dup_count = session.execute(
            select(func.count(MangaItem.id)).where(MangaItem.missing.is_(False), MangaItem.is_duplicate.is_(True))
        ).scalar() or 0
        missing_count = session.execute(
            select(func.count(MangaItem.id)).where(MangaItem.missing.is_(True))
        ).scalar() or 0
        total_size = session.execute(
            select(func.coalesce(func.sum(MangaItem.file_size), 0)).where(MangaItem.missing.is_(False))
        ).scalar() or 0
        comicinfo_count = session.execute(
            select(func.count(MangaItem.id)).where(MangaItem.missing.is_(False), MangaItem.has_comicinfo.is_(True))
        ).scalar() or 0
        ingest_completed = session.execute(
            select(func.count(MangaIngestRecord.id)).where(MangaIngestRecord.status == "completed")
        ).scalar() or 0
        return _SchemaResponse(
            success=True,
            data={
                "series_count": int(series_count),
                "item_count": int(item_count),
                "corrupt_count": int(corrupt_count),
                "duplicate_count": int(dup_count),
                "missing_count": int(missing_count),
                "comicinfo_count": int(comicinfo_count),
                "total_size": int(total_size),
                "ingest_completed": int(ingest_completed),
                "scan": get_scan_status(),
                "ingest": get_ingest_status(),
                "scrape": get_scrape_status(),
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


_ALLOWED_PROXY_HOSTS = frozenset({
    "lain.bgm.tv",
    "cover.bangumi.tv",
    "api.bgm.tv",
    "bgm.tv",
})


@router.get("/proxy-image", summary="代理加载外部刮削源封面缩略图（解决 ORB/防盗链拦截）")
def proxy_cover_image(url: str = Query(..., min_length=8)) -> FastAPIResponse:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").lower() not in _ALLOWED_PROXY_HOSTS:
        raise HTTPException(status_code=400, detail="不支持的图片代理域名")
    try:
        with httpx.Client(
            timeout=10.0,
            headers={"User-Agent": "MangaPilot/1.0 (https://github.com/fhyxz001/MangaPilot)"},
            follow_redirects=True,
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            final_host = (resp.url.host or "").lower()
            if final_host not in _ALLOWED_PROXY_HOSTS:
                raise HTTPException(status_code=400, detail="图片重定向目标不在允许列表")
            ctype = (resp.headers.get("content-type") or "image/jpeg").split(";", 1)[0].strip()
            if not ctype.startswith("image/"):
                raise HTTPException(status_code=502, detail="目标响应不是图片")
            return FastAPIResponse(
                content=resp.content,
                media_type=ctype,
                headers={"Cache-Control": "public, max-age=86400"},
            )
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"拉取外部封面失败：{error}") from error


# ==================== 书架扫描 ====================


@router.post("/scan", summary="启动书架扫描（增量或全量）")
def trigger_scan(
    payload: ScanRequest,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    status = start_shelf_scan_background(roots=payload.roots, force=payload.force)
    return _SchemaResponse(
        success=True,
        message="已启动全量扫描" if payload.force else "已启动增量扫描",
        data=status,
    )


@router.get("/scan/status", summary="查询书架扫描进度")
def scan_status(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=get_scan_status())


@router.delete("/missing", summary="清理已缺失文件记录")
def purge_missing(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        rows = session.execute(select(MangaItem).where(MangaItem.missing.is_(True))).scalars().all()
        removed = len(rows)
        for row in rows:
            session.delete(row)
        session.flush()
        recompute_duplicates(session)
        session.commit()
        return _SchemaResponse(success=True, message=f"已清理 {removed} 条缺失记录", data={"removed": removed})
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
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    """
    组合筛选书架系列，按非缺失文件汇总数量和大小。

    :param q: 书名、简介、别名、作者、社团或标签关键词
    :param status: 连载状态，all 表示不限
    :param tag: 标签关键词
    :param author: 作者或社团关键词
    :param only_issues: 仅显示包含损坏或重复文件的系列
    :param sort: 标题、年份、评分或最近更新时间
    :param page: 页码，从 1 开始
    :param count: 每页系列数
    :param _: 管理员依赖
    :return: 当前页的系列、文件统计及匹配总数
    """
    session = SessionFactory()
    try:
        stmt = select(MangaSeries)
        if status and status != "all":
            stmt = stmt.where(MangaSeries.status == status)

        # 条目只在数据库内聚合，避免每次搜索都反序列化全库的 ComicInfo。
        totals = (
            select(
                MangaItem.series_id,
                func.count().label("item_count"),
                func.count().filter(MangaItem.is_corrupt.is_(True)).label("corrupt_count"),
                func.count().filter(MangaItem.is_duplicate.is_(True)).label("duplicate_count"),
                func.sum(MangaItem.file_size).label("total_size"),
            )
            .where(MangaItem.missing.is_(False), MangaItem.series_id.is_not(None))
            .group_by(MangaItem.series_id)
        )
        stats_map = {row["series_id"]: dict(row) for row in session.execute(totals).mappings()}

        # SQLite 与 PostgreSQL 的 JSON 编码不同，统一在同一轮筛选中匹配文本与数组。
        filtered: list[MangaSeries] = []
        tag_kw = (tag or "").strip().lower()
        author_kw = (author or "").strip().lower()
        q_kw = (q or "").strip().lower()
        for r in session.scalars(stmt):
            if q_kw:
                fields = (
                    r.title, r.title_zh, r.title_ja, r.title_en, r.summary,
                    *(r.aliases or []), *(r.authors or []), *(r.circles or []), *(r.tags or []),
                )
                if not any(q_kw in str(value).lower() for value in fields if value):
                    continue
            if tag_kw and not any(tag_kw in str(t).lower() for t in (r.tags or [])):
                continue
            if author_kw and not any(author_kw in str(a).lower() for a in [*(r.authors or []), *(r.circles or [])]):
                continue
            if only_issues:
                st = stats_map.get(r.id) or {}
                if not st.get("corrupt_count") and not st.get("duplicate_count"):
                    continue
            filtered.append(r)

        if sort == "title":
            filtered.sort(key=lambda r: (r.title or "").lower())
        elif sort == "year":
            filtered.sort(key=lambda r: (r.year or 0, r.updated_at or 0), reverse=True)
        elif sort == "rating":
            filtered.sort(key=lambda r: (r.rating or 0.0, r.updated_at or 0), reverse=True)
        else:
            filtered.sort(key=lambda r: r.updated_at or 0, reverse=True)

        total = len(filtered)
        start = (page - 1) * count
        page_rows = filtered[start: start + count]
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
            select(MangaItem).where(MangaItem.series_id == series_id)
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
            "total_size": sum(int(i.file_size or 0) for i in items if not i.missing),
        }
        return _SchemaResponse(
            success=True,
            data={
                "series": _serialize_series(series, stats),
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
        data = payload.model_dump(exclude_unset=True)
        do_sync = bool(data.pop("sync_comicinfo", True))
        for key, val in data.items():
            setattr(series, key, val)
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
        for item in items:
            session.delete(item)
        session.delete(series)
        session.flush()
        recompute_duplicates(session)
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
        stmt = select(MangaItem)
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
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(MangaItem.title.ilike(like), MangaItem.file_name.ilike(like)))
        rows = session.execute(stmt.order_by(desc(MangaItem.updated_at))).scalars().all()
        total = len(rows)
        start = (page - 1) * count
        return _SchemaResponse(
            success=True,
            data={"items": [_serialize_item(r) for r in rows[start: start + count]], "total": total, "page": page, "count": count},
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
                    "内容哈希一致"
                    if key.startswith("hash:")
                    else "内容哈希或同系列卷/话号重复"
                    if key.startswith("mixed:")
                    else "同系列同卷/话号重复"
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
    session = SessionFactory()
    try:
        item = session.get(MangaItem, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="漫画条目不存在")
        src = Path(item.file_path)
        if not src.exists():
            return _SchemaResponse(success=False, message="源文件不存在")
        series = session.get(MangaSeries, item.series_id) if item.series_id else None
        dest = src.with_suffix(".cbz") if src.is_file() else src.parent / f"{src.name}.cbz"
        ci = comicinfo_from_series_and_item(series, item) if series else item.comicinfo_json
        ok, msg, pages = convert_to_cbz(src, dest, comicinfo=ci)
        if not ok:
            return _SchemaResponse(success=False, message=msg)
        settings = load_manga_settings()
        dest_resolved = dest.resolve()
        matched_root = next(
            (str(Path(r).resolve()) for r in settings.library_dirs if r and dest_resolved.is_relative_to(Path(r).resolve())),
            str(dest.parent.resolve()),
        )
        run_shelf_scan(roots=[matched_root], force=False)
        return _SchemaResponse(success=True, message=msg, data={"dest": str(dest), "page_count": pages})
    finally:
        session.close()


# ==================== 元数据刮削 ====================


@router.get("/metadata/search", summary="在线检索 Bangumi 漫画元数据候选")
def api_search_metadata(
    q: str = Query(..., min_length=1),
    limit: int = Query(default=8, ge=1, le=20),
    sources: Optional[str] = Query(default=None, description="兼容旧参数，当前仅支持 bangumi"),
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    src_list = [s.strip() for s in sources.split(",") if s.strip()] if sources else None
    candidates, errors = search_metadata_candidates(q.strip(), sources=src_list, limit_per_source=limit)
    return _SchemaResponse(success=True, data={"candidates": candidates, "errors": errors})


@router.get("/metadata/subject/{subject_id}", summary="按 Bangumi 条目 ID 获取漫画元数据候选")
def api_get_bangumi_subject(
    subject_id: str,
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    sid = subject_id.strip()
    if not sid.isdigit():
        raise HTTPException(status_code=400, detail="Bangumi 条目 ID 必须为数字")
    try:
        candidate = get_bangumi_subject_candidate(sid)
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
            sync_comicinfo=payload.sync_comicinfo,
        )
        return _SchemaResponse(success=True, message="元数据匹配已应用", data=res)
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
    status = start_scrape_background(limit=payload.limit, force=payload.force)
    return _SchemaResponse(
        success=True,
        message="已启动后台刮削任务" if status.get("running") else "刮削任务正在运行中",
        data=status,
    )


@router.get("/metadata/scrape/status", summary="查询后台批量刮削进度")
def api_scrape_status(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=get_scrape_status())


# ==================== 下载与整理入库 ====================


@router.get("/ingest/candidates", summary="列出 qBittorrent 已完成待入库种子")
def api_ingest_candidates(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    items, warning = list_completed_candidates()
    return _SchemaResponse(
        success=True,
        message=warning or "",
        data={"items": items, "warning": warning, "status": get_ingest_status()},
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
            res = ingest_source_path(
                src,
                download_hash=f"manual:{digest}",
                torrent_name=name,
                downloader="manual",
                force=payload.force,
            )
            return _SchemaResponse(
                success=res["status"] in {"completed", "skipped"},
                message=res["message"],
                data=res,
            )
        except (ValueError, FileNotFoundError) as error:
            return _SchemaResponse(success=False, message=str(error))

    status = start_qbittorrent_ingest_background(
        download_hash=payload.download_hash,
        force=payload.force,
    )
    return _SchemaResponse(success=True, message="已启动下载整理入库任务", data=status)


@router.get("/ingest/status", summary="查询当前入库任务进度")
def api_ingest_status(_: Any = Depends(get_current_active_superuser)) -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=get_ingest_status())


@router.get("/ingest/records", summary="分页查询入库历史记录")
def api_ingest_records(
    page: int = Query(default=1, ge=1),
    count: int = Query(default=30, ge=1, le=200),
    _: Any = Depends(get_current_active_superuser),
) -> _SchemaResponse[dict[str, Any]]:
    session = SessionFactory()
    try:
        rows = session.execute(
            select(MangaIngestRecord).order_by(desc(MangaIngestRecord.updated_at))
        ).scalars().all()
        total = len(rows)
        start = (page - 1) * count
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
                "message": r.message,
                "created_at": r.created_at,
                "updated_at": r.updated_at,
            }
            for r in rows[start: start + count]
        ]
        return _SchemaResponse(success=True, data={"items": items, "total": total, "page": page, "count": count})
    finally:
        session.close()
