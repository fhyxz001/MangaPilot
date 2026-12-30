"""Suwayomi-Server GraphQL 对接 REST 端点（挂载于 `/api/v1/manga/suwayomi`）。"""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import Depends, HTTPException, Query
from fastapi.responses import Response as FastAPIResponse
from pydantic import BaseModel, Field

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.suwayomi import (
    SuwayomiAuthError,
    SuwayomiClient,
    SuwayomiConfigError,
    SuwayomiError,
    SuwayomiNotFound,
    SuwayomiSettings,
    load_suwayomi_settings,
    save_suwayomi_settings,
)
from app.schemas.response import Response as _SchemaResponse

router = ResponseAPIRouter(prefix="/suwayomi", dependencies=[Depends(get_current_active_superuser)])


class SuwayomiSettingsUpdateRequest(BaseModel):
    enabled: bool = False
    base_url: str = ""
    auth_mode: Literal["none", "basic", "bearer"] = "none"
    username: str = ""
    password: str = ""
    token: str = ""
    timeout: float = Field(default=15.0, ge=2.0, le=120.0)


class SuwayomiLibraryToggleRequest(BaseModel):
    in_library: bool


class SuwayomiChapterProgressRequest(BaseModel):
    is_read: Optional[bool] = None
    last_page_read: Optional[int] = Field(default=None, ge=0)
    is_bookmarked: Optional[bool] = None


class SuwayomiEnqueueDownloadsRequest(BaseModel):
    chapter_ids: list[int] = Field(default_factory=list)


class SuwayomiDownloadControlRequest(BaseModel):
    action: Literal["start", "stop", "clear"]


class SuwayomiUpdateLibraryRequest(BaseModel):
    category_id: Optional[int] = None


def _raise_http(error: Exception) -> None:
    if isinstance(error, SuwayomiConfigError):
        raise HTTPException(status_code=400, detail=str(error)) from error
    if isinstance(error, SuwayomiAuthError):
        raise HTTPException(status_code=401, detail=str(error)) from error
    if isinstance(error, SuwayomiNotFound):
        raise HTTPException(status_code=404, detail=str(error)) from error
    raise HTTPException(status_code=502, detail=str(error)) from error


@router.get("/settings", summary="获取 Suwayomi-Server 对接配置（脱敏）")
def get_suwayomi_settings() -> _SchemaResponse[dict[str, Any]]:
    return _SchemaResponse(success=True, data=load_suwayomi_settings().to_public_dict())


@router.put("/settings", summary="保存 Suwayomi-Server 对接配置")
def update_suwayomi_settings(
    payload: SuwayomiSettingsUpdateRequest,
) -> _SchemaResponse[dict[str, Any]]:
    try:
        saved = save_suwayomi_settings(payload.model_dump(), preserve_secrets=True)
        return _SchemaResponse(success=True, message="Suwayomi 配置已保存", data=saved.to_public_dict())
    except SuwayomiError as error:
        _raise_http(error)


@router.post("/test", summary="测试 Suwayomi-Server 连通性")
def test_suwayomi_connection(
    payload: Optional[SuwayomiSettingsUpdateRequest] = None,
) -> _SchemaResponse[dict[str, Any]]:
    try:
        if payload is not None:
            existing = load_suwayomi_settings()
            data = payload.model_dump()
            if not str(data.get("password") or "").strip():
                data["password"] = existing.password
            if not str(data.get("token") or "").strip():
                data["token"] = existing.token
            settings = SuwayomiSettings.model_validate(data)
        else:
            settings = load_suwayomi_settings()
        with SuwayomiClient(settings, require_enabled=False) as client:
            info = client.health()
        return _SchemaResponse(success=True, message="连接 Suwayomi-Server 成功", data=info)
    except SuwayomiError as error:
        _raise_http(error)


@router.get("/sources", summary="列出已安装的 Suwayomi 漫画扩展源")
def list_suwayomi_sources() -> _SchemaResponse[list[dict[str, Any]]]:
    try:
        with SuwayomiClient() as client:
            return _SchemaResponse(success=True, data=client.list_sources())
    except SuwayomiError as error:
        _raise_http(error)


