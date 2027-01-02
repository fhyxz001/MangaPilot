"""
Suwayomi 在线章节的阅读、续读、追更绑定与入库接口（挂载于 `/api/v1/manga/suwayomi`）。
"""

import threading
import time
from typing import Any, Literal

from fastapi import BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints.manga_reader import Mark, Position
from app.api.endpoints.manga_suwayomi import _raise_http
from app.api.response import ResponseAPIRouter
from app.application.manga.reader import ReaderError, _image
from app.application.manga.suwayomi import SuwayomiClient, SuwayomiError, load_suwayomi_settings
from app.application.manga.u115_index import cloud_id
from app.db.adapters import manga_online as online
from app.db.adapters import manga_reader as store
from app.runtime.log import logger
from app.schemas.response import Response as Envelope

router = ResponseAPIRouter(prefix="/suwayomi", dependencies=[Depends(get_current_active_superuser)])
_PAGE_TTL = 600
_PAGE_CACHE = 64
_page_lock = threading.Lock()
_page_cache: dict[tuple[str, int], tuple[float, list[str]]] = {}
_push_lock = threading.Lock()
_push_queue: dict[int, tuple[int, bool]] = {}


class FollowRequest(BaseModel):
    """
    将在线漫画登记为本地追更的参数。

    :ivar kind: 按单行本或连载话补缺
    :ivar download: 是否自动下载缺少的章节并入库
    """

    kind: Literal["volume", "chapter"] = Field("chapter", description="按单行本或连载话补缺")
    download: bool = Field(True, description="自动下载缺少的章节并入库")


class ImportRequest(BaseModel):
    """
    手动把在线章节加入本地书库的参数。

    :ivar chapter_ids: 选中的章节编号，单次最多 200 个
    """

    chapter_ids: list[int] = Field(min_length=1, max_length=200, description="选中的章节编号")


def owner_id(user: Any) -> int:
    """
    在线章节编号只在单个服务内唯一，进度按用户和服务地址隔离到负数用户空间。

    :param user: 当前读者
    :return: 阅读记录库中的隔离标识
    """
    return -cloud_id(f"suwayomi:{user.id}:{load_suwayomi_settings().base_url}")


def _page_paths(client: SuwayomiClient, chapter_id: int) -> list[str]:
    """
    短期缓存章节页目录，避免每翻一页都请求来源站。

    :param client: 已连接的 Suwayomi 客户端
    :param chapter_id: 章节编号
    :return: 按顺序排列的同源图片路径
    :raises HTTPException: 章节没有图片
    """
    key = (client.base_url, chapter_id)
    now = time.monotonic()
    with _page_lock:
        cached = _page_cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
    paths = [page["raw_path"] for page in client.fetch_chapter_pages(chapter_id)["pages"]]
    if not paths:
        raise HTTPException(422, "本章暂无可读图片")
    with _page_lock:
        while len(_page_cache) >= _PAGE_CACHE:
            _page_cache.pop(next(iter(_page_cache)))
        _page_cache[key] = (now + _PAGE_TTL, paths)
    return paths


def _chapter_total(chapter_id: int) -> int:
    """
    读取章节页数。

    :param chapter_id: 章节编号
    :return: 页数
    """
    try:
        with SuwayomiClient() as client:
            return len(_page_paths(client, chapter_id))
    except SuwayomiError as error:
        _raise_http(error)
        raise


