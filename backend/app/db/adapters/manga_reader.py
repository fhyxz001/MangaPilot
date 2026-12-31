"""独立阅读记录库，按用户、条目和建档时间隔离，防止复用的条目 ID 串档。"""

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from typing import Any

from app.application.manga.settings import get_manga_config_dir


@contextmanager
def _store(*, doujin: bool = False) -> Iterator[sqlite3.Connection]:
    """连接仅覆盖一次读写，避免跨工作线程共享 SQLite 连接。"""
    path = get_manga_config_dir() / ("doujin-reader.sqlite3" if doujin else "manga-reader.sqlite3")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS progress (
            owner INTEGER, item INTEGER, created REAL, page INTEGER, total INTEGER,
            finished INTEGER, revision INTEGER, updated REAL, PRIMARY KEY(owner,item,created))""")
        db.execute("""CREATE TABLE IF NOT EXISTS bookmark (
            owner INTEGER, item INTEGER, created REAL, page INTEGER, PRIMARY KEY(owner,item,created,page))""")
        db.execute("CREATE INDEX IF NOT EXISTS recent ON progress(owner,updated DESC)")
        yield db


def state(key: tuple[int, int, float], *, doujin: bool = False) -> dict[str, Any]:
    """返回指定条目的进度与书签，没有记录时从第一页开始。"""
    with _store(doujin=doujin) as db:
        row = db.execute(
            "SELECT page, finished, revision FROM progress WHERE owner=? AND item=? AND created=?", key
        ).fetchone()
        marks = db.execute("SELECT page FROM bookmark WHERE owner=? AND item=? AND created=? ORDER BY page", key)
        return {
            "page": row["page"] if row else 1,
            "finished": bool(row and row["finished"]),
            "revision": row["revision"] if row else 0,
            "bookmarks": [r[0] for r in marks],
        }


def save(key: tuple[int, int, float], page: int, total: int, finished: bool, revision: int,
         *, doujin: bool = False) -> bool:
    """仅允许基于最近版本提交，旧设备滞后请求不会覆盖新进度。"""
    with _store(doujin=doujin) as db:
        if revision == 0:
            result = db.execute(
                "INSERT OR IGNORE INTO progress VALUES (?,?,?,?,?,?,1,?)", (*key, page, total, finished, time.time())
            )
        else:
            result = db.execute(
                """UPDATE progress SET page=?, total=?, finished=?, revision=revision+1, updated=?
                WHERE owner=? AND item=? AND created=? AND revision=?""",
                (page, total, finished, time.time(), *key, revision),
            )
        return result.rowcount == 1


def bookmark(key: tuple[int, int, float], page: int, enabled: bool, *, doujin: bool = False) -> None:
    """书签独立增删，不覆盖其他端的阅读位置。"""
    with _store(doujin=doujin) as db:
        if enabled:
            db.execute("INSERT OR IGNORE INTO bookmark VALUES (?,?,?,?)", (*key, page))
        else:
            db.execute("DELETE FROM bookmark WHERE owner=? AND item=? AND created=? AND page=?", (*key, page))


def recent(owner: int) -> list[sqlite3.Row]:
    """取最近阅读的条目，调用方再核对主库中的文件状态。"""
    with _store() as db:
        return db.execute("SELECT * FROM progress WHERE owner=? ORDER BY updated DESC LIMIT 200", (owner,)).fetchall()


def progress_for_items(owner: int, items: list[int]) -> list[sqlite3.Row]:
    """
    批量读取当前用户的指定卷进度，列表作为单个参数传递，避免超出 SQLite 绑定参数上限。

    :param owner: 当前用户编号。
    :param items: 主库确认可读的条目编号。
    :return: 按更新时间倒序排列的记录，调用方仍需比对建档时间。
    """
    if not items:
        return []
    with _store() as db:
        return db.execute(
            """SELECT item, created, page, total, finished, updated FROM progress
               WHERE owner = ? AND item IN (SELECT value FROM json_each(?))
               ORDER BY updated DESC, item DESC""",
            (owner, json.dumps(items)),
        ).fetchall()
