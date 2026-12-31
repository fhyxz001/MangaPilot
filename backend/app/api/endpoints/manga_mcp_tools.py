"""供漫画 MCP 网关显式调用的有限工具集，不把任意 REST 操作映射成工具。"""

import re
from typing import Annotated, Literal

from fastapi import BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.endpoints import doujin, manga, manga_reader, manga_updates
from app.application.security.admin import DEFAULT_ADMIN
from app.db.adapters import doujin as index
from app.db.models.manga import MangaItem, MangaSeries, MangaTask
from app.db.session import SessionFactory
from app.startup.composition.manga import submit
from app.startup.composition.manga_follow import enqueue, overview

Identifier = Annotated[int, Field(gt=0, le=2**63 - 1)]


class Arguments(BaseModel, extra='forbid', strict=True):
    """
    默认不接受任何参数，避免工具定义之外的选项流入任务负载。
    """


class Search(Arguments):
    """
    书库搜索条件。
    """

    query: str = Field(min_length=1, max_length=200, description='标题、作者或标签关键词')
    library: Literal['manga', 'doujin', 'all'] = Field(default='all', description='书库范围')
    page: int = Field(default=1, ge=1, le=100000, description='页码')
    count: int = Field(default=10, ge=1, le=30, description='每库条数')


class Library(Arguments):
    """
    只能选择已配置的书库，不允许指定路径。
    """

    library: Literal['manga', 'doujin'] = Field(description='主库或同人志')


class Scrape(Library):
    """
    显式指定一至二十个同库编号。
    """

    ids: list[Identifier] = Field(min_length=1, max_length=20, description='系列或同人志 ID 列表')


class Series(Arguments):
    """
    单个已订阅系列。
    """

    series_id: Identifier = Field(description='追更系列 ID')


class Retry(Arguments):
    """
    重试失败队列任务，绝不接受业务参数覆盖。
    """

    task_id: Identifier = Field(description='失败的主库扫描、追更或刮削任务 ID')


class Follow(Arguments):
    """
    按系列过滤订阅状态。
    """

    series_id: Identifier | None = Field(default=None, description='可选系列 ID')
    page: int = Field(default=1, ge=1, le=100000, description='每页 20 条')


def _only(row: dict, *keys: str) -> dict:
    """
    只发布列入白名单的字段，不返回路径、凭据或原始任务配置。
    """
    return {key: row[key] for key in keys if key in row}


def _reason(error: str | None) -> str | None:
    """
    拒绝透传异常中的请求地址、鉴权信息和堆栈。
    """
    if not error:
        return None
    if re.search(r'://|cookie|token|bearer|secret|password|authorization|api.?key|mpm_|[\\/]|\n', error, re.I):
        return '请求或文件处理失败，详情请在本地任务中心查看'
    return error[:200]


def _search(params: Search, _tasks: BackgroundTasks) -> dict:
    """
    复用两库的后端搜索以及阅读器带建档时间的进度校验。
    """
    result = {}
    if params.library != 'doujin':
        page = manga.list_series(q=params.query, status='all', tag=None, author=None, only_issues=False,
                                 sort='updated_at', page=params.page, count=params.count, user=DEFAULT_ADMIN).data
        ids = ','.join(str(row['id']) for row in page['items'])
        progress = manga_reader.series_progress(ids, DEFAULT_ADMIN).data if ids else {}
        books = []
        for row in page['items']:
            book = _only(row, 'id', 'title', 'title_zh', 'authors', 'circles', 'tags', 'status', 'item_count')
            record = progress.get(str(row['id']))
            book['progress'] = record.model_dump(exclude={'volumes'}) if record else None
            books.append(book)
        result['manga'] = {'total': page['total'], 'items': books}
    if params.library != 'manga':
        total, rows = index.listing(params.page, params.count, q=params.query, owner=DEFAULT_ADMIN.id)
        result['doujin'] = {'total': total, 'items': [
            _only(row, 'id', 'title', 'pages', 'page', 'finished', 'tags', 'scrape_status') for row in rows
        ]}
    return result


def _follow(params: Follow, _tasks: BackgroundTasks) -> dict:
    """
    读取订阅、最近通知、下载提交状态及失败原因，不主动联网。
    """
    rows = overview(params.series_id)
    start = (params.page - 1) * 20
    subscriptions = []
    for row in rows[start:start + 20]:
        data = _only(row, 'id', 'title', 'owned', 'missing_count', 'last', 'next', 'task', 'removed', 'saved')
        data.update(enabled=row['rule']['enabled'], error=_reason(row.get('error')),
                    download_queue=dict(list(row['pending'].items())[:100]), pending_count=len(row['pending']))
        subscriptions.append(data)
    updates = manga_updates.inbox(page=params.page, unread=False).data['items']
    return {'total': len(rows), 'subscriptions': subscriptions, 'recent_updates': updates,
            'failed_tasks': _failed_tasks('follow', params.series_id)}


def _failed_tasks(kind: str | None = None, series_id: int | None = None) -> list[dict]:
    """
    只返回可以被本入口安全重试的最近失败任务。
    """
    stmt = select(MangaTask).where(MangaTask.status == 'failed', MangaTask.kind.in_(['scan', 'follow', 'scrape']))
    if kind:
        stmt = stmt.where(MangaTask.kind == kind)
    if series_id:
        stmt = stmt.where(MangaTask.payload['sid'].as_integer() == series_id)
    with SessionFactory() as db:
        return [{'task_id': row.id, 'kind': row.kind, 'reason': _reason(row.error), 'at': row.updated_at,
                 'series_id': row.payload.get('sid') or row.payload.get('series_id')}
                for row in db.scalars(stmt.order_by(MangaTask.id.desc()).limit(30))]


