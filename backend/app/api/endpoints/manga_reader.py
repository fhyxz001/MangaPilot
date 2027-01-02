"""挂载于漫画路由下的按页阅读、书签和跨端进度接口。"""

from collections import Counter
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.parser import natural_sort_key
from app.application.manga.reader import ReaderError, read_book
from app.db.adapters import manga_reader as store
from app.db.models.manga import MangaItem, MangaSeries
from app.db.oper.manga import readable_items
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
def recent(
    limit: Annotated[int, Query(ge=1, le=50, description="最多返回的继续阅读条目数，默认 12 条")] = 12,
    include_next: bool = False,
    online: Annotated[bool, Query(description="是否合并 Suwayomi 在线漫画")] = False,
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[list[dict[str, Any]]]:
    """
    返回当前用户最近阅读的系列列表，基于全量阅读进度按系列去重。

    默认仅返回最新一卷尚未完读的系列，保持与原有数据结构兼容；
    当 ``include_next=True`` 时，若最新阅读卷已完读但后续仍存在可读未完读卷，
    也会在未完读系列之后返回，并附带 ``series_id``、完成统计、进度比例及下一卷指引。

    :param limit: 返回条数上限，默认 12，范围 1 至 50
    :param include_next: 是否包含已完读但有下一可读卷的系列及扩展进度字段
    :param online: 是否合并在线章节，合并后统一按最近阅读时间排序
    :param user: 当前管理员用户
    :return: 继续阅读记录列表
    """
    if online:
        from app.api.endpoints.manga_online import owner_id
        from app.db.adapters import manga_online

        local = recent(limit=limit, include_next=include_next, online=False, user=user).data or []
        merged = [*local, *manga_online.recent(owner_id(user), limit)]
        merged.sort(key=lambda row: float(row["updated"]), reverse=True)
        return Envelope(success=True, data=merged[:limit])
    rows = store.all_progress(user.id)
    if not rows:
        return Envelope(success=True, data=[])

    with SessionFactory() as db:
        unique_item_ids = list({int(row["item"]) for row in rows})
        items: dict[int, tuple[MangaItem, str | None, str | None]] = {}
        for idx in range(0, len(unique_item_ids), 500):
            batch = unique_item_ids[idx : idx + 500]
            stmt = (
                select(MangaItem, MangaSeries.title, MangaSeries.cover_path)
                .outerjoin(MangaSeries, MangaItem.series_id == MangaSeries.id)
                .where(*_available, MangaItem.id.in_(batch))
            )
            for item, title, cover in db.execute(stmt):
                items[int(item.id)] = (item, title, cover)

        if not include_next:
            result: list[dict[str, Any]] = []
            seen: set[int] = set()
            for row in rows:
                item_id = int(row["item"])
                if item_id not in items:
                    continue
                item, title, cover = items[item_id]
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
                if len(result) >= limit:
                    break
            return Envelope(success=True, data=result)

        matched_series_ids: set[int] = set()
        for row in rows:
            entry = items.get(int(row["item"]))
            if entry and entry[0].created_at == row["created"] and entry[0].series_id is not None:
                matched_series_ids.add(int(entry[0].series_id))

        readable_by_series: dict[int, list[MangaItem]] = {}
        ordered_ids = list(matched_series_ids)
        for idx in range(0, len(ordered_ids), 500):
            batch = ordered_ids[idx : idx + 500]
            stmt = select(MangaItem).where(
                *_available,
                MangaItem.is_corrupt.is_(False),
                MangaItem.availability == "available",
                MangaItem.series_id.in_(batch),
            )
            for readable_item in db.scalars(stmt):
                if readable_item.series_id is not None:
                    readable_by_series.setdefault(int(readable_item.series_id), []).append(readable_item)
        for sid, group in readable_by_series.items():
            readable_by_series[sid] = sorted(group, key=_order)

    finished_by_key: dict[int, set[int]] = {}
    latest_by_key: dict[int, tuple[MangaItem, str | None, str | None, Any]] = {}
    for row in rows:
        item_id = int(row["item"])
        entry = items.get(item_id)
        if not entry:
            continue
        item, title, cover = entry
        if item.created_at != row["created"]:
            continue
        key = item.series_id or -item.id
        if row["finished"]:
            # 仅统计仍满足可读条件的卷册，避免损坏或归档条目拉高完成数
            if item.series_id is None or (not item.is_corrupt and item.availability == "available"):
                finished_by_key.setdefault(key, set()).add(item.id)
        if key not in latest_by_key:
            latest_by_key[key] = (item, title, cover, row)

    unfinished: list[dict[str, Any]] = []
    finished_with_next: list[dict[str, Any]] = []
    for key, (item, title, cover, row) in latest_by_key.items():
        readable_list = readable_by_series.get(item.series_id, []) if item.series_id is not None else (
            [item] if not item.is_corrupt and item.availability == "available" else []
        )
        finished_ids = finished_by_key.get(key, set())
        next_item: MangaItem | None = None
        if readable_list:
            current_idx = next((idx for idx, cand in enumerate(readable_list) if cand.id == item.id), -1)
            if current_idx >= 0:
                for cand in readable_list[current_idx + 1 :]:
                    if cand.id not in finished_ids:
                        next_item = cand
                        break
        page = int(row["page"])
        total = int(row["total"])
        finished = bool(row["finished"])
        ratio = 1.0 if finished else (round(min(1.0, max(0.0, page / total)), 4) if total > 0 else 0.0)
        cover_path = item.cover_path or cover
        record = {
            "id": item.id,
            "series_id": item.series_id,
            "series": title,
            "title": item.title,
            "page": page,
            "total": total,
            "updated": row["updated"],
            "cover": f"/api/v1/manga/covers/{cover_path}" if cover_path else None,
            "finished": finished,
            "finished_count": len(finished_ids),
            "readable_count": len(readable_list),
            "progress": ratio,
            "next_item_id": next_item.id if next_item is not None else None,
            "next_title": next_item.title if next_item is not None else None,
        }
        if not finished:
            unfinished.append(record)
        elif next_item is not None:
            finished_with_next.append(record)

    unfinished.sort(key=lambda r: (-float(r["updated"]), -int(r["id"])))
    finished_with_next.sort(key=lambda r: (-float(r["updated"]), -int(r["id"])))
    return Envelope(success=True, data=[*unfinished, *finished_with_next][:limit])


class VolumeProgress(BaseModel):
    """
    当前用户在一个可读卷上的最近阅读位置。
    """

    id: int = Field(description="漫画条目编号")
    page: int = Field(description="保存时的页码，从 1 开始")
    total: int = Field(description="保存时的卷内总页数")
    finished: bool = Field(description="是否已读完本卷")
    updated: float = Field(description="最近保存时间，Unix 秒")


class SeriesProgress(BaseModel):
    """
    系列的阅读位置和完成情况，未开始的卷只计入可读卷数。
    """

    latest: VolumeProgress = Field(description="最近阅读的一卷，含已读完的卷")
    volumes: list[VolumeProgress] = Field(description="有进度的可读卷，按最近保存时间倒序")
    finished_count: int = Field(description="已读完的可读卷数")
    readable_count: int = Field(description="本系列全部可读卷数")


@router.get("/progress", summary="批量获取本地系列阅读进度")
def series_progress(
    ids: Annotated[str, Query(min_length=1, max_length=3999, description="逗号分隔的正整数系列编号，最多 200 个")],
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[dict[str, SeriesProgress]]:
    """
    仅返回当前用户有有效阅读记录的系列，不受首页最近阅读的数量上限影响。

    :param ids: 逗号分隔的系列编号。
    :param user: 当前登录用户。
    :return: 以系列编号字符串为键的阅读进度。
    :raises HTTPException: 编号格式、范围或数量无效。
    """
    parts = ids.split(",")
    if len(parts) > 200 or any(not (p.isascii() and p.isdecimal() and len(p) <= 19) for p in parts):
        raise HTTPException(422, "请传入最多 200 个以逗号分隔的正整数系列编号")
    series_ids = {int(part) for part in parts}
    if min(series_ids) < 1 or max(series_ids) > 2**63 - 1:
        raise HTTPException(422, "系列编号超出有效范围")
    with SessionFactory() as db:
        items = readable_items(db, series_ids)
    counts = Counter(series for series, _ in items.values())
    groups: dict[int, list[VolumeProgress]] = {}
    for row in store.progress_for_items(user.id, list(items)):
        series, created = items[row["item"]]
        if created != row["created"]:
            continue
        groups.setdefault(series, []).append(VolumeProgress(
            id=row["item"], page=row["page"], total=row["total"], finished=bool(row["finished"]), updated=row["updated"],
        ))
    return Envelope(success=True, data={
        str(series): SeriesProgress(
            latest=volumes[0], volumes=volumes, finished_count=sum(v.finished for v in volumes),
            readable_count=counts[series],
        )
        for series, volumes in groups.items()
    })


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
    if saved and payload.finished and item.series_id:
        from app.startup.composition.manga_tracker import notify

        notify(user.id, item.series_id)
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