@router.get("/recent", summary="查询最近阅读的在线漫画")
def recent_chapters(
    limit: int = Query(12, ge=1, le=50, description="返回条数上限"),
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[list[dict[str, Any]]]:
    """
    只读取本地记录，不连接 Suwayomi。

    :param limit: 返回条数上限
    :param user: 当前读者
    :return: 每部漫画最近未读完的章节
    """
    return Envelope(success=True, data=online.recent(owner_id(user), limit))


@router.get("/reader/{chapter_id}", summary="打开在线章节")
def book(
    chapter_id: int,
    cid: int = Query(gt=0, description="章节所属的 Suwayomi 漫画编号"),
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[dict[str, Any]]:
    """
    返回与本地阅读器一致的目录和进度；在其他 Suwayomi 客户端读得更远时采用较新的页码。

    :param chapter_id: 章节编号
    :param cid: 漫画编号
    :param user: 当前读者
    :return: 阅读器所需的目录、页数和进度
    """
    try:
        with SuwayomiClient() as client:
            detail = client.get_manga_detail(cid)
            total = len(_page_paths(client, chapter_id))
    except SuwayomiError as error:
        _raise_http(error)
        raise
    chapters = list(reversed(detail["chapters"]))
    current = next((row for row in chapters if row["id"] == chapter_id), None)
    if current is None:
        raise HTTPException(404, "章节不存在，请返回详情页刷新目录")
    owner, manga = owner_id(user), detail["manga"]
    state = store.state((owner, chapter_id, 0.0))
    remote = min(total, int(current["last_page_read"]) + 1)
    if not state["revision"]:
        state["finished"] = bool(current["is_read"])
        state["page"] = 1 if current["is_read"] else remote
    elif not state["finished"] and not current["is_read"]:
        state["page"] = max(state["page"], remote)
    state["page"] = min(state["page"], total)
    state["bookmarks"] = [page for page in state["bookmarks"] if page <= total]
    online.remember(owner, chapter_id, cid, manga["title"], current["name"], manga["thumbnail_url"])
    return Envelope(success=True, data={
        **state, "id": chapter_id, "title": current["name"], "series": manga["title"], "series_id": None,
        "total": total, "version": str(total), "parts": [{"id": row["id"], "title": row["name"]} for row in chapters],
    })


@router.get("/reader/{chapter_id}/pages/{page}", response_class=Response, response_model=None,
            summary="读取在线章节单页")
def image(chapter_id: int, page: int) -> Response:
    """
    按页码代理图片，浏览器不接触来源地址。

    :param chapter_id: 章节编号
    :param page: 从一开始的页码
    :return: 已核验格式的图片
    """
    try:
        with SuwayomiClient() as client:
            paths = _page_paths(client, chapter_id)
            if not 1 <= page <= len(paths):
                raise HTTPException(404, "页码超出章节范围")
            data, mime = _image(client.fetch_image(paths[page - 1])[0])
    except SuwayomiError as error:
        _raise_http(error)
        raise
    except (ReaderError, OSError) as error:
        raise HTTPException(422, "该页图片无法读取，请稍后重试") from error
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=600",
                                                    "X-Content-Type-Options": "nosniff"})


def _push_progress(chapter_id: int) -> None:
    """
    把最近一次进度写回 Suwayomi；连续翻页时只提交最新页码，失败不影响本地进度。

    :param chapter_id: 章节编号
    """
    with _push_lock:
        latest = _push_queue.pop(chapter_id, None)
        if latest is None:
            return
        page, finished = latest
        try:
            with SuwayomiClient() as client:
                client.update_chapter_progress(chapter_id, is_read=True if finished else None, last_page_read=page - 1)
        except Exception as exc:
            logger.warning(f"Suwayomi 章节进度回写失败：{type(exc).__name__}")


