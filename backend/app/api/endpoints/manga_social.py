"""个人收藏、历史、本地推荐和使用独立访问凭证的 OPDS 1.2 书目。"""

import base64
import binascii
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from xml.etree import ElementTree as ET

from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select

from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints import manga_opds
from app.api.response import ResponseAPIRouter
from app.application.manga.settings import DOUJIN_ROOT, load_manga_settings
from app.db.adapters import manga_social as store
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.schemas.response import Response as Envelope

router = ResponseAPIRouter(prefix="/social")
_User = Depends(get_current_active_superuser)
_Status = Literal["none", "want", "reading", "read", "paused", "dropped", "reread"]


class Preference(BaseModel):
    """收藏开关、个人阅读状态、十分制评分与笔记；仅更新显式提交的字段。"""

    favorite: bool = Field(False, description="收藏")
    status: _Status = Field("none", description="系列阅读状态")
    rating: int = Field(0, ge=0, le=10, description="个人评分，0 表示未评分")
    note: str = Field("", max_length=2000, description="个人笔记")


@router.get("/series/{series_id}", summary="读取系列个人偏好")
def get_series(series_id: int, user: Any = _User) -> Envelope[dict]:
    """按当前身份返回系列的个人标记。"""
    data = store.preference(user.id, series_id)
    if data is None:
        raise HTTPException(404, "该漫画已移出书架")
    return Envelope(success=True, data=data)


@router.put("/series/{series_id}", summary="保存系列个人偏好")
def save_series(series_id: int, payload: Preference, user: Any = _User) -> Envelope[dict]:
    """不覆盖线上评分及刮削信息。"""
    data = store.preference(user.id, series_id, payload.model_dump(exclude_unset=True))
    if data is None:
        raise HTTPException(404, "该漫画已移出书架")
    if payload.model_fields_set & {"status", "rating"}:
        from app.startup.composition.manga_tracker import notify

        notify(user.id, series_id)
    return Envelope(success=True, data=data)


@router.get("/shelf", summary="个人书单、历史或推荐")
def shelf(view: Literal["all", "favorite", "recommend", "history", "want", "reading", "read", "paused", "dropped", "reread"] = "all",
          page: int = Query(1, ge=1, le=1000000), count: int = Query(24, ge=1, le=100), user: Any = _User) -> Envelope[dict]:
    """分页获取当前阅读记录或本地推荐结果。"""
    data = store.history(user.id, page, count) if view == "history" else store.shelf(user.id, view, page, count)
    data["opds_enabled"] = bool(_token())
    return Envelope(success=True, data=data)


@router.delete("/history/{item_id}", summary="清除指定卷的阅读进度")
def remove_history(item_id: int, created: float, user: Any = _User) -> Envelope[dict]:
    """仅移除与建档时间一致的进度。"""
    return Envelope(success=True, data={"count": store.clear_history(user.id, item_id, created)})


@router.delete("/history", summary="清空所有阅读进度")
def clear_history(confirm: bool, user: Any = _User) -> Envelope[dict]:
    """显式确认后清空历史，不移除书签和个人收藏。"""
    if not confirm:
        raise HTTPException(400, "需要确认清空历史")
    return Envelope(success=True, data={"count": store.clear_history(user.id)})


# 当前宿主管理员依赖为固定身份。OPDS 不沿用它，也不通过 Web 提供令牌读写接口。
def _token() -> str:
    """只接受部署方注入的独立可打印令牌。"""
    value = os.getenv("MANGAPILOT_OPDS_TOKEN", "")
    return value if re.fullmatch(r"[!-~]{32,256}", value) else ""


def _authenticate(request: Request) -> None:
    """同时保护目录、分页和下载；令牌从不进入 URL、XML 或日志。"""
    expected = _token()
    if not expected:
        raise HTTPException(404, "OPDS 未启用")
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    provided = b""
    if scheme.lower() == "basic":
        try:
            username, _, password = base64.b64decode(value, validate=True).partition(b":")
            if username == b"manga":
                provided = password
        except (binascii.Error, ValueError):
            pass
    elif scheme.lower() == "bearer":
        provided = value.encode()
    if not secrets.compare_digest(expected.encode(), provided):
        raise HTTPException(401, "请提供 OPDS 凭证", headers={"WWW-Authenticate": 'Basic realm="MangaPilot OPDS"',
                                                              "Cache-Control": "no-store"})


