"""
独立阅读记录库，按用户、条目和建档时间隔离，防止复用的条目 ID 串档。
"""

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from app.application.manga.settings import get_manga_config_dir


@contextmanager
def _store(*, doujin: bool = False) -> Iterator[sqlite3.Connection]:
    """
    连接仅覆盖一次读写，避免跨工作线程共享 SQLite 连接。

    :param doujin: 是否打开同人志阅读库
    :yields: 已初始化表结构的 SQLite 连接
    """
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


@contextmanager
def _readonly(path: Path) -> Iterator[sqlite3.Connection | None]:
    """
    仅在伴随数据库已存在时打开短连接读取，避免查询阶段创建空文件。

    :param path: 目标 SQLite 文件路径
    :yields: 数据库连接；文件不存在时为 None
    """
    if not path.exists():
        yield None
        return
    with closing(sqlite3.connect(path, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        yield db


def _has_table(db: sqlite3.Connection, table_name: str) -> bool:
    """
    检查指定表是否已存在。

    :param db: 当前数据库连接
    :param table_name: 待检测的表名
    :return: 表存在时返回 True
    """
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
        ).fetchone()
        is not None
    )


def state(key: tuple[int, int, float], *, doujin: bool = False) -> dict[str, Any]:
    """
    返回指定条目的进度与书签，没有记录时从第一页开始。

    :param key: ``(owner, item, created)`` 隔离键
    :param doujin: 是否读取同人志阅读库
    :return: 含页码、完读标记、版本号与书签列表的字典
    """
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
    """
    仅允许基于最近版本提交，旧设备滞后请求不会覆盖新进度。

    :param key: ``(owner, item, created)`` 隔离键
    :param page: 当前页码
    :param total: 总页数
    :param finished: 是否已读完
    :param revision: 客户端持有的乐观锁版本号
    :param doujin: 是否写入同人志阅读库
    :return: 成功写入时返回 True
    """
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
    """
    书签独立增删，不覆盖其他端的阅读位置。

    :param key: ``(owner, item, created)`` 隔离键
    :param page: 书签页码
    :param enabled: 为 True 时添加，否则删除
    :param doujin: 是否操作同人志阅读库
    """
    with _store(doujin=doujin) as db:
        if enabled:
            db.execute("INSERT OR IGNORE INTO bookmark VALUES (?,?,?,?)", (*key, page))
        else:
            db.execute("DELETE FROM bookmark WHERE owner=? AND item=? AND created=? AND page=?", (*key, page))


def recent(owner: int) -> list[sqlite3.Row]:
    """
    取最近阅读的条目，调用方再核对主库中的文件状态。

    :param owner: 当前用户编号
    :return: 最近 200 条阅读记录
    """
    with _store() as db:
        return db.execute("SELECT * FROM progress WHERE owner=? ORDER BY updated DESC LIMIT 200", (owner,)).fetchall()


def all_progress(owner: int) -> list[sqlite3.Row]:
    """
    按最近阅读时间倒序读取指定用户的全部进度记录，不受 200 条上限限制。

    伴随数据库或进度表尚不存在时返回空列表，不创建空文件。

    :param owner: 当前用户编号或 115 负值隔离标识
    :return: 按更新时间倒序、条目编号倒序排列的全部记录
    """
    path = get_manga_config_dir() / "manga-reader.sqlite3"
    with _readonly(path) as db:
        if db is None or not _has_table(db, "progress"):
            return []
        return db.execute(
            """SELECT item, created, page, total, finished, updated FROM progress
               WHERE owner = ? ORDER BY updated DESC, item DESC""",
            (owner,),
        ).fetchall()


def series_preferences(owner: int) -> dict[tuple[int, float], dict[str, Any]]:
    """
    只读获取指定用户的全部系列收藏、状态、评分与更新时间。

    伴随数据库或 ``series_preferences`` 表尚不存在时返回空映射，不写入文件。

    :param owner: 当前用户编号
    :return: 以 ``(series_id, created_at)`` 为键的偏好字典
    """
    path = get_manga_config_dir() / "manga-reader.sqlite3"
    with _readonly(path) as db:
        if db is None or not _has_table(db, "series_preferences"):
            return {}
        rows = db.execute(
            "SELECT series, created, favorite, status, rating, note, updated FROM series_preferences WHERE owner=?",
            (owner,),
        ).fetchall()
        return {
            (int(row["series"]), float(row["created"])): {
                "favorite": bool(row["favorite"]),
                "status": str(row["status"] or "none"),
                "rating": int(row["rating"] or 0),
                "note": str(row["note"] or ""),
                "updated": float(row["updated"] or 0.0),
            }
            for row in rows
        }


def unread_update_keys() -> set[tuple[int, float]]:
    """
    只读获取存在未读更新或新刊提醒的系列隔离键集合。

    仅统计 ``seen = 0`` 且类型为 ``update`` 或 ``published`` 的通知；
    伴随数据库或表不存在时返回空集合。

    :return: ``(series_id, created_at)`` 元组集合
    """
    path = get_manga_config_dir() / "manga-updates.sqlite3"
    with _readonly(path) as db:
        if db is None or not _has_table(db, "notices"):
            return set()
        rows = db.execute(
            "SELECT DISTINCT sid, created FROM notices WHERE seen = 0 AND kind IN ('update', 'published')"
        ).fetchall()
        return {(int(row["sid"]), float(row["created"])) for row in rows}


def progress_for_items(owner: int, items: list[int]) -> list[sqlite3.Row]:
    """
    批量读取当前用户的指定卷进度，列表作为单个参数传递，避免超出 SQLite 绑定参数上限。

    :param owner: 当前用户编号
    :param items: 主库或索引确认的条目编号
    :return: 按更新时间倒序排列的记录，调用方仍需比对建档时间
    """
    if not items:
        return []
    path = get_manga_config_dir() / "manga-reader.sqlite3"
    with _readonly(path) as db:
        if db is None or not _has_table(db, "progress"):
            return []
        return db.execute(
            """SELECT item, created, page, total, finished, updated FROM progress
               WHERE owner = ? AND item IN (SELECT value FROM json_each(?))
               ORDER BY updated DESC, item DESC""",
            (owner, json.dumps(items)),
        ).fetchall()