@router.post("/reader/{chapter_id}/progress", summary="保存在线章节进度")
def progress(
    chapter_id: int,
    payload: Position,
    tasks: BackgroundTasks,
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[dict[str, Any]]:
    """
    先保存到本地并返回，再在后台同步到 Suwayomi。

    :param chapter_id: 章节编号
    :param payload: 阅读位置
    :param tasks: 响应后执行的后台任务
    :param user: 当前读者
    :return: 保存结果；版本冲突时附最新进度
    """
    total = _chapter_total(chapter_id)
    if payload.page > total:
        raise HTTPException(422, "页码超出章节范围")
    key = (owner_id(user), chapter_id, 0.0)
    if not store.save(key, payload.page, total, payload.finished, payload.revision):
        return Envelope(success=True, data={"saved": False, **store.state(key)})
    _push_queue[chapter_id] = (payload.page, payload.finished)
    tasks.add_task(_push_progress, chapter_id)
    return Envelope(success=True, data={"saved": True, "revision": payload.revision + 1})


@router.post("/reader/{chapter_id}/bookmark", summary="设置在线章节书签")
def bookmark(
    chapter_id: int, payload: Mark, user: Any = Depends(get_current_active_superuser)
) -> Envelope[dict[str, Any]]:
    """
    书签只保存在本地，不改变 Suwayomi 的章节收藏标记。

    :param chapter_id: 章节编号
    :param payload: 书签页码和状态
    :param user: 当前读者
    :return: 最新书签列表
    """
    key = (owner_id(user), chapter_id, 0.0)
    store.bookmark(key, payload.page, payload.enabled)
    return Envelope(success=True, data={"bookmarks": store.state(key)["bookmarks"]})


def _local_series(client: SuwayomiClient, manga: dict[str, Any]) -> tuple[int, bool]:
    """
    为在线漫画找到或建立本地系列。

    :param client: 已连接的 Suwayomi 客户端，仅在新建系列时下载封面
    :param manga: 已归一化的在线漫画
    :return: 系列编号，以及是否为本次新建
    :raises HTTPException: 存在同名但作者不同的系列
    """
    from app.startup.composition.manga_catalog import ensure_series

    thumbnail = manga["raw_thumbnail_url"]
    try:
        return ensure_series(
            manga["title"], authors=[name for name in (manga["author"], manga["artist"]) if name],
            tags=manga["genre"], status=manga["status"], summary=manga["description"],
            cover_key=f"suwayomi:{client.base_url}:{manga['id']}" if thumbnail else "",
            fetch_cover=lambda: client.fetch_image(thumbnail)[0],
        )
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/manga/{manga_id}/follow", summary="将在线漫画加入本地追更")
def follow_manga(manga_id: int, payload: FollowRequest) -> Envelope[dict[str, Any]]:
    """
    绑定或建立本地系列并立即检查一次；已有的站点搜索等设置保持不变。

    :param manga_id: Suwayomi 漫画编号
    :param payload: 追更单位和自动下载开关
    :return: 本地系列编号
    """
    from app.startup.composition.manga_follow import FollowRule, configure, enqueue, overview

    try:
        with SuwayomiClient() as client:
            manga = client.get_manga_detail(manga_id)["manga"]
            sid, created = _local_series(client, manga)
    except SuwayomiError as error:
        _raise_http(error)
        raise
    label = " · ".join(text for text in (manga["title"], manga["source_name"]) if text)[:300]
    rule = FollowRule(**{**overview(sid)[0]["rule"], "enabled": True, "online": True, "kind": payload.kind,
                         "download": payload.download, "suwayomi_id": manga_id, "suwayomi_title": label})
    configure(sid, rule)
    enqueue(sid)
    return Envelope(success=True, message="已加入追更，正在检查缺少的章节", data={"series_id": sid, "created": created})


@router.post("/manga/{manga_id}/import", summary="将选中的在线章节加入本地书库")
def import_chapters(manga_id: int, payload: ImportRequest) -> Envelope[dict[str, Any]]:
    """
    每个章节单独排队，可在任务中心取消或重试。

    :param manga_id: Suwayomi 漫画编号
    :param payload: 选中的章节
    :return: 本地系列编号和排队数量
    """
    from app.startup.composition.manga_suwayomi import chapter_number, queue_import

    selected = set(payload.chapter_ids)
    try:
        with SuwayomiClient() as client:
            detail = client.get_manga_detail(manga_id)
            chapters = [row for row in reversed(detail["chapters"]) if row["id"] in selected]
            if not chapters:
                raise HTTPException(404, "选中的章节已不存在，请刷新目录")
            sid, _ = _local_series(client, detail["manga"])
    except SuwayomiError as error:
        _raise_http(error)
        raise
    for chapter in chapters:
        kind, number = "chapter", chapter_number(chapter, "chapter")
        if number is None and (volume := chapter_number(chapter, "volume")) is not None:
            kind, number = "volume", volume
        queue_import(sid, chapter, kind, number)
    return Envelope(success=True, message=f"已加入 {len(chapters)} 个章节的入库任务",
                    data={"series_id": sid, "queued": len(chapters)})
