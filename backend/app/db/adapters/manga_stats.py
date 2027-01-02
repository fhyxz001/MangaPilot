"""
阅读流水与统计：进度表只保留每卷最后位置，时长、热力图和年度报告从本模块的追加记录汇总。
"""

import json
import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.db.adapters.manga_reader import _store

# 与更新日历一致，统一按北京时间划分自然日。
ZONE = timezone(timedelta(hours=8))
_CLOCK_SKEW = 300


@contextmanager
def _log() -> Iterator[sqlite3.Connection]:
    """
    打开阅读记录库并确保流水表与书架同步表存在。

    :yields: 覆盖单次读写的数据库连接
    """
    with _store() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS reading_log (
            owner INTEGER NOT NULL, id TEXT NOT NULL, source TEXT NOT NULL, item INTEGER NOT NULL,
            series TEXT NOT NULL, title TEXT NOT NULL, at REAL NOT NULL, day TEXT NOT NULL, hour INTEGER NOT NULL,
            seconds INTEGER NOT NULL, pages INTEGER NOT NULL, finished INTEGER NOT NULL, PRIMARY KEY(owner,id))""")
        db.execute("CREATE INDEX IF NOT EXISTS reading_day ON reading_log(owner,day)")
        yield db


def append(owner: int, entries: Iterable[dict[str, Any]]) -> int:
    """
    追加客户端上报的阅读片段；相同标识只记一次，离线补传可以安全重试。

    :param owner: 当前读者编号
    :param entries: 已校验的片段，``at`` 为结束时间的 Unix 秒
    :return: 新写入的条数
    """
    limit = time.time() + _CLOCK_SKEW
    count = 0
    with _log() as db:
        for entry in entries:
            at = min(float(entry["at"]), limit)
            moment = datetime.fromtimestamp(at, ZONE)
            count += db.execute(
                "INSERT OR IGNORE INTO reading_log VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (owner, entry["id"], entry["source"], entry["item"], entry["series"], entry["title"], at,
                 moment.date().isoformat(), moment.hour, entry["seconds"], entry["pages"], int(entry["finished"])),
            ).rowcount
    return count


def _streaks(days: list[str]) -> tuple[int, int]:
    """
    计算连续阅读天数；今天尚未阅读时，截至昨天的连续记录仍然有效。

    :param days: 升序且不重复的日期
    :return: 当前连续天数和历史最长连续天数
    """
    longest = current = 0
    previous: date | None = None
    for text in days:
        day = date.fromisoformat(text)
        current = current + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(longest, current)
        previous = day
    today = datetime.now(ZONE).date()
    if previous is None or today - previous > timedelta(days=1):
        current = 0
    return current, longest


def summary(owner: int, year: int) -> dict[str, Any]:
    """
    汇总指定年份的阅读时长、页数、读完卷数和作品排行。

    :param owner: 当前读者编号
    :param year: 公历年份
    :return: 总计、按日与按小时分布、连续天数、来源占比和前十作品
    """
    scope = (owner, f"{year:04d}-01-01", f"{year:04d}-12-31")
    where = "FROM reading_log WHERE owner=? AND day BETWEEN ? AND ?"
    totals = "SUM(seconds) AS seconds, SUM(pages) AS pages, SUM(finished) AS finished"
    with _log() as db:
        days = [dict(row) for row in db.execute(f"SELECT day AS date, {totals} {where} GROUP BY day ORDER BY day", scope)]
        hours = dict(db.execute(f"SELECT hour, SUM(seconds) {where} GROUP BY hour", scope).fetchall())
        name = "CASE WHEN series='' THEN title ELSE series END"
        series = [dict(row) for row in db.execute(
            f"SELECT {name} AS title, {totals}, COUNT(DISTINCT day) AS days {where} "
            f"GROUP BY {name} ORDER BY seconds DESC, pages DESC LIMIT 10", scope)]
        works = db.execute(f"SELECT COUNT(DISTINCT {name}) {where}", scope).fetchone()[0]
        sources = [dict(row) for row in db.execute(
            f"SELECT source, {totals} {where} GROUP BY source ORDER BY seconds DESC", scope)]
        years = [int(row[0]) for row in db.execute(
            "SELECT DISTINCT substr(day,1,4) FROM reading_log WHERE owner=? ORDER BY 1 DESC", (owner,))]
        every = [row[0] for row in db.execute("SELECT DISTINCT day FROM reading_log WHERE owner=? ORDER BY day", (owner,))]
    current, _ = _streaks(every)
    _, longest = _streaks([row["date"] for row in days])
    months = [0] * 12
    for row in days:
        months[int(row["date"][5:7]) - 1] += row["seconds"]
    return {
        "year": year,
        "years": years,
        "seconds": sum(row["seconds"] for row in days),
        "pages": sum(row["pages"] for row in days),
        "finished": sum(row["finished"] for row in days),
        "works": works,
        "active_days": len(days),
        "current_streak": current,
        "longest_streak": longest,
        "days": days,
        "months": months,
        "hours": [hours.get(hour, 0) for hour in range(24)],
        "series": series,
        "sources": sources,
    }


def document(owner: int, key: str, value: Any = None) -> dict[str, Any] | None:
    """
    读写按用户保存的小型界面数据，供多台设备共用。

    :param owner: 当前读者编号
    :param key: 服务端固定的数据名称
    :param value: 为 None 时只读取，否则整体替换
    :return: 当前内容和更新时间；从未保存时为 None
    """
    with _store() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS documents (
            owner INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, updated REAL NOT NULL,
            PRIMARY KEY(owner,key))""")
        if value is not None:
            db.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?,?)",
                       (owner, key, json.dumps(value, ensure_ascii=False), time.time()))
        row = db.execute("SELECT value, updated FROM documents WHERE owner=? AND key=?", (owner, key)).fetchone()
    return {"value": json.loads(row["value"]), "updated": row["updated"]} if row else None
