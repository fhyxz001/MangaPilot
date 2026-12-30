"""质量报告与隔离清单独立持久化；文件操作仅接受已索引 ID。"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from app.application.manga.ingest import _get_qbittorrent_module, _remap_path
from app.application.manga.quality import CHECK, HIDDEN, destination, digest, identity
from app.application.manga.settings import MangaSettings, get_manga_config_dir, load_manga_settings
from app.db.models.manga import MangaIngestRecord, MangaItem, MangaTask
from app.db.session import SessionFactory


@contextmanager
def store():
    """报告按行落盘，单次请求仅读取一页；清单独立于主库系列生命周期。"""
    with closing(sqlite3.connect(get_manga_config_dir() / 'manga-quality.sqlite3', timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS report (id INTEGER PRIMARY KEY, data TEXT, issue INTEGER, dup INTEGER)')
        db.execute('CREATE TABLE IF NOT EXISTS vault (token TEXT PRIMARY KEY, data TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS scope (id INTEGER PRIMARY KEY, data TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS fingerprints (key TEXT PRIMARY KEY, data TEXT)')
        yield db


def save_report(row: dict) -> None:
    """保留检测详情及过滤索引，不修改扫描器已有哈希语义。"""
    issue = any(row.get(key) for key in ('error', 'low', 'bad', 'repeat'))
    with store() as db:
        db.execute('INSERT OR REPLACE INTO report VALUES (?, ?, ?, ?)',
                   (row['id'], json.dumps(row), issue, bool(row.get('keeper'))))


def lookup(key: int | str) -> dict:
    """按编目 ID 或隔离凭据取服务端记录。"""
    with store() as db:
        query = 'SELECT data FROM report WHERE id=?' if isinstance(key, int) else 'SELECT data FROM vault WHERE token=?'
        result = db.execute(query, (key,)).fetchone()
        if not result:
            raise ValueError('报告或隔离记录已变化，请刷新')
        return json.loads(result[0])


def roots(cfg: MangaSettings) -> list[Path]:
    """仅接受当前配置的可访问实际书库路径。"""
    return sorted({Path(p).resolve() for p in [*cfg.library_dirs, cfg.ingest_library_dir] if p.strip() and Path(p).is_dir()},
                  key=lambda p: len(p.parts), reverse=True)


def library_root(path: Path, libraries: list[Path]) -> Path:
    """拒绝通过父级链接、库外路径和隐藏目录引用文件。"""
    for root in libraries:
        if path != root and path.is_relative_to(root) and path.resolve() == path and HIDDEN not in path.parts:
            return root
    raise ValueError('文件不在可访问的书库根目录内')


def protection(cfg: MangaSettings, *, live: bool) -> set[Path]:
    """保护下载映射目录、入库来源、已入库凭证和在线下载器的内容路径。"""
    with SessionFactory() as db:
        records = db.execute(select(MangaIngestRecord.source_path, MangaIngestRecord.target_paths))
        paths = {Path(p).resolve() for source, targets in records for p in [source, *(targets or [])] if p}
    if cfg.local_path_prefix.strip():
        paths.add(Path(cfg.local_path_prefix).resolve())
    if live:
        qb = _get_qbittorrent_module()
        servers = qb.get_instances() if qb else {}
        if not servers and (cfg.ingest_downloader or cfg.auto_ingest_enabled):
            raise ValueError('下载器不可用，暂缓回收')
        for server in (servers or {}).values():
            torrents, error = server.get_torrents()
            if error or torrents is None:
                raise ValueError('下载状态查询失败，暂缓回收')
            for torrent in torrents:
                source = torrent.get('content_path') or torrent.get('save_path')
                if not source:
                    raise ValueError('存在路径未知的下载任务，暂缓回收')
                mapped = _remap_path(source, cfg)
                if not mapped.is_absolute():
                    raise ValueError('下载路径映射未确认，暂缓回收')
                paths.add(mapped.resolve())
    return paths


def reason(path: Path, stamp: list[int], cfg: MangaSettings, protected: set[Path]) -> str:
    """仅标准化模式的独立物理文件可回收，不动独立 XML。"""
    if cfg.storage_policy != 'standard':
        return '保种优先或原始收藏模式仅分析'
    if stamp[4] != 1 or not stamp[1]:
        return '硬链接或物理身份未知'
    if any(p in protected for p in (path, *path.parents)):
        return '下载源或已登记入库文件'
    if any(os.path.lexists(path.with_name(base + '.ComicInfo.xml')) for base in (path.name, path.stem)):
        return '含独立元数据，请人工处理'
    return ''


def _validate(db, row: dict, *, staged: bool):
    """在移动前后核验待操作与保留条目的数据库身份。"""
    current = db.get(MangaItem, row['id'])
    keeper = db.get(MangaItem, row['keeper']['id'])
    if (not keeper or keeper.removed_at or keeper.missing or keeper.is_corrupt or keeper.availability != 'available'
            or keeper.file_path != row['keeper']['path'] or keeper.created_at != row['keeper']['created']):
        raise ValueError('保留副本索引已变化，请重新检测')
    if (not current or current.file_path != row['path'] or current.created_at != row['created']
            or current.series_id != row['series_id'] or current.is_corrupt or current.missing != staged
            or bool(current.removed_at) != staged or current.availability != ('quarantined' if staged else 'available')):
        raise ValueError('待处理条目索引已变化，请刷新')
    return current


def _transfer(source: Path, target: Path, expected: list[int]) -> None:
    """排他发布，目标存在时不覆盖；先核实同一 inode 再解除源目录项。"""
    if target.parent.resolve(strict=True) != target.parent or identity(source) != expected:
        raise ValueError('路径或文件身份已改变')
    os.link(source, target)
    if not source.samefile(target) or identity(target) != [*expected[:4], 2]:
        raise ValueError('链接校验失败，保留双方文件等待人工处理')
    source.unlink()


def recover(action: str, row: dict, report: CHECK, gate) -> str:
    """单文件回收事务：先核对两端全字节，再短时间互斥修改文件和索引。"""
    cfg = load_manga_settings()
    libraries = roots(cfg)
    src = Path(row['path'])
    root = library_root(src, libraries)
    staged = action != 'isolate'
    token = row['token'] if staged else uuid4().hex
    slot = destination(root, 'quarantine') / f'{token}.hold'
    if staged and str(slot) != row['slot']:
        raise ValueError('隔离目录已变化，请恢复原书库挂载')
    source = slot if staged else src
    if not source.is_file() or identity(source) != row['stamp'] or row['stamp'][4] != 1:
        raise ValueError('文件已变化或存在硬链接')
    if staged and os.path.lexists(src):
        raise ValueError('原路径已有文件，不覆盖或清除')
    restoring = action == 'restore'
    if restoring:
        if digest(source, report) != row['sha']:
            raise ValueError('隔离文件校验失败')
    else:
        if row.get('kind') != 'exact' or row.get('blocked'):
            raise ValueError('只可操作未受保护的确切副本')
        keep = Path(row['keeper']['path'])
        library_root(keep, libraries)
        if identity(keep) != row['keeper']['stamp'] or keep.samefile(source):
            raise ValueError('保留文件已变化或指向同一文件')
        if digest(source, report, keep) != row['sha']:
            raise ValueError('指纹已变化')
        report('核验保种状态')
        blocked = reason(src, row['stamp'], cfg, protection(cfg, live=True))
        if blocked:
            raise ValueError(blocked)
    report('复核文件与索引')
    with gate, SessionFactory() as db:
        if db.scalar(select(MangaTask.id).where(MangaTask.status.in_(['running', 'pausing', 'cancelling'])).limit(1)):
            raise ValueError('书架任务运行中，请稍后重试')
        if not restoring:
            item = _validate(db, row, staged=staged)
            if identity(keep) != row['keeper']['stamp'] or identity(source) != row['stamp'] or keep.samefile(source):
                raise ValueError('复核时文件发生变动')
        if action == 'isolate':
            row.update(token=token, slot=str(slot), isolated_at=time.time())
            with store() as vault:
                vault.execute('INSERT INTO vault VALUES (?,?)', (token, json.dumps(row)))
            try:
                _transfer(src, slot, row['stamp'])
                item.missing, item.removed_at, item.availability = True, time.time(), 'quarantined'
                item.is_duplicate, item.duplicate_group = False, None
                db.commit()
            except Exception:
                if not os.path.lexists(slot):
                    with store() as vault:
                        vault.execute('DELETE FROM vault WHERE token=?', (token,))
                raise
            return '已隔离，可随时恢复；尚未释放空间'
        if restoring:
            if src.parent.resolve() != src.parent:
                raise ValueError('原目录已变化')
            src.parent.mkdir(parents=True, exist_ok=True)
            item = db.get(MangaItem, row['id'])
            _transfer(slot, src, row['stamp'])
            if item and item.file_path == str(src) and item.created_at == row['created']:
                item.removed_at, item.missing, item.missing_scans, item.availability = None, False, 0, 'available'
                try:
                    db.commit()
                except Exception:
                    _transfer(src, slot, row['stamp'])
                    raise
            message = '已还原至原路径，建议增量扫描同步索引'
        elif action == 'purge':
            if os.path.lexists(src) or not slot.is_relative_to(root / HIDDEN / 'quarantine'):
                raise ValueError('原路径或隔离位置已变化')
            slot.unlink()
            item.availability = 'missing'
            db.commit()
            message = '已永久删除经复核的确切副本'
        else:
            raise ValueError('未知操作')
        with store() as vault:
            vault.execute('DELETE FROM vault WHERE token=?', (token,))
        return message
