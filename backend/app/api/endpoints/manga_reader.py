"""挂载于漫画路由下的按页阅读、书签和跨端进度接口。"""

from typing import Any

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.parser import natural_sort_key
from app.application.manga.reader import ReaderError, read_book
from app.db.adapters import manga_reader as store
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.schemas.response import Response as Envelope

router = ResponseAPIRouter(prefix="/reader", dependencies=[Depends(get_current_active_superuser)])
_available = (MangaItem.removed_at.is_(None), MangaItem.missing.is_(False))


class Position(BaseModel):
    """以版本号防止多个设备互相覆盖位置。"""

    page: int = Field(ge=1, description="当前页，从 1 开始")
    revision: int = Field(ge=0, description="最近一次读取或写入的版本号")
    finished: bool = Field(default=False, description="用户确认已读完本卷")


class Mark(BaseModel):
    """显式设置书签，重试请求不会反转状态。"""

    page: int = Field(ge=1, description="书签页码")
    enabled: bool = Field(description="是否添加书签")


def _item(item_id: int) -> MangaItem:
    """只可读取库内现存条目，磁盘操作前释放主库连接。"""
    with SessionFactory() as db:
        item = db.scalar(select(MangaItem).where(*_available, MangaItem.id == item_id))
        if not item:
            raise HTTPException(404, "漫画条目不存在或已移出书库")
        db.expunge(item)
        return item


def _read(item: MangaItem, page: int | None = None) -> tuple[int, bytes, str, str]:
    """统一转换可恢复的文件读取异常。"""
    try:
        return read_book(item.file_path, page)
    except ReaderError as exc:
        raise HTTPException(422, str(exc)) from exc


def _order(item: MangaItem) -> tuple:
    """按卷、话与自然文件名排序。"""
    return (
        item.volume_no if item.volume_no is not None else float("inf"),
        item.chapter_no if item.chapter_no is not None else float("inf"),
        natural_sort_key(item.file_name),
        item.id,
    )


@router.get("/recent", summary="继续阅读")
def recent(user: Any = Depends(get_current_active_superuser)) -> Envelope[list[dict[str, Any]]]:
    """每系列展示最近阅读的一卷，已完成的系列不再回退展示旧卷。"""
    rows = store.recent(user.id)
    result = []
    seen = set()
    if rows:
        with SessionFactory() as db:
            stmt = (
                select(MangaItem, MangaSeries.title, MangaSeries.cover_path)
                .outerjoin(MangaSeries, MangaItem.series_id == MangaSeries.id)
                .where(*_available, MangaItem.id.in_([row["item"] for row in rows]))
            )
            items = {item.id: (item, title, cover) for item, title, cover in db.execute(stmt)}
            for row in rows:
                if row["item"] not in items:
                    continue
                item, title, cover = items[row["item"]]
                key = item.series_id or -item.id
                if item.created_at != row["created"] or key in seen:
                    continue
                seen.add(key)
                if row["finished"]:
                    continue
                cover = item.cover_path or cover
                result.append(
                    {
                        "id": item.id,
                        "series": title,
                        "title": item.title,
                        "page": row["page"],
                        "total": row["total"],
                        "updated": row["updated"],
                        "cover": f"/api/v1/manga/covers/{cover}" if cover else None,
                    }
                )
                if len(result) >= 12:
                    break
    return Envelope(success=True, data=result)


@router.get("/{item_id}", summary="阅读器目录与进度")
def book(
    item: MangaItem = Depends(_item), user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, Any]]:
    """返回本卷真实页数和同系列可读卷目录。"""
    total, _, _, version = _read(item)
    parts = [item]
    title = None
    if item.series_id:
        with SessionFactory() as db:
            title = db.scalar(select(MangaSeries.title).where(MangaSeries.id == item.series_id))
            parts = sorted(
                db.scalars(select(MangaItem).where(*_available, MangaItem.series_id == item.series_id)), key=_order
            )
    progress = store.state((user.id, item.id, item.created_at))
    progress["page"] = min(progress["page"], total)
    progress["bookmarks"] = [p for p in progress["bookmarks"] if p <= total]
    return Envelope(
        success=True,
        data={
            **progress,
            "id": item.id,
            "title": item.title,
            "series_id": item.series_id,
            "series": title,
            "total": total,
            "version": version,
            "parts": [{"id": p.id, "title": p.title} for p in parts],
        },
    )


@router.get("/{item_id}/pages/{page}", response_class=Response, response_model=None, summary="读取单页")
def image(page: int, item: MangaItem = Depends(_item)) -> Response:
    """页面允许短期私有缓存，禁止浏览器将图片解释为脚本。"""
    _, data, mime, _ = _read(item, page)
    return Response(
        data, media_type=mime, headers={"Cache-Control": "private, max-age=600", "X-Content-Type-Options": "nosniff"}
    )


@router.post("/{item_id}/progress", summary="保存跨端进度")
def progress(
    payload: Position, item: MangaItem = Depends(_item), user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, Any]]:
    """版本冲突返回最新进度供阅读端选择，不静默覆盖。"""
    total = _read(item)[0]
    if payload.page > total:
        raise HTTPException(422, "页码已超出文件范围，请刷新目录")
    key = (user.id, item.id, item.created_at)
    saved = store.save(key, payload.page, total, payload.finished, payload.revision)
    data = {"saved": True, "revision": payload.revision + 1} if saved else {"saved": False, **store.state(key)}
    return Envelope(success=True, data=data)


@router.post("/{item_id}/bookmark", summary="设置跨端书签")
def mark(
    payload: Mark, item: MangaItem = Depends(_item), user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, Any]]:
    """单独同步指定页，返回最新书签列表。"""
    if payload.page > _read(item)[0]:
        raise HTTPException(422, "书签超出页码范围")
    key = (user.id, item.id, item.created_at)
    store.bookmark(key, payload.page, payload.enabled)
    return Envelope(success=True, data={"bookmarks": store.state(key)["bookmarks"]})
