"""
系列与 Bangumi / AniList 条目的绑定，以及最近一次进度回写结果。
"""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.db.adapters.manga_reader import _store


@contextmanager
def _links() -> Iterator[sqlite3.Connection]:
    """
    打开阅读记录库并确保绑定表存在。

    :yields: 覆盖单次读写的数据库连接
    """
    with _store() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS tracker_link (
            owner INTEGER NOT NULL, series INTEGER NOT NULL, created REAL NOT NULL, source TEXT NOT NULL,
            remote TEXT NOT NULL, manual INTEGER NOT NULL, synced REAL, message TEXT, error TEXT,
            PRIMARY KEY(owner,series,created,source))""")
        yield db


def links(owner: int, series: int, created: float) -> dict[str, dict[str, Any]]:
    """
    读取单个系列的绑定。

    :param owner: 当前读者编号
    :param series: 系列编号
    :param created: 系列建档时间，避免编号复用时串用旧绑定
    :return: 以来源为键的绑定记录
    """
    with _links() as db:
        rows = db.execute("SELECT * FROM tracker_link WHERE owner=? AND series=? AND created=?",
                          (owner, series, created)).fetchall()
    return {row["source"]: dict(row) for row in rows}


def bind(owner: int, series: int, created: float, source: str, remote: str, *, manual: bool) -> None:
    """
    保存条目绑定；更换条目时清除旧的同步结果。

    :param owner: 当前读者编号
    :param series: 系列编号
    :param created: 系列建档时间
    :param source: ``bangumi`` 或 ``anilist``
    :param remote: 来源条目编号
    :param manual: 是否由用户指定，自动匹配不会覆盖用户指定的条目
    """
    with _links() as db:
        db.execute("INSERT OR REPLACE INTO tracker_link VALUES (?,?,?,?,?,?,NULL,NULL,NULL)",
                   (owner, series, created, source, remote, int(manual)))


def unbind(owner: int, series: int, created: float, source: str) -> None:
    """
    移除绑定，之后可重新自动匹配。

    :param owner: 当前读者编号
    :param series: 系列编号
    :param created: 系列建档时间
    :param source: ``bangumi`` 或 ``anilist``
    """
    with _links() as db:
        db.execute("DELETE FROM tracker_link WHERE owner=? AND series=? AND created=? AND source=?",
                   (owner, series, created, source))


def finish(owner: int, series: int, created: float, source: str, *, message: str = "", error: str = "") -> None:
    """
    记录一次回写结果；失败时保留上次成功时间。

    :param owner: 当前读者编号
    :param series: 系列编号
    :param created: 系列建档时间
    :param source: ``bangumi`` 或 ``anilist``
    :param message: 成功说明
    :param error: 失败原因
    """
    with _links() as db:
        db.execute("""UPDATE tracker_link SET synced=CASE WHEN ?='' THEN ? ELSE synced END, message=?, error=?
                   WHERE owner=? AND series=? AND created=? AND source=?""",
                   (error, time.time(), message, error, owner, series, created, source))