_MIME = {"cbz": "application/vnd.comicbook+zip", "zip": "application/zip", "cbr": "application/vnd.comicbook-rar",
         "rar": "application/vnd.rar", "pdf": "application/pdf", "7z": "application/x-7z-compressed",
         "cb7": "application/x-cb7", "epub": "application/epub+zip", "mobi": "application/x-mobipocket-ebook",
         "azw": "application/vnd.amazon.ebook", "azw3": "application/vnd.amazon.ebook"}
_FILES = (MangaItem.missing.is_(False), MangaItem.removed_at.is_(None), MangaItem.is_corrupt.is_(False),
          ~MangaItem.file_path.startswith(f"{DOUJIN_ROOT.as_posix()}/"),
          MangaItem.availability == "available",
          or_(MangaItem.file_format.in_(tuple(_MIME)),
              and_(MangaItem.file_format == "folder", MangaItem.page_count > 0)))
_FEED = "application/atom+xml;profile=opds-catalog;kind="
_PRIVATE = {"Cache-Control": "private, no-store", "Vary": "Authorization", "X-Content-Type-Options": "nosniff"}
_catalog = ResponseAPIRouter(prefix="/opds", dependencies=[Depends(_authenticate)])


def _text(parent: ET.Element, tag: str, value: str) -> None:
    """过滤 XML 1.0 禁用的字符，转义由 ElementTree 处理。"""
    ET.SubElement(parent, tag).text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", value)


def _date(stamp: float) -> str:
    """统一使用 UTC 的 RFC 3339 时间。"""
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


def _feed(request: Request, page: int, sid: int | None) -> Response:
    """根目录列系列，子目录列可下载卷册。仅生成同源链接。"""
    size = 40
    root = request.url.path if sid is None else request.url.path.rsplit("/", 1)[0]
    base = request.url.path
    kind = _FEED + ("navigation" if sid is None else "acquisition")
    title = "MangaPilot · 本地漫画"
    with SessionFactory() as db:
        exists = select(1).where(MangaItem.series_id == MangaSeries.id, *_FILES).exists()
        if sid is None:
            stmt = select(MangaSeries).where(exists).order_by(MangaSeries.title, MangaSeries.id)
        else:
            if not 0 < sid <= 2**63 - 1:
                raise HTTPException(404, "未找到系列")
            series = db.scalar(select(MangaSeries).where(MangaSeries.id == sid, exists))
            if not series:
                raise HTTPException(404, "未找到系列")
            title = series.title_zh or series.title
            stmt = select(MangaItem).where(MangaItem.series_id == sid, *_FILES).order_by(
                MangaItem.volume_no.asc().nullslast(), MangaItem.chapter_no.asc().nullslast(), MangaItem.id)
        rows = db.scalars(stmt.offset((page - 1) * size).limit(size + 1)).all()
        feed = ET.Element("feed", xmlns="http://www.w3.org/2005/Atom")
        if sid is not None:
            feed.set("xmlns:pse", manga_opds.PSE_NAMESPACE)
        _text(feed, "id", f"urn:mangapilot:catalog:{sid or 'library'}:{page}")
        _text(feed, "title", title)
        _text(feed, "updated", _date(max((r.updated_at for r in rows), default=0)))
        _text(ET.SubElement(feed, "author"), "name", "MangaPilot")
        ET.SubElement(feed, "link", rel="start", type=_FEED + "navigation", href=root)
        for rel, number in (("self", page), ("previous", page - 1), ("next", page + 1)):
            if number > 0 and (rel != "next" or len(rows) > size):
                ET.SubElement(feed, "link", rel=rel, type=kind, href=f"{base}?page={number}")
        for row in rows[:size]:
            entry = ET.SubElement(feed, "entry")
            _text(entry, "id", f"urn:mangapilot:{'series' if sid is None else 'item'}:{row.id}")
            _text(entry, "updated", _date(row.updated_at))
            if sid is None:
                _text(entry, "title", row.title_zh or row.title)
                _text(entry, "summary", row.summary or "进入卷册目录")
                ET.SubElement(entry, "link", rel="subsection", type=_FEED + "acquisition", href=f"{root}/{row.id}")
            else:
                _text(entry, "title", row.file_name)
                _text(entry, "summary", row.title or title)
                for author in series.authors or []:
                    _text(ET.SubElement(entry, "author"), "name", str(author))
                if row.file_format in _MIME:
                    ET.SubElement(entry, "link", rel="http://opds-spec.org/acquisition", type=_MIME[row.file_format],
                                  href=f"{root}/download/{row.id}", length=str(row.file_size))
                manga_opds.add_stream(entry, root, row.id, row.page_count)
    return Response(ET.tostring(feed, encoding="utf-8", xml_declaration=True), media_type=kind, headers=_PRIVATE)


