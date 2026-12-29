"""
下载历史删除命令及其事务端口。

整理历史相关命令已随媒体整理去除。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class HistoryMutationResult:
    """
    描述历史记录维护操作是否成功及兼容提示。

    :param success: 历史维护操作是否成功
    :param message: 操作结果的可读说明，默认空字符串
    """

    success: bool
    message: str = ""


class DownloadHistoryMutationRepository(Protocol):
    """
    下载历史删除用例需要的最小持久化端口。

    只暂存删除，由调用方通过工作单元提交或回滚。
    """

    def stage_delete_history(self, history_id: int) -> None:
        """
        暂存下载历史删除。

        :param history_id: 目标历史记录的数据库主键
        """
        ...



class DownloadFileMutationRepository(Protocol):
    """
    整理历史删除时关联下载文件状态更新端口。

    只暂存文件删除标记，由历史用例统一提交，不删除真实文件。
    """

    def stage_delete_file_by_fullpath(self, fullpath: str) -> None:
        """
        暂存下载文件删除状态。

        :param fullpath: 下载文件的完整路径
        """
        ...


class HistoryUnitOfWork(Protocol):
    """
    同步历史维护用例使用的事务端口。
    """

    def commit(self) -> None:
        """
        提交当前事务。
        """
        ...

    def rollback(self) -> None:
        """
        回滚当前事务。
        """
        ...


class DownloadHistoryMutationCommand:
    """
    统一提交下载历史删除，避免 API 直接持有数据库事务。
    """

    def __init__(
        self,
        *,
        repository: DownloadHistoryMutationRepository,
        unit_of_work: HistoryUnitOfWork,
    ) -> None:
        """
        保存下载历史持久化和事务端口。
        """
        self._repository = repository
        self._unit_of_work = unit_of_work

    def delete(self, history_id: int) -> HistoryMutationResult:
        """
        暂存并提交单条下载历史删除。
        """
        self._repository.stage_delete_history(history_id)
        self._commit()
        return HistoryMutationResult(True)

    def _commit(self) -> None:
        """
        提交事务，失败时回滚。
        """
        try:
            self._unit_of_work.commit()
        except Exception:
            self._unit_of_work.rollback()
            raise


