"""漫画更新日历、站内通知与下载查重，挂载在 /manga/updates 下。"""

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.schemas.response import Response
from app.startup.composition import manga_follow as follow
from app.startup.composition import manga_preflight as preflight
from app.startup.composition.manga_updates import channels_enabled, store

router = ResponseAPIRouter(prefix='/updates', dependencies=[Depends(get_current_active_superuser)])
_ZONE = timezone(timedelta(hours=8))


class Resource(BaseModel):
    """列表查重仅需资源标题及可选磁力标识。"""

    title: str = Field(min_length=1, max_length=2048, description='站点资源完整标题')
    magnet: str = Field(default='', max_length=8192, description='可选磁力 URI')


class CheckRequest(BaseModel):
    """批量请求中结果与资源按位置一一对应。"""

    resources: list[Resource] = Field(min_length=1, max_length=500, description='资源列表')


class DownloadRequest(BaseModel):
    """下载目标仅用于与服务端重新搜索结果比对。"""

    resource: Resource
    keyword: str = Field(min_length=1, max_length=512, description='原始检索关键词')
    site: str = Field(max_length=256, description='站点名')
    size: int = Field(ge=0, description='资源字节数')
    enclosure: str = Field(min_length=1, max_length=16384, description='结果识别值，不作为请求地址')
    confirmed: str = Field(min_length=1, max_length=512, description='已确认的查重提示')


@router.post('/check', summary='按资源标题、卷话、磁力和追更状态查重')
def check(payload: CheckRequest) -> Response[list[dict]]:
    """下载器不可用时仍返回本地库结果。"""
    try:
        _, torrents = preflight.downloader()
    except Exception:
        torrents = None
    return Response(success=True, data=preflight.inspect_resources(payload.resources, torrents))


@router.post('/download', summary='核对站点结果后添加下载')
def download(payload: DownloadRequest) -> Response[dict]:
    """不信任前端的地址和重复状态，按最新任务复核。"""
    try:
        message = preflight.submit(payload)
    except follow.FollowError as error:
        raise HTTPException(409, str(error)) from error
    except Exception as error:
        raise HTTPException(502, '检索或下载器响应异常，请核对任务后再试') from error
    return Response(success=True, message=message, data={})


@router.get('/inbox', summary='读取站内漫画更新提醒')
def inbox(page: int = Query(1, ge=1), unread: bool = False) -> Response[dict]:
    """已读状态在服务端持久化。"""
    with store() as db:
        where = 'WHERE seen=0' if unread else ''
        rows = db.execute(f'SELECT * FROM notices {where} ORDER BY id DESC LIMIT 20 OFFSET ?', ((page-1)*20,))
        total, pending = db.execute('SELECT count(*), count(*) FILTER (WHERE seen=0) FROM notices').fetchone()
        return Response(success=True, data={'items': [dict(r) for r in rows], 'unread': pending,
                                            'total': pending if unread else total, 'channels': channels_enabled(db)})


@router.post('/read', summary='标记指定通知或全部已读')
def read(notice_id: int | None = Query(None, gt=0), through: int | None = Query(None, gt=0)) -> Response[dict]:
    """全读仅更新通过指定 ID 可见的通知，避免误标新消息。"""
    with store() as db:
        if notice_id:
            db.execute('UPDATE notices SET seen=1 WHERE id=?', (notice_id,))
        elif through:
            db.execute('UPDATE notices SET seen=1 WHERE id<=?', (through,))
        else:
            raise HTTPException(422, '请指定通知或已读上限')
    return Response(success=True, data={})


@router.put('/channels', summary='是否同步转发到系统已配置消息渠道')
def channels(enabled: bool) -> Response[dict]:
    """站内提醒始终保留，不回放旧事件。"""
    with store() as db:
        db.execute("INSERT OR REPLACE INTO options VALUES ('channels',?)", (int(enabled),))
    return Response(success=True, data={})


@router.get('/calendar', summary='漫画更新日历（北京时间）')
def calendar(month: str = Query(..., pattern=r'^\d{4}-(0[1-9]|1[0-2])$')) -> Response[list[dict[str, Any]]]:
    """按日聚合在库入库记录；计划只使用下一次真实排期，不推测发售日。"""
    year, number = map(int, month.split('-'))
    if not 1970 <= year <= 9998:
        raise HTTPException(422, '年份超出范围')
    start = datetime(year, number, 1, tzinfo=_ZONE)
    lower = start.timestamp()
    upper = (start + timedelta(days=32)).replace(day=1).timestamp()
    events = []
    with SessionFactory() as db:
        stmt = (select(MangaItem.created_at, MangaSeries.id, MangaSeries.title)
                .outerjoin(MangaSeries, MangaItem.series_id == MangaSeries.id)
                .where(MangaItem.created_at >= lower, MangaItem.created_at < upper,
                       MangaItem.removed_at.is_(None), MangaItem.missing.is_(False)))
        counts = Counter((int((stamp-lower)//86400)+1, sid, title) for stamp, sid, title in db.execute(stmt))
        for (day, sid, title), count in counts.items():
            events.append({'day': day, 'kind': 'ingest', 'sid': sid, 'title': title or '未归属',
                           'body': f'入库 {count} 项', 'at': lower + (day-1)*86400})
        with follow._lock:
            plans = follow._read()
        plans = {int(k): v for k, v in plans.items() if v.get('next') and lower <= v['next'] < upper and v['rule']['enabled']}
        if plans:
            for sid, title, created in db.execute(select(MangaSeries.id, MangaSeries.title, MangaSeries.created_at).where(MangaSeries.id.in_(plans))):
                row = plans[sid]
                if created == row['created']:
                    events.append({'at': row['next'], 'kind': 'plan', 'sid': sid, 'title': title, 'body': '计划追更检查'})
    with store() as db:
        events.extend(dict(r) for r in db.execute('SELECT * FROM notices WHERE at>=? AND at<?', (lower, upper)))
    for event in events:
        event['day'] = datetime.fromtimestamp(event['at'], _ZONE).day
    return Response(success=True, data=sorted(events, key=lambda event: event['at']))
