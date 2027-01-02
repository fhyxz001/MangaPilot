"""
轻小说书架、阅读与书签接口（挂载于 `/api/v1/novel`）。
"""

import io
import sqlite3
import threading
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, field_validator

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.doujin_scan import ScanReport
from app.application.manga.reader import ReaderError, _image
from app.application.novel.library import (
    load_image,
    novel_root,
    open_novel,
    render_chapter,
    safe_path,
    scan_books,
    search_text,
)
from app.application.novel.model import Novel, NovelError
from app.db.adapters import novel as store
from app.schemas.response import Response as Envelope

router = ResponseAPIRouter(dependencies=[Depends(get_current_active_superuser)])
_lock = threading.Lock()
_status: dict[str, Any] = {"running": False, "error": "", "scanned": 0, "broken": 0, "skipped_count": 0, "skipped": []}
_MIME = {".epub": "application/epub+zip", ".txt": "text/plain"}


class ReadingPosition(BaseModel):
    """
    阅读位置，以版本号防止多个设备互相覆盖。

    :ivar chapter: 从一开始的章节序号
    :ivar block: 章节内的段落序号，字号和窗口变化后仍能定位
    :ivar percent: 全书百分比
    :ivar finished: 是否已读完
    :ivar revision: 最近一次读取或写入的版本号
    """

    chapter: int = Field(ge=1, description="从一开始的章节序号")
    block: int = Field(0, ge=0, description="章节内的段落序号")
    percent: float = Field(ge=0, le=100, description="全书百分比")
    finished: bool = Field(False, description="是否已读完")
    revision: int = Field(ge=0, description="最近一次读取或写入的版本号")


class BookmarkRequest(BaseModel):
    """
    新书签的位置和摘录。

    :ivar chapter: 章节序号
    :ivar block: 段落序号
    :ivar excerpt: 供列表辨认的原文
    """

    chapter: int = Field(ge=1, description="章节序号")
    block: int = Field(ge=0, description="段落序号")
    excerpt: str = Field("", max_length=200, description="供列表辨认的原文")


class BookEdit(BaseModel):
    """
    手动修改的书名与归类。

    :ivar title: 书名
    :ivar author: 作者
    :ivar series: 系列名
    :ivar volume: 卷号，留空表示没有卷号
    """

    title: str = Field(min_length=1, max_length=300, description="书名")
    author: str = Field("", max_length=200, description="作者")
    series: str = Field(min_length=1, max_length=300, description="系列名")
    volume: float | None = Field(None, ge=0, lt=10000, description="卷号，留空表示没有卷号")

    @field_validator("title", "author", "series")
    @classmethod
    def strip_text(cls, value: str) -> str:
        """
        去除首尾空白，避免产生看似相同的两个系列。
        """
        return value.strip()


class SeriesRename(BaseModel):
    """
    系列改名参数。

    :ivar name: 当前名称
    :ivar target: 新名称，与已有系列相同时合并
    """

    name: str = Field(min_length=1, max_length=300, description="当前名称")
    target: str = Field(min_length=1, max_length=300, description="新名称")


class FavoriteRequest(BaseModel):
    """
    系列收藏参数。

    :ivar name: 系列名
    :ivar enabled: 是否收藏
    """

    name: str = Field(min_length=1, max_length=300, description="系列名")
    enabled: bool = Field(description="是否收藏")


class FinishedRequest(BaseModel):
    """
    已读标记参数。

    :ivar finished: 是否已读完
    """

    finished: bool = Field(description="是否已读完")


def _scan() -> None:
    """
    在后台扫描，未完成的扫描不覆盖已发布的索引。
    """
    error, books = "", []
    root = novel_root()
    report = ScanReport(root or Path("/novel"))
    try:
        if root is None:
            raise OSError("轻小说目录未配置")
        books = list(scan_books(report, store.known()))
        store.publish(books)
    except OSError:
        error = f"无法读取 {report.root.as_posix()}，请检查目录挂载、读取权限和「设置 → 书库」中的轻小说目录。"
    except sqlite3.Error:
        error = "无法更新轻小说索引，请检查配置目录的空间和写入权限。"
    except Exception:
        error = "扫描中断，已保留上次的索引，请检查文件后重试。"
        raise
    finally:
        with _lock:
            _status.update(running=False, error=error, scanned=len(books), broken=sum(bool(b.error) for b in books),
                           skipped_count=report.skipped_count, skipped=report.skipped)


