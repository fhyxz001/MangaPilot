"""
漫画书架、条目与下载入库记录的 ORM 模型定义。
"""

from __future__ import annotations

import time
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, get_id_column


class MangaSeries(Base):
    """漫画系列主表，保存中日英别名、作者/社团、标签、连载状态与封面索引。"""

    id = get_id_column()
    title: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    title_zh: Mapped[Optional[str]] = mapped_column(String(512))
    title_ja: Mapped[Optional[str]] = mapped_column(String(512))
    title_en: Mapped[Optional[str]] = mapped_column(String(512))
    aliases: Mapped[Optional[list[str]]] = mapped_column(JSON, default=list)
    authors: Mapped[Optional[list[str]]] = mapped_column(JSON, default=list)
    circles: Mapped[Optional[list[str]]] = mapped_column(JSON, default=list)
    tags: Mapped[Optional[list[str]]] = mapped_column(JSON, default=list)
    # ongoing / completed / hiatus / cancelled / unknown
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown", index=True)
    # reading / completed / dropped
    reading_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="reading", server_default="reading", index=True
    )
    publisher: Mapped[Optional[str]] = mapped_column(String(256))
    year: Mapped[Optional[int]] = mapped_column(Integer)
    summary: Mapped[Optional[str]] = mapped_column(Text)
    rating: Mapped[Optional[float]] = mapped_column(Float)
    language: Mapped[Optional[str]] = mapped_column(String(32))
    cover_path: Mapped[Optional[str]] = mapped_column(String(512))
    folder_path: Mapped[Optional[str]] = mapped_column(String(1024), index=True)
    # bangumi / mangadex / anilist / comicinfo / manual
    metadata_source: Mapped[Optional[str]] = mapped_column(String(64))
    metadata_id: Mapped[Optional[str]] = mapped_column(String(128))
    metadata_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_scrape_at: Mapped[Optional[float]] = mapped_column(Float)
    scrape_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scrape_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    next_retry_at: Mapped[Optional[float]] = mapped_column(Float)
    scrape_error: Mapped[Optional[str]] = mapped_column(Text)
    metadata_updated_at: Mapped[Optional[float]] = mapped_column(Float)
    created_at: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)

    __table_args__ = (
        Index("ix_mangaseries_updated", "updated_at", "id"),
        Index("ix_mangaseries_metadata", "metadata_source", "metadata_id"),
    )


class MangaItem(Base):
    """漫画单卷/单话/图片文件夹记录，支持增量扫描、坏包和重复检测。"""

    id = get_id_column()
    series_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("mangaseries.id", ondelete="SET NULL"),
        index=True,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    # volume / chapter / oneshot / unknown
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="volume")
    volume_no: Mapped[Optional[float]] = mapped_column(Float)
    chapter_no: Mapped[Optional[float]] = mapped_column(Float)
    number_label: Mapped[Optional[str]] = mapped_column(String(64))
    file_path: Mapped[str] = mapped_column(String(2048), nullable=False, unique=True)
    file_name: Mapped[str] = mapped_column(String(512), nullable=False)
    # cbz / zip / rar / cbr / pdf / folder
    file_format: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    mtime_ns: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    content_hash: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cover_path: Mapped[Optional[str]] = mapped_column(String(512))
    is_corrupt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    corrupt_reason: Mapped[Optional[str]] = mapped_column(String(512))
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    duplicate_group: Mapped[Optional[str]] = mapped_column(String(256), index=True)
    has_comicinfo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    comicinfo_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    missing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    availability: Mapped[str] = mapped_column(String(24), nullable=False, default="available")
    missing_scans: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    removed_at: Mapped[Optional[float]] = mapped_column(Float)
    manual_binding: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_reason: Mapped[Optional[str]] = mapped_column(String(512))
    full_hash: Mapped[Optional[str]] = mapped_column(String(64))
    resolution: Mapped[Optional[str]] = mapped_column(String(32))
    translator: Mapped[Optional[str]] = mapped_column(String(256))
    last_scanned_at: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)
    created_at: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)

    __table_args__ = (
        Index("ix_mangaitem_updated", "missing", "updated_at", "id"),
        Index("ix_mangaitem_series_slot", "series_id", "kind", "volume_no", "chapter_no"),
    )


class MangaIngestRecord(Base):
    """下载完成整理入库记录，用于幂等去重与结果追踪。"""

    id = get_id_column()
    download_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    downloader: Mapped[Optional[str]] = mapped_column(String(128))
    torrent_name: Mapped[str] = mapped_column(String(512), nullable=False)
    source_path: Mapped[str] = mapped_column(String(2048), nullable=False)
    series_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    target_paths: Mapped[Optional[list[str]]] = mapped_column(JSON, default=list)
    # 每个源单元分别保存整理前后的完整指纹与最终路径，部分失败也可复用已发布目标。
    fingerprints: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, default=dict)
    stage: Mapped[Optional[str]] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    message: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)


class MangaHistory(Base):
    """
    系列操作历史。保留修改前快照，即使系列后来被合并也不级联删除。
    """

    id = get_id_column()
    series_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class MangaTask(Base):
    """
    本地持久化任务队列；仅保存可重放的业务参数，不保存认证信息。
    """

    id = get_id_column()
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), index=True, default="queued")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    progress: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time, onupdate=time.time)
