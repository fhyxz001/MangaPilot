"""
漫画书架和阅读进度的批量只读投影，不持有会话或事务。
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.manga import MangaItem, MangaSeries


def readable_items(session: Session, series_ids: set[int]) -> dict[int, tuple[int, float]]:
    """
    按详情页的本地可读条件查出卷号对应的系列编号和建档时间。

    :param session: 主库会话。
    :param series_ids: 当前请求的系列编号。
    :return: 以条目编号为键的系列和建档时间映射。
    """
    query = select(MangaItem.id, MangaItem.series_id, MangaItem.created_at).where(
        MangaItem.series_id.in_(series_ids), MangaItem.removed_at.is_(None),
        MangaItem.missing.is_(False), MangaItem.is_corrupt.is_(False), MangaItem.availability == "available",
    )
    return {item: (series, created) for item, series, created in session.execute(query)}


def dashboard_series(session: Session) -> dict[str, list[dict[str, object]]]:
    """
    分别取最近更新和最新建档的系列，并对两组编号一次性汇总在库卷数。

    :param session: 看板查询的主库会话。
    :return: 两个有序系列列表，时间相同按系列编号倒序。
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