@router.post("/scan", summary="扫描轻小说目录")
def scan(tasks: BackgroundTasks) -> Envelope[dict[str, Any]]:
    """
    重复点击时复用正在运行的扫描。

    :param tasks: 响应后执行的后台任务
    :return: 扫描状态
    """
    with _lock:
        if not _status["running"]:
            _status.update(running=True, error="", scanned=0, broken=0, skipped_count=0, skipped=[])
            tasks.add_task(_scan)
        return Envelope(success=True, data=dict(_status))


@router.get("/scan/status", summary="读取轻小说扫描状态")
def scan_status() -> Envelope[dict[str, Any]]:
    """
    返回当前扫描的状态快照。

    :return: 扫描状态
    """
    with _lock:
        return Envelope(success=True, data=dict(_status))


@router.get("/series", summary="按页浏览轻小说系列")
def list_series(
    page: Annotated[int, Query(ge=1, le=1_000_000, description="从一开始的页码")] = 1,
    count: Annotated[int, Query(ge=1, le=100, description="每页条数")] = 24,
    q: Annotated[str, Query(max_length=200, description="匹配书名、系列、作者和标签的关键词")] = "",
    state: Annotated[Literal["", "unread", "reading", "finished"], Query(description="阅读状态")] = "",
    favorite: Annotated[bool, Query(description="是否只看收藏")] = False,
    sort: Annotated[Literal["created", "title", "recent"], Query(description="排序字段")] = "created",
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[dict[str, Any]]:
    """
    只查询轻小说索引，不访问漫画书库。

    :param page: 页码
    :param count: 每页条数
    :param q: 关键词
    :param state: 阅读状态
    :param favorite: 是否只看收藏
    :param sort: 排序字段
    :param user: 当前读者
    :return: 系列总数与当前页
    """
    total, items = store.listing(user.id, page, count, q=q, state=state, favorite=favorite, sort=sort)
    return Envelope(success=True, data={"total": total, "items": items})


@router.get("/series/detail", summary="读取轻小说系列")
def series_detail(
    name: Annotated[str, Query(min_length=1, max_length=300, description="系列名")],
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[dict[str, Any]]:
    """
    返回系列信息和全部书籍。

    :param name: 系列名
    :param user: 当前读者
    :return: 系列详情
    """
    data = store.series_detail(user.id, name)
    if data is None:
        raise HTTPException(404, "没有找到这个系列，可能已改名或移出书库")
    return Envelope(success=True, data=data)


@router.post("/series/rename", summary="重命名轻小说系列")
def rename_series(payload: SeriesRename) -> Envelope[dict[str, str]]:
    """
    与已有系列同名时合并，只改变书架归类，不移动文件。

    :param payload: 当前名称和新名称
    :return: 生效后的名称
    """
    target = payload.target.strip()
    if not target:
        raise HTTPException(422, "系列名不能为空")
    if target != payload.name and not store.rename_series(payload.name, target):
        raise HTTPException(404, "没有找到这个系列，可能已改名或移出书库")
    return Envelope(success=True, data={"name": target})


@router.post("/series/favorite", summary="收藏轻小说系列")
def favorite_series(
    payload: FavoriteRequest, user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, bool]]:
    """
    设置收藏状态，重试不会反转结果。

    :param payload: 系列名和收藏状态
    :param user: 当前读者
    :return: 生效后的状态
    """
    store.set_favorite(user.id, payload.name, payload.enabled)
    return Envelope(success=True, data={"favorite": payload.enabled})


@router.get("/recent", summary="查询最近在读的轻小说")
def recent(
    limit: Annotated[int, Query(ge=1, le=50, description="返回条数上限")] = 12,
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[list[dict[str, Any]]]:
    """
    每个系列只返回最近打开且未读完的一本。

    :param limit: 返回条数上限
    :param user: 当前读者
    :return: 按最近阅读时间倒序的书籍
    """
    return Envelope(success=True, data=store.recent(user.id, limit))


class _Located:
    """
    已核对索引归属和文件指纹的书。

    :ivar row: 索引记录
    :ivar path: 文件路径
    """

    def __init__(self, book_id: int):
        """
        按编号定位文件，禁止沿链接跳出轻小说目录。

        :param book_id: 书籍编号
        :raises HTTPException: 书籍不存在、文件已移除或发生变化
        """
        row, root = store.find(book_id), novel_root()
        path = safe_path(root, row["name"]) if row and root else None
        if row is None or path is None:
            raise HTTPException(404, "书籍不存在或文件已移动，请重新扫描")
        stat = path.stat()
        if (stat.st_mtime_ns, stat.st_size) != (row["stamp"], row["size"]):
            raise HTTPException(409, "文件已变化，请重新扫描轻小说")
        self.row, self.path = row, path

    @property
    def version(self) -> str:
        """
        文件指纹，用于区分浏览器缓存。

        :return: 修改时间与大小
        """
        return f"{self.row['stamp']}-{self.row['size']}"

    def key(self, user: Any) -> tuple[int, int, float]:
        """
        当前读者在本书上的隔离键。

        :param user: 当前读者
        :return: 读者、书籍与建档时间
        """
        return user.id, self.row["id"], self.row["created"]

    def novel(self) -> Novel:
        """
        读取书籍结构。

        :return: 书目、章节与目录
        :raises HTTPException: 文件不可读
        """
        try:
            return open_novel(self.path)
        except NovelError as exc:
            raise HTTPException(422, str(exc)) from exc


@router.get("/covers/{book_id}.jpg", response_class=Response, response_model=None, summary="获取轻小说封面")
def cover(book: _Located = Depends(_Located)) -> Response:
    """
    按需缩放书内封面，不向书库写入文件。

    :param book: 已核对的书
    :return: JPEG 缩略图
    """
    if book.row["cover"] is None:
        raise HTTPException(404, "本书没有封面")
    try:
        data, _ = _image(load_image(book.path, book.row["cover"]))
        output = io.BytesIO()
        with Image.open(io.BytesIO(data)) as image:
            image.thumbnail((480, 680))
            ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=85)
    except (NovelError, ReaderError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "封面无法读取") from exc
    return Response(output.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/books/{book_id}", summary="打开轻小说")
def open_book(
    book: _Located = Depends(_Located), user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, Any]]:
    """
    返回阅读器所需的章节、目录、进度、书签和同系列书籍，不含正文。

    :param book: 已核对的书
    :param user: 当前读者
    :return: 书籍结构与阅读状态
    """
    novel, row = book.novel(), book.row
    state = store.state(book.key(user))
    # 文件更新后章节可能减少，旧位置回退到最后一章。
    if state["chapter"] > len(novel.chapters):
        state.update(chapter=len(novel.chapters), block=0)
    series = store.series_detail(user.id, row["series"]) or {"books": []}
    return Envelope(success=True, data={
        "id": row["id"], "title": row["title"], "author": row["author"], "series": row["series"],
        "language": row["language"], "version": book.version, "position": state,
        "bookmarks": store.bookmarks(book.key(user)),
        "chapters": [{"title": chapter.title, "size": chapter.size} for chapter in novel.chapters],
        "toc": [{"title": entry.title, "chapter": entry.chapter, "anchor": entry.anchor, "level": entry.level}
                for entry in novel.toc],
        "volumes": [{"id": item["id"], "title": item["title"]} for item in series["books"] if not item["error"]],
    })


@router.get("/books/{book_id}/chapters/{number}", summary="读取轻小说章节")
def chapter(number: int, book: _Located = Depends(_Located)) -> Envelope[dict[str, Any]]:
    """
    返回按白名单重建的正文，不包含书内脚本和样式。

    :param number: 从一开始的章节序号
    :param book: 已核对的书
    :return: 章节 HTML
    """
    image_url = f"/api/v1/novel/books/{book.row['id']}/images/{{index}}?v={book.version}"
    try:
        return Envelope(success=True, data={"html": render_chapter(book.path, number, image_url)})
    except NovelError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/books/{book_id}/images/{index}", response_class=Response, response_model=None, summary="读取轻小说插图")
def image(index: int, book: _Located = Depends(_Located)) -> Response:
    """
    返回已核验格式的书内图片。

    :param index: 归档序号
    :param book: 已核对的书
    :return: 图片
    """
    try:
        data, mime = _image(load_image(book.path, index))
    except NovelError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ReaderError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "图片无法读取") from exc
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=86400",
                                                    "X-Content-Type-Options": "nosniff"})


