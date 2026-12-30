"""漫画质量中心：有界后台处理、分页报告、候选复核与隔离操作。"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field, PositiveInt
from sqlalchemy import func, select

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.quality import digest, identity, inspect_book, optimize
from app.application.manga.settings import load_manga_settings
from app.db.adapters import manga_quality as repo
from app.db.models.manga import MangaItem
from app.db.session import SessionFactory
from app.schemas.response import Response
from app.startup.composition.manga import _gate

router = ResponseAPIRouter(prefix='/quality', dependencies=[Depends(get_current_active_superuser)])
_lock = threading.RLock()
_stop = threading.Event()
_state = {'running': False, 'done': 0, 'total': 0, 'message': '', 'job': '', 'action': '', 'changed': False}


class Job(BaseModel):
    """不接受客户端文件路径。永久清除仅限指定隔离编号并复述确认词。"""

    action: Literal['scan', 'optimize', 'isolate', 'restore', 'purge']
    series_ids: list[PositiveInt] = Field(default_factory=list, max_length=5000, description='空列表代表全库')
    short_edge: int = Field(900, ge=320, le=4096, description='低分辨率短边阈值')
    quality: int = Field(85, ge=30, le=100, description='WebP 图片质量参数')
    item_id: PositiveInt | None = Field(None, description='可限定单项优化，隔离时必填')
    token: str = Field('', max_length=64, description='预览凭据或隔离编号')
    confirmation: str = Field('', max_length=64, description='清除确认文本')


class Stopped(Exception):
    """用户停止当前任务。"""


def _report(message: str, **updates) -> None:
    """页与块之间响应取消，不中止文件操作临界区。"""
    if _stop.is_set():
        raise Stopped()
    with _lock:
        _state.update(message=message, **updates)


def _classify(row: dict, cfg, protected: set[Path]) -> None:
    """同物理文件、字节相同、仅页内容一致三种证据分别处理。"""
    stamp = row['stamp']
    if row['folder']:
        row['blocked'] = '图片文件夹仅供比较'
    else:
        row['blocked'] = repo.reason(Path(row['path']), stamp, cfg, protected)
    keys = []
    if row.get('sha'):
        keys.extend([('hardlink', f'inode:{stamp[0]}:{stamp[1]}'), ('exact', 'file:' + row['sha'])])
    keys.append(('content', 'book:' + row['content']))
    ref = {key: row[key] for key in ('id', 'created', 'stamp', 'path')}
    with repo.store() as db:
        for kind, key in keys:
            if kind == 'hardlink' and not stamp[1]:
                continue
            found = db.execute('SELECT data FROM fingerprints WHERE key=?', (key,)).fetchone()
            if not found:
                db.execute('INSERT INTO fingerprints VALUES (?,?)', (key, json.dumps(ref)))
            elif not row.get('keeper'):
                row.update(keeper=json.loads(found[0]), kind=kind)
                if kind == 'exact' and not row['blocked']:
                    row['token'] = uuid4().hex
                    row['estimate'] = min(row['size'], getattr(Path(row['path']).stat(), 'st_blocks', (row['size'] + 511) // 512) * 512)


def _run_books(req: Job) -> str:
    """按主键批量取索引快照，释放连接后逐卷处理，不驻留全库图片或报告。"""
    cfg = load_manga_settings()
    libraries = repo.roots(cfg)
    if not libraries:
        raise ValueError('请先配置可访问的漫画书库')
    protected = repo.protection(cfg, live=False)
    stmt = select(MangaItem.id, MangaItem.created_at, MangaItem.series_id, MangaItem.file_path,
                  MangaItem.file_size, MangaItem.mtime_ns, MangaItem.file_format, MangaItem.availability).where(
                      MangaItem.missing.is_(False), MangaItem.removed_at.is_(None))
    if req.series_ids:
        stmt = stmt.where(MangaItem.series_id.in_(req.series_ids))
    if req.item_id:
        stmt = stmt.where(MangaItem.id == req.item_id)
    with SessionFactory() as db:
        count, upper = db.execute(stmt.with_only_columns(func.count(MangaItem.id), func.max(MangaItem.id))).one()
    if not count:
        raise ValueError('所选范围暂无在库条目')
    with repo.store() as db:
        db.execute('DELETE FROM fingerprints')
        db.execute('DELETE FROM report')
        db.execute('INSERT OR REPLACE INTO scope VALUES (1,?)', (req.model_dump_json(),))
    done = cursor = errors = potential = before = after = 0
    _report('正在读取索引', total=count)
    while cursor < upper:
        with SessionFactory() as db:
            records = db.execute(stmt.where(MangaItem.id > cursor, MangaItem.id <= upper).order_by(MangaItem.id).limit(64)).all()
        if not records:
            break
        for entry in records:
            cursor = entry.id
            path = Path(entry.file_path)
            row = {'id': cursor, 'series_id': entry.series_id, 'path': str(path), 'size': entry.file_size,
                   'created': entry.created_at, 'folder': entry.file_format == 'folder'}
            _report('核验源文件', current=path.name)
            try:
                root = repo.library_root(path, libraries)
                stamp = row['stamp'] = identity(path)
                if not row['folder'] and stamp[2:4] != [entry.file_size, entry.mtime_ns]:
                    raise ValueError('文件已变化，请先增量扫描')
                if req.action == 'optimize':
                    row.update(optimize(path, root, cursor, req.quality, _report))
                    before += row['size']
                    after += row['after']
                else:
                    row.update(inspect_book(path, _report, req.short_edge))
                    if not row['bad'] and entry.availability == 'available':
                        if not row['folder']:
                            row['sha'] = digest(path, _report)
                        if identity(path) != stamp:
                            raise ValueError('检测时文件已变化')
                        _classify(row, cfg, protected)
                        potential += row.get('estimate', 0)
                    elif entry.availability != 'available':
                        row['error'] = '索引异常，请先复查'
            except Stopped:
                raise
            except Exception as exc:
                row['error'] = str(exc)[:320] or type(exc).__name__
            errors += int(bool(row.get('error') or row.get('bad')))
            repo.save_report(row)
            done += 1
            _report('已记录', done=done, errors=errors, potential=potential, before=before, after=after)
            time.sleep(0.035)
    return f'处理 {done} 项，失败或未读全 {errors} 项'


def _run(req: Job) -> None:
    """一个进程同一时间只运行一个质量任务，拒绝无限排队。"""
    changed = False
    try:
        if req.action in ('scan', 'optimize'):
            message = _run_books(req)
        else:
            row = repo.lookup(req.item_id if req.action == 'isolate' else req.token)
            if not req.token or req.token != row.get('token'):
                raise ValueError('预览凭据已过期，请刷新')
            message = repo.recover(req.action, row, _report, _gate)
            changed = True
            with repo.store() as db:
                db.execute('DELETE FROM report WHERE id=?', (row['id'],))
    except Stopped:
        message = '任务已停止，已完成的结果保留'
    except Exception as exc:
        message = f'操作未完成：{str(exc)[:400] or type(exc).__name__}'
    finally:
        with _lock:
            _state.update(running=False, current='', message=message, changed=changed)


@router.post('/start', summary='执行漫画质量检查、优化或单个副本操作')
def start(req: Job) -> Response[dict]:
    """只接受预览过的隔离操作，删除要求绑定具体隔离编号的确认词。"""
    if req.action == 'purge' and req.confirmation != f'永久删除 {req.token}':
        raise HTTPException(400, '请明确确认永久删除指定隔离副本')
    if req.action in ('restore', 'purge', 'isolate') and (len(req.token) != 32 or (req.action == 'isolate' and not req.item_id)):
        raise HTTPException(400, '缺少有效预览或隔离凭据')
    with _lock:
        if _state['running']:
            raise HTTPException(409, '已有质量任务运行中')
        _stop.clear()
        _state.update(job=uuid4().hex, action=req.action, running=True, total=0, done=0, current='', message='准备中',
                      changed=False, errors=0, potential=0, before=0, after=0)
        threading.Thread(target=_run, args=(req,), name='manga-quality', daemon=True).start()
        return Response(success=True, data=dict(_state))


@router.post('/stop/{job}', summary='在安全检查点取消当前任务')
def stop(job: str) -> Response[dict]:
    """请求 ID 防止旧页面误停后来启动的任务。"""
    with _lock:
        if _state['job'] == job and _state['running']:
            _stop.set()
        return Response(success=True, data=dict(_state))


@router.get('/report', summary='最近一次任务进度、检测报告和隔离清单')
def report(view: Literal['all', 'issues', 'duplicates', 'vault'] = 'all', page: int = Query(1, ge=1)) -> Response[dict]:
    """仅提供固定视图，查询条件和表名不使用客户端原始输入。"""
    clause = {'all': 'report', 'issues': 'report WHERE issue=1', 'duplicates': 'report WHERE dup=1', 'vault': 'vault'}[view]
    # 先取进度再读结果，避免读到末次写入前的报告却因任务已结束而停止轮询。
    with _lock:
        task = dict(_state)
    with repo.store() as db:
        db.execute('BEGIN')
        total = db.execute('SELECT count(*) FROM ' + clause).fetchone()[0]
        rows = db.execute('SELECT data FROM ' + clause + ' ORDER BY rowid DESC LIMIT 25 OFFSET ?', ((page - 1) * 25,))
        items = [json.loads(row[0]) for row in rows]
        scope = db.execute('SELECT data FROM scope WHERE id=1').fetchone()
        vault = db.execute('SELECT count(*) FROM vault').fetchone()[0]
    return Response(success=True, data={'scope': json.loads(scope[0]) if scope else None, 'task': task,
                                        'items': items, 'total': total, 'vault': vault})
