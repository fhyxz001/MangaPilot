"""
插件只读数据查询的持久化端口适配器。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.application.query import QueryRows
from app.db.oper.downloadhistory import DownloadHistoryOper
from app.schemas.query import (
    DownloadHistoryFilter,
    DownloadHistorySnapshot,
    QueryPageRequest,
)

_SnapshotT = TypeVar("_SnapshotT", bound=BaseModel)


class SqlAlchemyDataQueryAdapter:
    """
    以短生命周期 Session 和显式 Oper 实现统一查询端口。

    Oper 拥有表级筛选、排序和分页语义；适配器只管理一次操作使用的 Session，
    并在 Session 关闭前把持久化记录冻结为稳定 Pydantic 快照。
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        """
        保存由启动组合根提供的同步 Session 工厂。
        """
        self._session_factory = session_factory

    @staticmethod
    def _rows(
        snapshot_type: type[_SnapshotT],
        records: Sequence[object],
        total: int,
    ) -> QueryRows[_SnapshotT]:
        """
        在会话有效期内投影一页记录，并保护非负总数合同。
        """
        return QueryRows(
            items=[snapshot_type.model_validate(record) for record in records],
            total=max(int(total), 0),
        )

    @staticmethod
    def _item(
        snapshot_type: type[_SnapshotT],
        record: object | None,
    ) -> _SnapshotT | None:
        """
        把单条持久化记录投影为稳定快照。
        """
        return snapshot_type.model_validate(record) if record is not None else None





    def list_download_history(
        self,
        *,
        filters: DownloadHistoryFilter,
        page: QueryPageRequest,
    ) -> QueryRows[DownloadHistorySnapshot]:
        """
        通过下载历史 Oper 读取并冻结一页下载记录。
        """
        with self._session_factory() as session:
            records, total = DownloadHistoryOper(session).query(filters, page)
            return self._rows(DownloadHistorySnapshot, records, total)

    def get_download_history(
        self,
        history_id: int,
    ) -> DownloadHistorySnapshot | None:
        """
        通过下载历史 Oper 按 ID 读取并冻结下载记录。
        """
        with self._session_factory() as session:
            record = DownloadHistoryOper(session).get_by_id(history_id)
            return self._item(DownloadHistorySnapshot, record)




__all__ = ["SqlAlchemyDataQueryAdapter"]
