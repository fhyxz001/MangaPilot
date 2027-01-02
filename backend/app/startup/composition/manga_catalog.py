"""
把站外作品登记到本地书库：优先复用已有系列，没有时建立不含文件的系列供追更使用。
"""

import time
from collections.abc import Callable

from sqlalchemy import select

from app.application.manga.archive import _save_cover_bytes
from app.application.manga.shelf_matching import match_explore_candidates
from app.db.models.manga import MangaSeries
from app.db.oper.manga import all_series_for_matching
from app.db.session import SessionFactory
from app.runtime.log import logger

_STATUS = {
    "連載": "ongoing", "连载": "ongoing", "連載中": "ongoing", "连载中": "ongoing", "ongoing": "ongoing",
    "完結": "completed", "完结": "completed", "已完結": "completed", "已完结": "completed", "completed": "completed",
    "publishing_finished": "completed", "on_hiatus": "hiatus", "cancelled": "cancelled",
}


def ensure_series(
    title: str,
    *,
    aliases: list[str] | None = None,
    authors: list[str] | None = None,
    tags: list[str] | None = None,
    status: str = "",
    summary: str = "",
    cover_key: str = "",
    fetch_cover: Callable[[], bytes] | None = None,
    metadata_source: str | None = None,
    metadata_id: str | None = None,
) -> tuple[int, bool]:
    """
    按元数据标识或书名、别名与作者保守匹配本地系列，找不到时新建。

    新系列不锁定元数据，后续仍可自动刮削。

    :param title: 作品主标题
    :param aliases: 其他标题
    :param authors: 作者
    :param tags: 分类标签
    :param status: 来源站点的连载状态
    :param summary: 简介
    :param cover_key: 封面缓存键，为空时不保存封面
    :param fetch_cover: 仅在新建系列时调用的封面下载函数
    :param metadata_source: 可选元数据源名称（如 ``bangumi``、``anilist``）
    :param metadata_id: 可选元数据源条目编号
    :return: 系列编号，以及是否为本次新建
    :raises ValueError: 标题为空，或已有同名但作者不同的系列
    """
    title = title.strip()[:512]
    if not title:
        raise ValueError("作品缺少标题，无法加入书库")
    names = list(dict.fromkeys(name.strip() for name in aliases or [] if name and name.strip() and name.strip() != title))
    people = list(dict.fromkeys(name.strip() for name in authors or [] if name and name.strip()))
    with SessionFactory() as db:
        if metadata_source and metadata_id:
            existing = db.scalar(
                select(MangaSeries.id).where(
                    MangaSeries.metadata_source == metadata_source,
                    MangaSeries.metadata_id == str(metadata_id),
                )
            )
            if existing is not None:
                return int(existing), False
        candidates = all_series_for_matching(db)
    item = {"comic_id": "1", "title": title, "alt_titles": names, "authors": people}
    if found := match_explore_candidates([item], candidates).get("1"):
        return found[0], False
    if any(row["title"] == title for row in candidates):
        # 再建一个同名系列会让后续扫描无法判断文件归属。
        raise ValueError(f"书库中已有同名系列《{title}》但作者不同，请在该系列的详情页设置追更")
    cover = None
    if cover_key and fetch_cover:
        try:
            cover = _save_cover_bytes(fetch_cover(), cover_key)
        except Exception as exc:
            logger.warning(f"保存《{title}》封面失败：{type(exc).__name__}")
    now = time.time()
    with SessionFactory() as db:
        series = MangaSeries(
            title=title,
            aliases=names,
            authors=people,
            circles=[],
            tags=list(dict.fromkeys(tags or [])),
            status=_STATUS.get(status.strip().lower(), "unknown"),
            summary=summary.strip() or None,
            cover_path=cover,
            metadata_source=metadata_source or None,
            metadata_id=str(metadata_id) if metadata_source and metadata_id else None,
            created_at=now,
            updated_at=now,
        )
        db.add(series)
        db.commit()
        return series.id, True