@router.get("/search", summary="通过 Suwayomi 扩展源检索漫画")
def search_suwayomi_manga(
    source_id: str = Query(..., min_length=1),
    q: str = Query(""),
    page: int = Query(1, ge=1),
    mode: Literal["search", "popular", "latest"] = Query("search"),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            data = client.search_source(source_id, query=q, page=page, mode=mode)
        return _SchemaResponse(success=True, data=data)
    except SuwayomiError as error:
        _raise_http(error)


@router.get("/library", summary="列出 Suwayomi 书架与分类")
def list_suwayomi_library(
    category_id: Optional[int] = Query(default=None),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            return _SchemaResponse(success=True, data=client.list_library(category_id=category_id))
    except SuwayomiError as error:
        _raise_http(error)


@router.post("/library/update", summary="触发 Suwayomi 书架章节更新检查")
def update_suwayomi_library(
    payload: Optional[SuwayomiUpdateLibraryRequest] = None,
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            data = client.trigger_library_update(category_id=payload.category_id if payload else None)
        return _SchemaResponse(success=True, message="已触发 Suwayomi 书架更新", data=data)
    except SuwayomiError as error:
        _raise_http(error)


@router.get("/manga/{manga_id}", summary="获取 Suwayomi 漫画详情与章节列表")
def get_suwayomi_manga(
    manga_id: int,
    refresh: bool = Query(False),
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            return _SchemaResponse(success=True, data=client.get_manga_detail(manga_id, refresh_chapters=refresh))
    except SuwayomiError as error:
        _raise_http(error)


@router.post("/manga/{manga_id}/library", summary="将漫画加入或移出 Suwayomi 书架追更")
def toggle_suwayomi_library(
    manga_id: int,
    payload: SuwayomiLibraryToggleRequest,
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            data = client.set_in_library(manga_id, payload.in_library)
        msg = "已加入 Suwayomi 书架" if payload.in_library else "已移出 Suwayomi 书架"
        return _SchemaResponse(success=True, message=msg, data=data)
    except SuwayomiError as error:
        _raise_http(error)


@router.get("/chapters/{chapter_id}/pages", summary="获取 Suwayomi 章节在线阅读页列表")
def get_suwayomi_chapter_pages(chapter_id: int) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            return _SchemaResponse(success=True, data=client.fetch_chapter_pages(chapter_id))
    except SuwayomiError as error:
        _raise_http(error)


@router.post("/chapters/{chapter_id}/progress", summary="同步 Suwayomi 章节已读状态与阅读页码")
def update_suwayomi_chapter_progress(
    chapter_id: int,
    payload: SuwayomiChapterProgressRequest,
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            data = client.update_chapter_progress(
                chapter_id,
                is_read=payload.is_read,
                last_page_read=payload.last_page_read,
                is_bookmarked=payload.is_bookmarked,
            )
        return _SchemaResponse(success=True, message="章节进度已同步", data=data)
    except SuwayomiError as error:
        _raise_http(error)


@router.get("/downloads", summary="查询 Suwayomi 下载队列状态")
def get_suwayomi_downloads() -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            return _SchemaResponse(success=True, data=client.download_status())
    except SuwayomiError as error:
        _raise_http(error)


@router.post("/downloads/enqueue", summary="将章节加入 Suwayomi 下载队列")
def enqueue_suwayomi_downloads(
    payload: SuwayomiEnqueueDownloadsRequest,
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            data = client.enqueue_downloads(payload.chapter_ids)
        return _SchemaResponse(success=True, message=f"已加入 {data['enqueued']} 个章节到下载队列", data=data)
    except SuwayomiError as error:
        _raise_http(error)


@router.post("/downloads/control", summary="控制 Suwayomi 下载器（start/stop/clear）")
def control_suwayomi_downloads(
    payload: SuwayomiDownloadControlRequest,
) -> _SchemaResponse[dict[str, Any]]:
    try:
        with SuwayomiClient() as client:
            data = client.control_downloads(payload.action)
        return _SchemaResponse(success=True, message="下载器指令已执行", data=data)
    except SuwayomiError as error:
        _raise_http(error)


@router.get("/image", summary="代理加载 Suwayomi 封面与章节图片（严格同源）")
def proxy_suwayomi_image(
    path: str = Query(..., min_length=1),
) -> FastAPIResponse:
    try:
        with SuwayomiClient() as client:
            content, ctype = client.fetch_image(path)
        return FastAPIResponse(
            content=content,
            media_type=ctype,
            headers={"Cache-Control": "private, max-age=3600"},
        )
    except SuwayomiError as error:
        _raise_http(error)
