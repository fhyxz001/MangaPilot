"""
下载历史与 Dashboard 查询依赖。

整理历史、媒体服务器与订阅卡片依赖已随对应功能去除。
"""

from typing import cast

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.api.context import get_async_session, get_host_runtime, get_sync_session
from app.application.dashboard import DashboardQueryService
from app.application.history import (
    AsyncDownloadHistoryQueryRepository,
    DownloadHistoryMutationCommand,
    HistoryQueryService,
)
from app.application.history.mutation import (
    DownloadHistoryMutationRepository,
    HistoryUnitOfWork,
)
from app.startup.composition.context import HostRuntime


def get_dashboard_query_service(
    runtime: HostRuntime = Depends(get_host_runtime),
) -> DashboardQueryService:
    """
    组装 Dashboard 统计查询服务（媒体/整理统计已去除，恒为零值骨架）。

    :param runtime: 宿主运行时，保留入参兼容
    :return: Dashboard 查询服务
    """
    return DashboardQueryService()


def get_download_history_mutation_command(
    db: Session = Depends(get_sync_session),
    runtime: HostRuntime = Depends(get_host_runtime),
) -> DownloadHistoryMutationCommand:
    """
    组装下载历史删除用例及其请求级事务。

    :param db: 请求同步会话
    :param runtime: 宿主运行时
    :return: 下载历史删除命令
    """
    return DownloadHistoryMutationCommand(
        repository=cast(
            DownloadHistoryMutationRepository,
            runtime.history.download_repository(db),
        ),
        unit_of_work=cast(
            HistoryUnitOfWork, runtime.persistence.sync_transaction(db)
        ),
    )


def get_history_query_service(
    db: AsyncSession = Depends(get_async_session),
    runtime: HostRuntime = Depends(get_host_runtime),
) -> HistoryQueryService:
    """
    组装下载历史列表和详情异步查询服务。

    :param db: 请求异步会话
    :param runtime: 宿主运行时
    :return: 下载历史查询服务
    """
    return HistoryQueryService(
        download_repository=cast(
            AsyncDownloadHistoryQueryRepository,
            runtime.history.download_repository(db),
        ),
    )