def _system(_params: Arguments, _tasks: BackgroundTasks) -> dict:
    """
    汇总书库、扫描和两库刮削异常，异常文本按对外规则脱敏。
    """
    from app.api.endpoints import doujin_eh

    with SessionFactory() as db:
        items, size = db.execute(select(func.count(MangaItem.id), func.sum(MangaItem.file_size))
                                 .where(MangaItem.missing.is_(False))).one()
        series = db.scalar(select(func.count(MangaSeries.id)))
        failures = [{'series_id': entry.id, 'title': entry.title, 'reason': _reason(entry.scrape_error)}
                    for entry in db.scalars(select(MangaSeries).where(MangaSeries.scrape_error != '')
                                            .order_by(MangaSeries.last_scrape_at.desc()).limit(50))]
        last = db.scalar(select(MangaTask).where(MangaTask.kind == 'scan').order_by(MangaTask.id.desc()).limit(1))
        scan = None
        if last:
            scan = _only(last.progress or {}, 'scanned', 'added', 'updated', 'skipped', 'missing', 'corrupt')
            scan.update(task_id=last.id, status=last.status, at=last.updated_at, error=_reason(last.error))
    queue = doujin_eh.queue_status()
    queue['failures'] = [{'id': row['id'], 'reason': _reason(row['reason'])} for row in queue['failures'][:50]]
    return {'series': series, 'items': items, 'bytes': size or 0, 'scan': scan, 'scrape_failures': failures,
            'failed_tasks': _failed_tasks(), 'doujin': {'works': index.listing(1, 1)[0],
            'scan': _only(doujin.status().data, 'running', 'scanned', 'error'),
            'scrape': _only(queue, 'counts', 'paused', 'failures')}}


def _scan(params: Library, tasks: BackgroundTasks) -> dict:
    """
    仅对已配置的书库执行增量扫描。
    """
    result = doujin.scan(tasks).data if params.library == 'doujin' else submit('scan', {'roots': None, 'force': False})
    return {'library': params.library, **_only(result, 'task_id', 'running')}


def _check(params: Series, _tasks: BackgroundTasks) -> dict:
    """
    请求检查单个既有订阅，沿用其下载开关及去重规则。
    """
    enqueue(params.series_id)
    return {'series_id': params.series_id, 'requested': True}


def _scrape(params: Scrape, tasks: BackgroundTasks) -> dict:
    """
    跳过不存在和已锁定的系列，不回写 ComicInfo；返回实际影响范围。
    """
    ids = list(dict.fromkeys(params.ids))
    if params.library == 'doujin':
        from app.api.endpoints import doujin_eh

        return doujin_eh.enqueue(ids, tasks)
    with SessionFactory() as db:
        available = set(db.scalars(select(MangaSeries.id).where(
            MangaSeries.id.in_(ids), MangaSeries.metadata_locked.is_(False))))
    submitted = {}
    for sid in ids:
        if sid in available:
            submitted[sid] = submit('scrape', {'series_id': sid, 'force': True, 'sync': False})['task_id']
    return {'ids': list(submitted), 'task_ids': list(submitted.values()), 'skipped': [i for i in ids if i not in available]}


def _retry(params: Retry, tasks: BackgroundTasks) -> dict:
    """
    仅以安全参数重建失败任务，不重放历史路径、强制转换、入库或回写选项。
    """
    with SessionFactory() as db:
        row = db.get(MangaTask, params.task_id)
        if not row or row.status != 'failed':
            raise ValueError
        kind, payload = row.kind, row.payload
    if kind == 'follow':
        return _check(Series(series_id=payload['sid']), tasks)
    if kind == 'scan' and not payload.get('roots'):
        return _scan(Library(library='manga'), tasks)
    if kind == 'scrape':
        if payload.get('series_id'):
            return _scrape(Scrape(library='manga', ids=[payload['series_id']]), tasks)
        limit = min(20, max(1, int(payload.get('limit', 20))))
        return {'limit': limit, **submit('scrape', {'sync': False, 'limit': limit, 'force': False})}
    raise ValueError


def _retry_doujin(_params: Arguments, tasks: BackgroundTasks) -> dict:
    """
    重试同人志刮削队列中的失败项，返回本次排队的编号。
    """
    from app.api.endpoints import doujin_eh

    return doujin_eh.retry(tasks)


# 工具声明、参数校验和权限分派共用一份显式白名单。
TOOLS = {
    'search_library': ('按标题、作者、标签搜索漫画和同人志，查看卷话数和进度', Search, _search, False),
    'follow_status': ('订阅、最近更新、下载提交队列和追更失败原因', Follow, _follow, False),
    'system_status': ('书库统计、最近扫描、失败任务和刮削异常', Arguments, _system, False),
    'scan_library': ('增量扫描指定书库', Library, _scan, True),
    'check_follow': ('检查一项追更，沿用该订阅的自动下载设置', Series, _check, True),
    'scrape': ('按编号刷新元数据，不回写原文件；也可重试指定失败项', Scrape, _scrape, True),
    'retry_task': ('安全重试失败的全库扫描、刮削或追更任务', Retry, _retry, True),
    'retry_doujin': ('重试同人志失败刮削队列，返回影响编号', Arguments, _retry_doujin, True),
}
