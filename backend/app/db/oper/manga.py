"""
漫画书架和阅读进度的批量只读投影，不持有会话或事务。
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.manga import MangaItem, MangaSeries

_CHUNK_SIZE = 500


def _chunks(values: Sequence[int] | set[int]) -> list[list[int]]:
    """
    将编号集合切分为适合 SQLite 绑定参数上限的批次。

    :param values: 原始编号集合或序列
    :return: 按批次切分后的编号列表
    """
    ordered = list(values)
    return [ordered[idx : idx + _CHUNK_SIZE] for idx in range(0, len(ordered), _CHUNK_SIZE)]


def readable_items(session: Session, series_ids: set[int]) -> dict[int, tuple[int, float]]:
    """
    按详情页的本地可读条件查出卷号对应的系列编号和建档时间。

    :param session: 主库会话
    :param series_ids: 当前请求的系列编号
    :return: 以条目编号为键的系列和建档时间映射
    """
    if not series_ids:
        return {}
    result: dict[int, tuple[int, float]] = {}
    for batch in _chunks(series_ids):
        query = select(MangaItem.id, MangaItem.series_id, MangaItem.created_at).where(
            MangaItem.series_id.in_(batch),
            MangaItem.removed_at.is_(None),
            MangaItem.missing.is_(False),
            MangaItem.is_corrupt.is_(False),
            MangaItem.availability == "available",
        )
        for item, series, created in session.execute(query):
            result[int(item)] = (int(series), float(created))
    return result


def item_series_created(
    session: Session,
    item_ids: Sequence[int] | set[int],
    *,
    readable_only: bool = False,
) -> dict[int, tuple[int, float]]:
    """
    批量查询条目编号对应的所属系列和建档时间，用于跨库匹配阅读进度。

    :param session: 主库会话
    :param item_ids: 阅读进度中出现的条目编号
    :param readable_only: 为 True 时仅匹配未移除、未缺失、未损坏且可用的本地卷册
    :return: 以条目编号为键的 ``(series_id, created_at)`` 映射
    """
    if not item_ids:
        return {}
    result: dict[int, tuple[int, float]] = {}
    for batch in _chunks(item_ids):
        query = select(MangaItem.id, MangaItem.series_id, MangaItem.created_at).where(
            MangaItem.id.in_(batch),
            MangaItem.series_id.is_not(None),
        )
        if readable_only:
            query = query.where(
                MangaItem.removed_at.is_(None),
                MangaItem.missing.is_(False),
                MangaItem.is_corrupt.is_(False),
                MangaItem.availability == "available",
            )
        for item_id, sid, created in session.execute(query):
            result[int(item_id)] = (int(sid), float(created))
    return result


def readable_counts(session: Session, series_ids: Sequence[int] | set[int] | None = None) -> dict[int, int]:
    """
    批量汇总各系列的本地可读卷册数量。

    :param session: 主库会话
    :param series_ids: 可选的目标系列编号集合；为 None 时统计全部系列
    :return: 以系列编号为键的可读卷册数量映射
    """
    base = (
        MangaItem.series_id.is_not(None),
        MangaItem.removed_at.is_(None),
        MangaItem.missing.is_(False),
        MangaItem.is_corrupt.is_(False),
        MangaItem.availability == "available",
    )
    if series_ids is None:
        query = select(MangaItem.series_id, func.count(MangaItem.id)).where(*base).group_by(MangaItem.series_id)
        return {int(sid): int(cnt) for sid, cnt in session.execute(query)}
    if not series_ids:
        return {}
    result: dict[int, int] = {}
    for batch in _chunks(series_ids):
        query = (
            select(MangaItem.series_id, func.count(MangaItem.id))
            .where(*base, MangaItem.series_id.in_(batch))
            .group_by(MangaItem.series_id)
        )
        for sid, cnt in session.execute(query):
            result[int(sid)] = int(cnt)
    return result


def series_item_stats(session: Session, series_ids: Sequence[int] | set[int]) -> dict[int, dict[str, Any]]:
    """
    批量汇总指定系列的有效卷数、损坏数、重复数、云归档数与总容量。

    :param session: 主库会话
    :param series_ids: 目标系列编号
    :return: 以系列编号为键的统计字典
    """
    if not series_ids:
        return {}
    stats: dict[int, dict[str, Any]] = {}
    for batch in _chunks(series_ids):
        totals = (
            select(
                MangaItem.series_id,
                func.count().filter(MangaItem.missing.is_(False)).label("item_count"),
                func.count()
                .filter(MangaItem.missing.is_(False), MangaItem.is_corrupt.is_(True))
                .label("corrupt_count"),
                func.count()
                .filter(MangaItem.missing.is_(False), MangaItem.is_duplicate.is_(True))
                .label("duplicate_count"),
                func.coalesce(
                    func.sum(MangaItem.file_size).filter(MangaItem.missing.is_(False)), 0
                ).label("total_size"),
                func.count().filter(MangaItem.availability == "archived_115").label("archived_count"),
            )
            .where(MangaItem.removed_at.is_(None), MangaItem.series_id.in_(batch))
            .group_by(MangaItem.series_id)
        )
        for row in session.execute(totals).mappings():
            stats[int(row["series_id"])] = dict(row)
    return stats


def series_items_for_gaps(session: Session, series_ids: Sequence[int] | set[int]) -> dict[int, list[dict[str, Any]]]:
    """
    读取用于计算缺卷与缺话的轻量条目字段，不加载完整 ORM 对象。

    :param session: 主库会话
    :param series_ids: 目标系列编号
    :return: 按系列编号分组的条目字段列表
    """
    if not series_ids:
        return {}
    grouped: dict[int, list[dict[str, Any]]] = {}
    for batch in _chunks(series_ids):
        query = select(
            MangaItem.series_id,
            MangaItem.volume_no,
            MangaItem.chapter_no,
            MangaItem.missing,
            MangaItem.removed_at,
        ).where(
            MangaItem.series_id.in_(batch),
            MangaItem.removed_at.is_(None),
            MangaItem.missing.is_(False),
        )
        for sid, volume_no, chapter_no, missing, removed_at in session.execute(query):
            grouped.setdefault(int(sid), []).append(
                {
                    "volume_no": volume_no,
                    "chapter_no": chapter_no,
                    "missing": bool(missing),
                    "removed_at": removed_at,
                }
            )
    return grouped


def series_items_for_volumes(session: Session, series_ids: Sequence[int] | set[int]) -> dict[int, list[MangaItem]]:
    """
    批量查询指定系列的在库未移除卷册对象，用于构建批量卷册目录。

    :param session: 主库会话
    :param series_ids: 目标系列编号
    :return: 按系列编号分组的 ``MangaItem`` 列表
    """
    if not series_ids:
        return {}
    grouped: dict[int, list[MangaItem]] = {}
    for batch in _chunks(series_ids):
        query = select(MangaItem).where(
            MangaItem.series_id.in_(batch),
            MangaItem.removed_at.is_(None),
            MangaItem.missing.is_(False),
        )
        for item in session.scalars(query):
            if item.series_id is not None:
                grouped.setdefault(int(item.series_id), []).append(item)
    return grouped


def series_by_ids(session: Session, series_ids: Sequence[int] | set[int]) -> dict[int, MangaSeries]:
    """
    按编号集合批量加载漫画系列对象。

    :param session: 主库会话
    :param series_ids: 目标系列编号
    :return: 以系列编号为键的 ``MangaSeries`` 映射
    """
    if not series_ids:
        return {}
    rows: dict[int, MangaSeries] = {}
    for batch in _chunks(series_ids):
        for series in session.scalars(select(MangaSeries).where(MangaSeries.id.in_(batch))):
            rows[int(series.id)] = series
    return rows


def all_series_for_matching(session: Session) -> list[dict[str, Any]]:
    """
    读取全库系列的标题、别名与作者字段，供探索条目保守匹配使用。

    :param session: 主库会话
    :return: 仅含匹配所需字段的系列字典列表
    """
    query = select(
        MangaSeries.id,
        MangaSeries.title,
        MangaSeries.title_zh,
        MangaSeries.title_ja,
        MangaSeries.title_en,
        MangaSeries.aliases,
        MangaSeries.authors,
        MangaSeries.circles,
    )
    return [dict(row) for row in session.execute(query).mappings()]


def dashboard_series(session: Session) -> dict[str, list[dict[str, object]]]:
    """
    分别取最近更新和最新建档的系列，并对两组编号一次性汇总在库卷数。

    :param session: 看板查询的主库会话
    :return: 两个有序系列列表，时间相同按系列编号倒序
    """
    query = select(
        MangaSeries.id, MangaSeries.title, MangaSeries.title_zh, MangaSeries.cover_path,
        MangaSeries.status, MangaSeries.updated_at, MangaSeries.created_at,
    ).limit(12)
    groups = {
        "recent_series": session.execute(query.order_by(MangaSeries.updated_at.desc(), MangaSeries.id.desc())).all(),
        "new_series": session.execute(query.order_by(MangaSeries.created_at.desc(), MangaSeries.id.desc())).all(),
    }
    ids = {row.id for rows in groups.values() for row in rows}
    counts = dict(session.execute(
        select(MangaItem.series_id, func.count(MangaItem.id))
        .where(MangaItem.missing.is_(False), MangaItem.removed_at.is_(None), MangaItem.series_id.in_(ids))
        .group_by(MangaItem.series_id)
    ).all()) if ids else {}
    return {
        key: [
            {
                "id": row.id,
                "title": row.title_zh or row.title,
                "cover_url": f"/api/v1/manga/covers/{row.cover_path}" if row.cover_path else None,
                "status": row.status,
                "item_count": int(counts.get(row.id, 0)),
                "updated_at": row.updated_at,
                "created_at": row.created_at,
            }
            for row in rows
        ]
        for key, rows in groups.items()
    }
