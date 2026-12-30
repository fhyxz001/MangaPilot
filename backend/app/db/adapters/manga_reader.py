"""独立阅读记录库，按用户、条目和建档时间隔离，防止复用的条目 ID 串档。"""

import sqlite3
import time
from contextlib import closing, contextmanager
from collections.abc import Iterator
from typing import Any

from app.application.manga.settings import get_manga_config_dir


@contextmanager
def _store() -> Iterator[sqlite3.Connection]:
    """连接仅覆盖一次读写，避免跨工作线程共享 SQLite 连接。"""
    path = get_manga_config_dir() / "manga-reader.sqlite3"
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS progress (
            owner INTEGER, item INTEGER, created REAL, page INTEGER, total INTEGER,
            finished INTEGER, revision INTEGER, updated REAL, PRIMARY KEY(owner,item,created))""")
        db.execute("""CREATE TABLE IF NOT EXISTS bookmark (
            owner INTEGER, item INTEGER, created REAL, page INTEGER, PRIMARY KEY(owner,item,created,page))""")
        db.execute("CREATE INDEX IF NOT EXISTS recent ON progress(owner,updated DESC)")
        yield db


def state(key: tuple[int, int, float]) -> dict[str, Any]:
    """返回指定条目的进度与书签，没有记录时从第一页开始。"""
    with _store() as db:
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


def save(key: tuple[int, int, float], page: int, total: int, finished: bool, revision: int) -> bool:
    """仅允许基于最近版本提交，旧设备滞后请求不会覆盖新进度。"""
    with _store() as db:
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


def bookmark(key: tuple[int, int, float], page: int, enabled: bool) -> None:
    """书签独立增删，不覆盖其他端的阅读位置。"""
    with _store() as db:
        if enabled:
            db.execute("INSERT OR IGNORE INTO bookmark VALUES (?,?,?,?)", (*key, page))
        else:
            db.execute("DELETE FROM bookmark WHERE owner=? AND item=? AND created=? AND page=?", (*key, page))


def recent(owner: int) -> list[sqlite3.Row]:
    """取最近阅读的条目，调用方再核对主库中的文件状态。"""
    with _store() as db:
        return db.execute("SELECT * FROM progress WHERE owner=? ORDER BY updated DESC LIMIT 200", (owner,)).fetchall()
