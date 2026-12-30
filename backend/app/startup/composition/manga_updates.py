"""追更变动日志：每个系列、卷话和事件类型只提醒一次，无需修改书库主表。"""

import sqlite3
import time
from contextlib import closing, contextmanager
from collections.abc import Iterator

from app.application.manga.settings import get_manga_config_dir
from app.runtime.log import logger


@contextmanager
def store() -> Iterator[sqlite3.Connection]:
    """打开独立的站内通知库，所有时间为 Unix 秒。"""
    with closing(sqlite3.connect(get_manga_config_dir() / 'manga-updates.sqlite3', timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript('''
        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY, sid INTEGER NOT NULL, created REAL NOT NULL, title TEXT NOT NULL,
            kind TEXT NOT NULL, body TEXT NOT NULL, at REAL NOT NULL, seen INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS by_time ON notices(at);
        CREATE TABLE IF NOT EXISTS delivered (event TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS options (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
        ''')
        yield db


def channels_enabled(db: sqlite3.Connection) -> bool:
    """仅在用户主动开启后投递既有通知渠道。"""
    return bool(db.execute("SELECT 1 FROM options WHERE key='channels' AND value=1").fetchone())


def record(sid: int, series: dict, row: dict, result: dict, numbers: list[int], owned: set[int]) -> None:
    """将实际发现的资源、出版数增长和补全结果分开记录；首次出版数仅作为基线。"""
    try:
        mode = row['rule']['kind']
        unit = '卷' if mode == 'volume' else '话'
        old = int(row.get('published') or 0)
        new = int(result.get('published') or 0)
        categories = {
            'update': ('发现可用资源', numbers),
            'published': ('出版总数增至', [new] if new > old > 0 else []),
            'filled': ('已补入书库', sorted(int(n) for n in row.get('pending', {}) if int(n) in owned)),
        }
        alerts = []
        with store() as db:
            for kind, (label, values) in categories.items():
                fresh = []
                for n in values:
                    identity = f"{sid}:{series['created']}:{mode}:{kind}:{n}"
                    if db.execute('INSERT OR IGNORE INTO delivered VALUES (?)', (identity,)).rowcount:
                        fresh.append(n)
                if not fresh:
                    continue
                detail = '、'.join(map(str, fresh[:24])) + unit
                if len(fresh) > 24:
                    detail += f' 等 {len(fresh)} 项'
                body = f'{label}：{detail}'
                db.execute('INSERT INTO notices(sid,created,title,kind,body,at) VALUES (?,?,?,?,?,?)',
                           (sid, series['created'], series['title'], kind, body, time.time()))
                alerts.append(body)
            forward = channels_enabled(db)
        if alerts and forward:
            from app.chain.system import SystemChain
            from app.schemas.message import Message
            from app.schemas.types import MessageType

            SystemChain().post_message(Message(mtype=MessageType.Other, title=f"漫画追更 · {series['title']}",
                                               text='\n'.join(alerts), save_history=False))
    except Exception as exc:
        logger.warning(f'漫画追更通知记录或投递异常：{type(exc).__name__}')
        result['warning'] = '追更通知记录或投递异常，请检查配置目录和消息渠道'
