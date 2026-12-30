"""
漫画书架的历史快照、增量重复分组和非破坏性维护。
"""

import time
from collections import defaultdict
from itertools import batched
from pathlib import Path

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, load_only

from app.application.manga.archive import compute_full_hash
from app.application.manga.progress import checkpoint
from app.db.models.manga import MangaHistory, MangaItem, MangaSeries

METADATA_FIELDS = (
    "title", "title_zh", "title_ja", "title_en", "aliases", "authors", "circles", "tags", "status",
    "publisher", "year", "summary", "rating", "language", "cover_path", "metadata_source", "metadata_id",
    "metadata_locked", "metadata_updated_at", "scrape_status", "scrape_error", "next_retry_at",
)


def remember(db: Session, series: MangaSeries, action: str) -> None:
    """
    与修改同事务保存元数据，历史记录不包含登录配置。
    """
    db.add(MangaHistory(series_id=series.id, action=action,
                        snapshot={name: getattr(series, name) for name in METADATA_FIELDS}))


def duplicate_keys(item: MangaItem) -> tuple[tuple | None, str | None, str | None]:
    """
    修改前后各捕获一次，避免移走条目时遗留单成员分组。
    """
    slot = None
    if item.series_id and (item.volume_no is not None or item.chapter_no is not None):
        slot = (item.series_id, item.kind, item.volume_no, item.chapter_no)
    return slot, item.content_hash, item.duplicate_group


def recompute_duplicates(db: Session, changed: set | None = None) -> int:
    """
    只展开变更涉及的卷号、快速指纹及其旧分组；完整校验后才允许建立内容边。

    :param db: 调用方持有的事务
    :param changed: 变更键；仅显式维护任务传入 None 以重建全库
    :return: 全库当前重复条目数
    """
    db.flush()
    base = select(MangaItem).options(load_only(
        MangaItem.id, MangaItem.file_path, MangaItem.content_hash, MangaItem.full_hash, MangaItem.duplicate_group,
        MangaItem.series_id, MangaItem.kind, MangaItem.volume_no, MangaItem.chapter_no, MangaItem.is_duplicate,
        MangaItem.is_corrupt, MangaItem.availability,
    )).where(MangaItem.missing.is_(False))
    if changed is None:
        items = list(db.scalars(base.execution_options(yield_per=300)))
    else:
        found = {}
        frontier = set(changed)
        visited = set()
        while frontier:
            keys = frontier - visited
            frontier = set()
            visited.update(keys)
            for batch in batched(keys, 100):
                slots, hashes, groups = (set(values) - {None} for values in zip(*batch))
                stmt = base.where(or_(
                    MangaItem.content_hash.in_(hashes), MangaItem.duplicate_group.in_(groups),
                    *(and_(MangaItem.series_id == sid, MangaItem.kind == kind, MangaItem.volume_no == volume,
                           MangaItem.chapter_no == chapter) for sid, kind, volume, chapter in slots),
                ))
                for item in db.scalars(stmt):
                    if item.id not in found:
                        found[item.id] = item
                        frontier.add(duplicate_keys(item))
        items = list(found.values())
    slots = defaultdict(list)
    candidates = defaultdict(list)
    confirmed = defaultdict(list)
    for item in items:
        if item.content_hash and not item.is_corrupt:
            candidates[item.content_hash].append(item)
        if item.series_id and (item.volume_no is not None or item.chapter_no is not None):
            slots[item.series_id, item.kind, item.volume_no, item.chapter_no].append(item)
    for index, bucket in enumerate(candidates.values()):
        if changed is None and index % 100 == 0:
            checkpoint(processed=index, total=len(candidates))
        if len(bucket) < 2:
            continue
        for item in bucket:
            try:
                if not item.full_hash or changed is None:
                    item.full_hash = compute_full_hash(Path(item.file_path))
                confirmed[item.full_hash].append(item)
            except OSError:
                item.full_hash = None
    if changed is None:
        checkpoint(processed=len(candidates), total=len(candidates))
    # 同卷与同内容可跨系列交叉，先取连通分量再决定展示原因。
    parent = {row.id: row.id for row in items}

    def root(key: int) -> int:
        """
        并查集路径压缩。
        """
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for bucket in (*slots.values(), *confirmed.values()):
        for other in bucket[1:]:
            parent[root(other.id)] = root(bucket[0].id)
    components = defaultdict(list)
    for item in items:
        components[root(item.id)].append(item)
    for group in components.values():
        key = None
        if len(group) > 1:
            hashes = {item.full_hash for item in group}
            if len(hashes) == 1 and None not in hashes:
                key = f"hash:{group[0].full_hash}"
            else:
                mixed = any(item.full_hash and len(confirmed[item.full_hash]) > 1 for item in group)
                key = f"{'mixed' if mixed else 'slot'}:{min(item.id for item in group)}"
        for item in group:
            item.is_duplicate = key is not None
            item.duplicate_group = key
    db.flush()
    return db.scalar(select(func.count()).select_from(MangaItem).where(
        MangaItem.missing.is_(False), MangaItem.is_duplicate.is_(True))) or 0


def recycle_missing(db: Session) -> int:
    """
    仅软删除经连续复核且父目录现在仍能正常列举的文件；重新发现时自动还原。
    """
    count = 0
    folders = {}
    for row in db.scalars(select(MangaItem).where(
        MangaItem.missing.is_(True), MangaItem.missing_scans >= 2,
        MangaItem.availability == "missing", MangaItem.removed_at.is_(None),
    )):
        path = Path(row.file_path)
        try:
            if path.parent not in folders:
                folders[path.parent] = set(path.parent.iterdir())
            if path not in folders[path.parent]:
                try:
                    path.lstat()
                except FileNotFoundError:
                    row.removed_at = time.time()
                    count += 1
                    continue
            row.availability = "pending_verify"
        except OSError:
            row.availability = "unreachable"
        row.missing = False
        row.missing_scans = 0
    return count
