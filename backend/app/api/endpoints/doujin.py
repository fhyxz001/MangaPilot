"""单容器同人志模块：只扫描固定挂载下的作者目录，复用漫画按页阅读能力。"""

import io
import sqlite3
import threading
from pathlib import Path
from typing import Annotated, Any

from fastapi import BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import Response
from PIL import Image, ImageOps

from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints.manga_reader import Mark, Position
from app.api.response import ResponseAPIRouter
from app.application.manga.doujin_scan import ScanReport, is_work_path, scan_works
from app.application.manga.reader import ReaderError, read_book
from app.application.manga.settings import DOUJIN_ROOT
from app.application.manga.shelf_matching import parse_id_list
from app.db.adapters import doujin as index
from app.db.adapters import manga_reader as store
from app.schemas.response import Response as Envelope

router = ResponseAPIRouter(dependencies=[Depends(get_current_active_superuser)])
_lock = threading.Lock()
_status: dict[str, Any] = {'running': False, 'error': '', 'scanned': 0, 'corrupt': 0, 'skipped_count': 0, 'skipped': []}


def _scan() -> None:
    """
    在后台扫描作者目录，未完成的扫描不覆盖已发布索引。坏包单独标识。
    """
    error = ''
    rows = []
    report = ScanReport(DOUJIN_ROOT)
    try:
        rows = list(scan_works(report, index.known()))
        index.publish(rows)
    except OSError:
        error = '无法读取 /doujin，请检查同人志目录挂载和读取权限。'
    except sqlite3.Error:
        error = '无法更新同人志索引，请检查 /config 的空间和写入权限。'
    except Exception:
        error = '扫描中断，已保留上次的索引，请检查文件后重试。'
        raise
    finally:
        with _lock:
            _status.update(running=False, error=error, scanned=len(rows), corrupt=sum(not row[3] for row in rows),
                           skipped_count=report.skipped_count, skipped=report.skipped)


@router.post('/scan', summary='扫描同人志作者目录')
def scan(tasks: BackgroundTasks) -> Envelope[dict]:
    """
    重复点击时复用在运行的任务，不接受客户端指定磁盘路径。

    :param tasks: 请求结束后执行的后台任务。
    """
    with _lock:
        if not _status['running']:
            _status.update(running=True, error='', scanned=0, corrupt=0, skipped_count=0, skipped=[])
            tasks.add_task(_scan)
        return Envelope(success=True, data=dict(_status))


@router.get('/scan/status', summary='读取同人志扫描状态')
def status() -> Envelope[dict]:
    """
    返回当前同人志扫描的状态快照。
    """
    with _lock:
        return Envelope(success=True, data=dict(_status))


@router.get('/items', summary='按页浏览同人志')
def items(
    page: int = Query(1, ge=1, le=100_000_000),
    count: int = Query(200, ge=1, le=200),
    q: str = Query('', max_length=500),
    sort: str = Query('id', pattern='^(id|created|title|pages|rating|recent)$'),
    user: Any = Depends(get_current_active_superuser),
    ids: Annotated[str | None, Query(max_length=4000, description='逗号分隔的正整数作品编号，最多 200 个')] = None,
) -> Envelope[dict]:
    """
    仅查询同人志索引，不访问普通漫画系列。

    :param page: 从一开始的页码
    :param count: 每页条数
    :param q: 可组合的标签、页数及阅读条件，支持 ``is:reading`` 与 ``is:started``
    :param sort: 排序字段
    :param user: 当前读者，决定进度与收藏范围
    :param ids: 可选的逗号分隔正整数作品编号列表
    :return: 匹配总数与当前页作品列表
    :raises HTTPException: 编号列表或搜索语法无效
    """
    parsed_ids: list[int] | None = None
    if ids is not None:
        try:
            parsed_ids = parse_id_list(ids, max_count=200)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    try:
        total, rows = index.listing(page, count, q, sort, owner=user.id, ids=parsed_ids)
    except ValueError as exc:
        raise HTTPException(422, '请检查搜索条件和引号') from exc
    return Envelope(success=True, data={'total': total, 'items': [public_item(row) for row in rows]})


@router.get('/recent', summary='查询最近阅读的同人志')
def recent(
    limit: Annotated[int, Query(ge=1, le=50, description='最多返回的记录数，默认 24 条')] = 24,
    user: Any = Depends(get_current_active_superuser),
) -> Envelope[dict]:
    """
    仅返回存在阅读进度记录的作品，未读完的作品优先并按最近阅读时间倒序。

    :param limit: 返回上限，默认 24，范围 1 至 50
    :param user: 当前读者，决定进度与收藏范围
    :return: 最近阅读作品列表，条目结构与 ``public_item`` 一致
    """
    rows = index.recent(user.id, limit=limit)
    return Envelope(success=True, data={'items': [public_item(row) for row in rows]})


