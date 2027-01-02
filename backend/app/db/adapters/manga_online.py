"""
Suwayomi 在线章节的续读资料：进度沿用阅读器独立库，此处只补充标题、封面和所属漫画。
"""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.db.adapters.manga_reader import _store


@contextmanager
def _chapters() -> Iterator[sqlite3.Connection]:
    """
    打开阅读记录库并确保在线章节资料表存在。

    :yields: 覆盖单次读写的数据库连接
    """
    with _store() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS online_chapter (
            owner INTEGER NOT NULL, item INTEGER NOT NULL, manga INTEGER NOT NULL, series TEXT NOT NULL,
            title TEXT NOT NULL, cover TEXT, updated REAL NOT NULL, PRIMARY KEY(owner,item))""")
        yield db


def remember(owner: int, chapter_id: int, manga_id: int, series: str, title: str, cover: str | None) -> None:
    """
    打开章节时更新展示资料，不改变阅读进度。

    :param owner: 按用户和服务地址隔离的负数标识
    :param chapter_id: Suwayomi 章节编号
    :param manga_id: Suwayomi 漫画编号
    :param series: 漫画标题
    :param title: 章节标题
    :param cover: 经同源代理的封面地址
    """
    with _chapters() as db:
        db.execute("INSERT OR REPLACE INTO online_chapter VALUES (?,?,?,?,?,?,?)",
                   (owner, chapter_id, manga_id, series, title, cover, time.time()))


def recent(owner: int, limit: int) -> list[dict[str, Any]]:
    """
    每部在线漫画取最近阅读的一章，已读完的章节不再出现在续读列表。

    :param owner: 按用户和服务地址隔离的负数标识
    :param limit: 返回条数上限
    :return: 与本地续读条目字段一致的记录，附带来源和漫画编号
    """
    with _chapters() as db:
        rows = db.execute(
            """SELECT c.item, c.manga, c.series, c.title, c.cover, p.page, p.total, p.finished, p.updated
               FROM online_chapter c JOIN progress p ON p.owner=c.owner AND p.item=c.item AND p.created=0
               WHERE c.owner=? ORDER BY p.updated DESC LIMIT 400""", (owner,)).fetchall()
    result, seen = [], set()
    for row in rows:
        if row["manga"] in seen:
            continue
        seen.add(row["manga"])
        if row["finished"]:
            continue
        result.append({"id": row["item"], "series": row["series"], "title": row["title"], "page": row["page"],
                       "total": row["total"], "updated": row["updated"], "cover": row["cover"],
                       "source": "suwayomi", "cid": str(row["manga"])})
        if len(result) >= limit:
            break
    return result