@router.get("/books/{book_id}/search", summary="在轻小说正文中搜索")
def search(
    q: Annotated[str, Query(min_length=1, max_length=60, description="要查找的文字")],
    book: _Located = Depends(_Located),
) -> Envelope[dict[str, Any]]:
    """
    最多返回一百处命中。

    :param q: 要查找的文字
    :param book: 已核对的书
    :return: 命中列表和是否截断
    """
    if not q.strip():
        raise HTTPException(422, "请输入要查找的文字")
    try:
        return Envelope(success=True, data=search_text(book.path, q))
    except NovelError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/books/{book_id}/file", response_class=FileResponse, response_model=None, summary="下载轻小说原文件")
def download(book: _Located = Depends(_Located)) -> FileResponse:
    """
    下载原始文件，供其他阅读设备使用。

    :param book: 已核对的书
    :return: 原始 EPUB 或 TXT
    """
    return FileResponse(book.path, media_type=_MIME[book.path.suffix.lower()], filename=book.path.name,
                        headers={"X-Content-Type-Options": "nosniff"})


@router.post("/books/{book_id}/progress", summary="保存轻小说进度")
def progress(
    payload: ReadingPosition, book: _Located = Depends(_Located), user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, Any]]:
    """
    保存阅读位置，版本冲突时返回当前值。

    :param payload: 阅读位置
    :param book: 已核对的书
    :param user: 当前读者
    :return: 保存结果；冲突时附最新位置
    """
    if payload.chapter > max(1, book.row["chapters"]):
        raise HTTPException(422, "章节超出范围，请重新打开本书")
    saved = store.save(book.key(user), **payload.model_dump())
    data = {"saved": True, "revision": payload.revision + 1} if saved else {
        "saved": False, **store.state(book.key(user))}
    return Envelope(success=True, data=data)