def public_item(row: dict) -> dict:
    """
    列表、详情和修改结果共用书架字段，不将数据库内部字段直接暴露给客户端。

    :param row: 含当前读者进度和标签的索引记录
    :return: 对外公开的作品字典，包含可选 ``last_read_at`` 时间戳
    """
    fields = ('id', 'created', 'title', 'title_locked', 'title_source', 'author', 'tags', 'rating',
              'scrape_status', 'source_url', 'page_count_hint', 'favorite', 'finished', 'page')
    return {
        **{key: row[key] for key in fields},
        'last_read_at': row.get('last_read_at'),
        'file_path': f"/doujin/{row['name']}", 'file_size': row['size'],
        'page_count': row['pages'], 'is_corrupt': not row['pages'],
        'availability': 'available' if row['pages'] else 'corrupt',
        'cover_url': f"/api/v1/doujin/covers/{row['id']}.jpg?v={row['stamp']}" if row['pages'] else None,
    }


def _item(item_id: int) -> sqlite3.Row:
    """
    校验索引归属、路径和文件状态，禁止沿符号链接跳出挂载。

    :param item_id: 同人志条目编号。
    """
    row = index.find(item_id)
    if not row:
        raise HTTPException(404, '同人志不存在，请重新扫描')
    if not is_work_path(DOUJIN_ROOT, row['name']):
        raise HTTPException(404, '同人志文件不可用')
    if not row['pages']:
        raise HTTPException(422, '此文件没有可读取的页面')
    path = DOUJIN_ROOT / row['name']
    stat = path.stat()
    # 图片目录的索引大小是全部页面字节数，不能用目录项本身的大小进行比较。
    if stat.st_mtime_ns != row['stamp'] or (path.is_file() and stat.st_size != row['size']):
        raise HTTPException(409, '文件已变化，请重新扫描同人志')
    return row


def _page(item: sqlite3.Row, number: int) -> tuple[bytes, str]:
    """
    通过共享阅读引擎读取单页。

    :param item: 已核对的索引记录。
    :param number: 页码。
    """
    try:
        _, data, mime, _ = read_book(str(DOUJIN_ROOT / item['name']), number)
        return data, mime
    except ReaderError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get('/covers/{item_id}.jpg', response_class=Response, response_model=None, summary='获取同人志封面')
def cover(item: sqlite3.Row = Depends(_item)) -> Response:
    """
    按需缩放首页，使用浏览器私有缓存，不向原始目录写入图片。

    :param item: 同人志索引记录。
    """
    data, _ = _page(item, 1)
    output = io.BytesIO()
    with Image.open(io.BytesIO(data)) as image:
        image.thumbnail((480, 680))
        ImageOps.exif_transpose(image).convert('RGB').save(output, 'JPEG', quality=85)
    return Response(output.getvalue(), media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})


@router.get('/reader/{item_id}', summary='获取同人志阅读信息')
def book(item: sqlite3.Row = Depends(_item), user: Any = Depends(get_current_active_superuser)) -> Envelope[dict]:
    """
    返回单本目录、页码与书签，不将同作者作品拼成连续卷。

    :param item: 同人志索引记录。
    :param user: 当前读者。
    """
    state = store.state((user.id, item['id'], item['created']), doujin=True)
    state['page'] = min(state['page'], item['pages'])
    state['bookmarks'] = [p for p in state['bookmarks'] if p <= item['pages']]
    part = {'id': item['id'], 'title': item['title'] or Path(item['name']).stem}
    return Envelope(success=True, data={**state, **part, 'series': None, 'series_id': None, 'parts': [part],
                                        'total': item['pages'], 'version': f"{item['stamp']}-{item['size']}"})


@router.get('/reader/{item_id}/pages/{page}', response_class=Response, response_model=None, summary='阅读同人志单页')
def image(page: int, item: sqlite3.Row = Depends(_item)) -> Response:
    """
    返回已验证的页面图片。

    :param page: 从一开始的页码。
    :param item: 同人志索引记录。
    """
    data, mime = _page(item, page)
    return Response(data, media_type=mime, headers={'Cache-Control': 'private, max-age=600',
                                                    'X-Content-Type-Options': 'nosniff'})


@router.post('/reader/{item_id}/progress', summary='保存同人志进度')
def progress(payload: Position, item: sqlite3.Row = Depends(_item),
             user: Any = Depends(get_current_active_superuser)) -> Envelope[dict]:
    """
    保存进度，版本冲突时返回当前值。

    :param payload: 阅读位置。
    :param item: 同人志索引记录。
    :param user: 当前读者。
    """
    if payload.page > item['pages']:
        raise HTTPException(422, '页码超出范围')
    key = (user.id, item['id'], item['created'])
    saved = store.save(key, payload.page, item['pages'], payload.finished, payload.revision, doujin=True)
    data = {'saved': True, 'revision': payload.revision + 1} if saved else {'saved': False, **store.state(key, doujin=True)}
    return Envelope(success=True, data=data)


@router.post('/reader/{item_id}/bookmark', summary='保存同人志书签')
def bookmark(payload: Mark, item: sqlite3.Row = Depends(_item),
             user: Any = Depends(get_current_active_superuser)) -> Envelope[dict]:
    """
    增删同人志书签。

    :param payload: 书签页码和状态。
    :param item: 同人志索引记录。
    :param user: 当前读者。
    """
    if payload.page > item['pages']:
        raise HTTPException(422, '书签超出范围')
    key = (user.id, item['id'], item['created'])
    store.bookmark(key, payload.page, payload.enabled, doujin=True)
    return Envelope(success=True, data={'bookmarks': store.state(key, doujin=True)['bookmarks']})