@_catalog.get("", response_class=Response, response_model=None, summary="OPDS 系列目录")
def catalog(request: Request, page: int = Query(1, ge=1, le=1000000)) -> Response:
    """受令牌保护的导航目录。"""
    return _feed(request, page, None)


@_catalog.get("/{series_id}", response_class=Response, response_model=None, summary="OPDS 卷册目录")
def volumes(request: Request, series_id: int, page: int = Query(1, ge=1, le=1000000)) -> Response:
    """受令牌保护的卷册下载目录。"""
    return _feed(request, page, series_id)


def _source(item_id: int) -> tuple[Path, str | None, int]:
    """
    下载和逐页串流共用主库权限边界。释放会话后再检查磁盘。

    :param item_id: 主库卷册编号。
    :return: 经校验的路径、媒体类型及索引页数。
    :raises HTTPException: 卷册不在书库、不可用或位于同人志目录。
    """
    if not 0 < item_id <= 2**63 - 1:
        raise HTTPException(404, "未找到卷册")
    with SessionFactory() as db:
        row = db.execute(select(MangaItem.file_path, MangaItem.file_format, MangaItem.page_count).where(
            MangaItem.id == item_id, MangaItem.series_id.is_not(None), *_FILES)).first()
    if row:
        cfg = load_manga_settings()
        source = Path(row.file_path)
        try:
            path = source.resolve(strict=True)
            roots = [*cfg.library_dirs, cfg.ingest_library_dir]
            if (source == path and not path.is_relative_to(DOUJIN_ROOT.resolve())
                    and any(path.is_relative_to(Path(root).resolve()) for root in roots if root.strip())):
                if row.file_format == "folder" and path.is_dir():
                    return path, None, row.page_count
                if row.file_format in _MIME and path.is_file() and path.suffix.lower() == f".{row.file_format}":
                    return path, _MIME[row.file_format], row.page_count
        except (OSError, RuntimeError):
            pass
    raise HTTPException(404, "文件不可用或不在书库目录")


@_catalog.api_route("/download/{item_id}", methods=["GET", "HEAD"], response_class=FileResponse,
                    response_model=None, summary="OPDS 原始漫画下载")
def download(item_id: int) -> FileResponse:
    """
    返回书库中的原始漫画文件。

    :param item_id: 主库卷册编号。
    """
    path, mime, _ = _source(item_id)
    if mime is None:
        raise HTTPException(404, "图片目录仅支持逐页阅读")
    return FileResponse(path, filename=path.name, media_type=mime, headers=_PRIVATE)


@_catalog.get("/stream/{item_id}", response_class=Response, response_model=None, summary="OPDS-PSE 逐页阅读")
def stream(item_id: int, page: int = Query(..., ge=0, description="从 0 开始的页号")) -> Response:
    """
    仅按编号访问已发布的页面，不修改任何用户的进度。

    :param item_id: 主库卷册编号。
    :param page: 从零开始的页号。
    """
    path, _, pages = _source(item_id)
    if page >= pages:
        raise HTTPException(404, "该页不在目录范围内")
    return Response(manga_opds.render_page(path, page), media_type="image/jpeg", headers=_PRIVATE)


router.include_router(_catalog)
