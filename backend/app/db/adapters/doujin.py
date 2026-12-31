"""内置同人志书架的本地索引，不写普通漫画系列表。"""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager

from app.application.manga.settings import get_manga_config_dir


@contextmanager
def _index() -> Iterator[sqlite3.Connection]:
    """
    每次操作使用短连接；索引只保存作者目录和相对文件名。
    """
    path = get_manga_config_dir() / 'doujin-index.sqlite3'
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('''CREATE TABLE IF NOT EXISTS works (
            id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, size INTEGER, stamp INTEGER,
            pages INTEGER, created REAL, present INTEGER NOT NULL DEFAULT 1)''')
        yield db


def known() -> dict[str, sqlite3.Row]:
    """
    读取文件指纹，未变化的作品无需再次打开压缩包。
    """
    with _index() as db:
        return {row['name']: row for row in db.execute('SELECT * FROM works')}


def publish(rows: list[tuple[str, int, int, int]]) -> None:
    """
    完整扫描后在同一事务发布快照，保留移出条目的编号和阅读关联。

    :param rows: 相对路径、字节数、纳秒时间戳与可读页数。
    """
    with _index() as db:
        db.execute('UPDATE works SET present=0 WHERE present=1')
        db.executemany('''INSERT INTO works(name,size,stamp,pages,created) VALUES(?,?,?,?,?)
            ON CONFLICT(name) DO UPDATE SET size=excluded.size, stamp=excluded.stamp,
            pages=excluded.pages, present=1''', ((*row, time.time()) for row in rows))


def listing(page: int, count: int) -> tuple[int, list[sqlite3.Row]]:
    """
    查询当前同人志快照的总数与分页结果。

    :param page: 页码，从一开始。
    :param count: 每页条数。
    """
    with _index() as db:
        total = db.execute('SELECT COUNT(*) FROM works WHERE present=1').fetchone()[0]
        rows = db.execute('SELECT * FROM works WHERE present=1 ORDER BY id LIMIT ? OFFSET ?',
                          (count, (page - 1) * count)).fetchall()
        return total, rows


def find(item_id: int) -> sqlite3.Row | None:
    """
    仅返回当前快照中的作品。

    :param item_id: 同人志索引编号。
    """
    with _index() as db:
        return db.execute('SELECT * FROM works WHERE present=1 AND id=?', (item_id,)).fetchone()
