"""
宿主运行时、领域投影与共享依赖的唯一组合根。

订阅、工作流、分类、整理与认证运行时已随对应功能去除；
规则组变更的订阅引用重写改为空桩（无订阅记录）。
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, Callable, cast

from app.api.data import (
    ApiDataPorts,
    configure_api_data_runtime,
    reset_api_data_runtime,
)
from app.application.history import DownloadHistoryRepository
from app.application.site.contract import SiteRepository
from app.application.site.health import (
    SiteHealthService,
    configure_site_health_service,
    reset_site_health_service,
)
from app.application.site.query import (
    SiteQueryService,
    configure_site_query_service,
    reset_site_query_service,
)
from app.runtime.tasks import TaskRegistry
from app.schemas.common import JsonData
from app.schemas.types import SystemConfigKey
from app.startup.composition.context import (
    AgentChatRuntime,
    AuthenticationRuntime,
    HistoryRuntime,
    HostRuntime,
    MessagingRuntime,
    PersistenceRuntime,
    RepositoryFactory,
    SiteRuntime,
)

if TYPE_CHECKING:
    from app.application.filtering import RuleAnalysisService
    from app.application.messaging.message import MessageHelper, MessageQueueManager
    from app.startup.composition.agent import AgentComposition
    from app.startup.composition.configuration import ConfigurationComposition
    from app.startup.composition.database import DatabaseComposition
    from app.startup.composition.security import SecurityComposition

_reference_mutation_lock = threading.Lock()
SystemConfigPublisher = Callable[[Mapping[SystemConfigKey, JsonData]], None]


class _EmptySubscriptionReferencePort:
    """
    订阅已去除后的规则引用重写空端口：无记录、无写入。
    """

    def list_for_reference_rewrite(self) -> list:
        """
        返回空订阅列表。

        :return: 空列表
        """
        return []

    async def async_list_for_reference_rewrite(self) -> list:
        """
        返回空订阅列表。

        :return: 空列表
        """
        return []

    def stage_update(self, *args: Any, **kwargs: Any) -> None:
        """
        无订阅可更新，无操作。

        :param args: 忽略
        :param kwargs: 忽略
        """

    async def async_stage_update(self, *args: Any, **kwargs: Any) -> None:
        """
        无订阅可更新，无操作。

        :param args: 忽略
        :param kwargs: 忽略
        """


@contextmanager
def rule_group_mutation_scope(
    publish: SystemConfigPublisher,
    analysis: Any = None,
) -> Iterator[Any]:
    """
    串行构造共享同步 Session 的规则定义原子服务（订阅引用为空桩）。

    :param publish: 系统配置快照发布器
    :param analysis: 规则分析服务；为空时新建
    :yields: 同步规则组变更服务
    """
    from app.application.rules import SyncRuleGroupMutationService
    from app.db.adapters.configuration import SessionSystemConfigurationRepository
    from app.db.session import SessionFactory
    from app.db.uow import SqlAlchemyUnitOfWork

    _reference_mutation_lock.acquire()
    session = SessionFactory()
    try:
        if analysis is None:
            from app.application.filtering import RuleAnalysisService

            analysis = RuleAnalysisService()
        yield SyncRuleGroupMutationService(
            configuration=SessionSystemConfigurationRepository(session),
            subscriptions=_EmptySubscriptionReferencePort(),
            unit_of_work=SqlAlchemyUnitOfWork(session),
            publish=publish,
            analysis=analysis,
        )
    finally:
        session.close()
        _reference_mutation_lock.release()


@asynccontextmanager
async def async_rule_group_mutation_scope(
    publish: SystemConfigPublisher,
    analysis: Any = None,
) -> AsyncIterator[Any]:
    """
    构造共享 AsyncSession 的规则原子服务（订阅引用为空桩）。

    :param publish: 系统配置快照发布器
    :param analysis: 规则分析服务；为空时新建
    :yields: 异步规则组变更服务
    """
    from app.application.rules import AsyncRuleGroupMutationService
    from app.db.adapters.configuration import SessionSystemConfigurationRepository
    from app.db.session import async_session_scope
    from app.db.uow import SqlAlchemyAsyncUnitOfWork
    from app.runtime.tasks import get_task_registry

    lock = _reference_mutation_lock
    acquisition = get_task_registry().create(
        asyncio.to_thread(lock.acquire), owner="rule.reference-lock", cancel_on_shutdown=False,
    )
    try:
        await asyncio.shield(acquisition)
    except asyncio.CancelledError:
        acquisition.add_done_callback(lambda result: lock.release() if result.result() else None)
        raise
    try:
        async with async_session_scope() as session:
            if analysis is None:
                from app.application.filtering import RuleAnalysisService

                analysis = RuleAnalysisService()

            async def publish_async(
                values: Mapping[SystemConfigKey, JsonData],
            ) -> None:
                """
                适配同步快照发布器到异步命令提交后合同。

                :param values: 待发布的配置快照
                """
                publish(values)

            yield AsyncRuleGroupMutationService(
                configuration=SessionSystemConfigurationRepository(session),
                subscriptions=_EmptySubscriptionReferencePort(),
                unit_of_work=SqlAlchemyAsyncUnitOfWork(session),
                publish=publish_async,
                analysis=analysis,
            )
    finally:
        lock.release()


@contextmanager
def site_reference_mutation_scope(
    publish: SystemConfigPublisher,
) -> Iterator[Any]:
    """
    构造共享同步 Session 的站点引用原子服务（订阅引用为空桩）。

    :param publish: 系统配置快照发布器
    :yields: 同步站点引用变更服务
    """
    from app.application.site.mutation import SyncSiteReferenceMutationService
    from app.db.adapters.configuration import SessionSystemConfigurationRepository
    from app.db.session import SessionFactory
    from app.db.uow import SqlAlchemyUnitOfWork

    _reference_mutation_lock.acquire()
    session = SessionFactory()
    try:
        yield SyncSiteReferenceMutationService(
            configuration=SessionSystemConfigurationRepository(session),
            subscriptions=_EmptySubscriptionReferencePort(),
            unit_of_work=SqlAlchemyUnitOfWork(session),
            publish=publish,
        )
    finally:
        session.close()
        _reference_mutation_lock.release()


def _new_rule_analysis_service() -> "RuleAnalysisService":
    """
    在组合时注入独立的进程内有界缓存，不向外部缓存写入规则证据。

    :return: 规则分析服务
    """
    from app.application.filtering import RuleAnalysisService
    from app.runtime.cache import Cache, CacheProxy

    return RuleAnalysisService(CacheProxy(Cache(cache_type="lru", maxsize=128, local_only=True), "rule-draft-analysis"))


@dataclass(frozen=True, slots=True)
class RuntimeDependencies:
    """
    保存 HostRuntime、Agent 与 Chain 复用的同一批有状态依赖。

    :param download_history: 下载历史的持久化查询与写入端口
    :param site: 站点数据仓储
    :param message_helper: 封装消息提交和状态查询的应用门面
    :param message_queue: 进程级消息队列管理对象
    :param rule_analysis: 供全部宿主写入口共用的有界规则分析服务
    """

    download_history: DownloadHistoryRepository
    site: SiteRepository
    message_helper: MessageHelper
    message_queue: MessageQueueManager
    rule_analysis: RuleAnalysisService = field(default_factory=_new_rule_analysis_service)


@dataclass(frozen=True, slots=True)
class RuntimeInputs:
    """
    描述构造 HostRuntime 所需的已完成组合输入。

    :param configuration: 配置组合结果
    :param database: 数据库组合结果（保留兼容入参）
    :param agent: Agent 数据端口及执行服务组合结果
    :param authentication: Widget/MCP 密钥作用域组合结果
    :param dependencies: 各应用领域已注入的仓储和消息服务
    :param tasks: 当前进程的后台任务登记器
    """

    configuration: ConfigurationComposition
    database: DatabaseComposition
    agent: AgentComposition
    authentication: SecurityComposition
    dependencies: RuntimeDependencies
    tasks: TaskRegistry


@dataclass(frozen=True, slots=True)
class RuntimeComposition:
    """
    保存宿主运行时及其兼容与应用服务投影。

    :param runtime: 一个 FastAPI lifespan 内共享的宿主运行时
    :param dependencies: 组合过程中保留的领域数据端口
    :param api_data: 供 API 依赖读取的应用数据端口集合
    :param site_query: 站点目录查询服务
    :param site_health: 站点连通性与健康状态服务
    """

    runtime: HostRuntime
    dependencies: RuntimeDependencies
    api_data: ApiDataPorts
    site_query: SiteQueryService
    site_health: SiteHealthService


def compose_runtime_dependencies() -> RuntimeDependencies:
    """
    构造一个 lifespan 内由 Agent、Chain 与 HostRuntime 共享的依赖。

    :return: 共享运行时依赖
    """
    from app.application.messaging.message import MessageHelper, MessageQueueManager
    from app.db.adapters.history.download import TransactionalDownloadHistoryRepository
    from app.db.adapters.site import TransactionalSiteRepository
    from app.db.session import SessionFactory, async_session_scope

    message_helper_factory: Callable[[], MessageHelper] = MessageHelper
    return RuntimeDependencies(
        download_history=TransactionalDownloadHistoryRepository(
            sync_session=SessionFactory,
            async_session=async_session_scope,
        ),
        site=TransactionalSiteRepository(
            sync_session=SessionFactory,
            async_session=async_session_scope,
        ),
        message_helper=message_helper_factory(),
        message_queue=MessageQueueManager(auto_start=False),
    )


def compose_runtime(inputs: RuntimeInputs) -> RuntimeComposition:
    """
    从同一批组合输入构造 HostRuntime 及旧 API 数据投影。

    :param inputs: 已完成组合输入
    :return: 运行时组合结果
    """
    from app.db.adapters.history.download import SessionDownloadHistoryRepository
    from app.db.adapters.site import SessionSiteRepository
    from app.db.oper.message import MessageOper
    from app.db.session import get_async_db, get_db
    from app.db.uow import SqlAlchemyAsyncUnitOfWork, SqlAlchemyUnitOfWork
    from app.startup.composition.system import compose_system_service

    dependencies = inputs.dependencies
    configuration = inputs.configuration
    authentication = AuthenticationRuntime(
        widget_scope=inputs.authentication.widget_scope,
        mcp_key_scope=inputs.authentication.mcp_key_scope,
    )
    async_rule_scope = partial(
        async_rule_group_mutation_scope,
        configuration.system_config.publish_many,
        dependencies.rule_analysis,
    )
    host_runtime = HostRuntime(
        agent_chat=AgentChatRuntime(
            async_session=get_async_db,
            repository=inputs.agent.chat_repository,
            transaction=SqlAlchemyAsyncUnitOfWork,
            persistence=inputs.agent.persistence,
        ),
        agent=inputs.agent.data,
        persistence=PersistenceRuntime(
            sync_session=get_db,
            async_session=get_async_db,
            sync_transaction=SqlAlchemyUnitOfWork,
            async_transaction=SqlAlchemyAsyncUnitOfWork,
        ),
        authentication=authentication,
        messaging=MessagingRuntime(
            repository=cast(RepositoryFactory, MessageOper),
            helper=dependencies.message_helper,
            queue=dependencies.message_queue,
        ),
        history=HistoryRuntime(
            download_repository=SessionDownloadHistoryRepository,
        ),
        site=SiteRuntime(
            repository=SessionSiteRepository,
            standalone=dependencies.site,
        ),
        system=compose_system_service(
            settings=configuration.settings,
            system_config=configuration.system_service,
            rule_group_mutation=async_rule_scope,
        ),
        configuration=configuration.runtime,
        settings=configuration.settings,
        tasks=inputs.tasks,
        rule_analysis=dependencies.rule_analysis,
    )
    api_data = ApiDataPorts(
        sync_session=host_runtime.persistence.sync_session,
        async_session=host_runtime.persistence.async_session,
        repositories={
            "download_history": host_runtime.history.download_repository,
            "message": host_runtime.messaging.repository,
            "site": host_runtime.site.repository,
        },
        standalone={
            "system_config": lambda: configuration.system_config,
        },
        unit_of_work={
            "async": host_runtime.persistence.async_transaction,
            "sync": host_runtime.persistence.sync_transaction,
        },
    )
    return RuntimeComposition(
        runtime=host_runtime,
        dependencies=dependencies,
        api_data=api_data,
        site_query=SiteQueryService(repository=dependencies.site),
        site_health=SiteHealthService(repository=dependencies.site),
    )


def publish_runtime(composition: RuntimeComposition) -> None:
    """
    发布 HostRuntime 派生的兼容端口与共享领域服务。

    :param composition: 运行时组合结果
    """
    configure_api_data_runtime(composition.api_data)
    configure_site_query_service(composition.site_query)
    configure_site_health_service(composition.site_health)


def reset_runtime() -> None:
    """
    撤销当前 lifespan 由运行时组合根发布的全部投影。
    """
    reset_site_health_service()
    reset_site_query_service()
    reset_api_data_runtime()