@router.post("/books/{book_id}/finished", summary="标记轻小说已读或未读")
def finished(
    payload: FinishedRequest, book: _Located = Depends(_Located), user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, bool]]:
    """
    从详情页直接修改阅读状态。

    :param payload: 是否已读完
    :param book: 已核对的书
    :param user: 当前读者
    :return: 生效后的状态
    """
    store.mark_finished(book.key(user), book.row["chapters"], payload.finished)
    return Envelope(success=True, data={"finished": payload.finished})


@router.post("/books/{book_id}/bookmarks", summary="添加轻小说书签")
def add_bookmark(
    payload: BookmarkRequest, book: _Located = Depends(_Located), user: Any = Depends(get_current_active_superuser)
) -> Envelope[list[dict[str, Any]]]:
    """
    同一位置只保留一条书签。

    :param payload: 书签位置和摘录
    :param book: 已核对的书
    :param user: 当前读者
    :return: 更新后的书签列表
    """
    store.add_bookmark(book.key(user), payload.chapter, payload.block, payload.excerpt.strip())
    return Envelope(success=True, data=store.bookmarks(book.key(user)))


@router.delete("/books/{book_id}/bookmarks/{bookmark_id}", summary="删除轻小说书签")
def remove_bookmark(
    bookmark_id: int, book: _Located = Depends(_Located), user: Any = Depends(get_current_active_superuser)
) -> Envelope[list[dict[str, Any]]]:
    """
    只能删除当前读者在本书上的书签。

    :param bookmark_id: 书签编号
    :param book: 已核对的书
    :param user: 当前读者
    :return: 更新后的书签列表
    """
    store.remove_bookmark(book.key(user), bookmark_id)
    return Envelope(success=True, data=store.bookmarks(book.key(user)))


@router.put("/books/{book_id}", summary="修改轻小说信息")
def edit_book(book_id: int, payload: BookEdit) -> Envelope[dict[str, str]]:
    """
    只修改书架信息，不改动原文件；修改后重新扫描不再覆盖。

    :param book_id: 书籍编号
    :param payload: 书名、作者、系列和卷号
    :return: 修改后的系列名
    """
    if not payload.title or not payload.series:
        raise HTTPException(422, "书名和系列名不能为空")
    if not store.edit(book_id, **payload.model_dump()):
        raise HTTPException(404, "书籍不存在，请重新扫描")
    return Envelope(success=True, data={"series": payload.series})
