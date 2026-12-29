"""
宿主启动阶段构建的类型化运行时上下文。

订阅、工作流、分类、整理历史与用户认证运行时已随对应功能去除；
认证仅保留 Widget/MCP 密钥作用域工厂。
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Generator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from app.application.agent import AgentDataContext
from app.application.configuration import RuntimeConfiguration, RuntimeSettingsService
from app.application.messaging.chat import (
    AgentChatPersistenceService,
    AsyncAgentChatRepository,
    AsyncUnitOfWork,
)
from app.application.rules import RuleAnalysisPort
from app.application.security.mcpkey import McpKeyScopeFactory
from app.application.security.widget import WidgetScopeFactory
from app.application.site.contract import SiteRepository
from app.application.system import SystemService
from app.runtime.tasks import TaskRegistry

if TYPE_CHECKING:
    from app.application.messaging.message import MessageHelper, MessageQueueManager


class AgentChatRepositoryFactory(Protocol):
    """
    由请求会话构造 Agent 会话仓储的工厂端口。
    """

    def __call__(self, session: object) -> AsyncAgentChatRepository:
        """
        绑定请求会话并返回 Agent 会话仓储。

        :param session: 当前请求持有的数据库会话
        :return: 使用该会话读写聊天记录的仓储
        """
        ...


class AsyncUnitOfWorkFactory(Protocol):
    """
    由请求会话构造异步事务端口的工厂。
    """

    def __call__(self, session: object) -> AsyncUnitOfWork:
        """
        绑定请求会话并返回异步事务端口。

        :param session: 当前请求持有的数据库会话
        :return: 控制该会话提交和回滚的事务端口
        """
        ...


class AsyncSessionProvider(Protocol):
    """
    FastAPI 请求级异步会话提供器。
    """

    def __call__(self) -> AsyncGenerator[object, None]:
        """
        生成一个请求独占的异步数据库会话。

        :yields: 请求期间使用的异步会话，退出时由提供器释放
        """
        ...


class SyncSessionProvider(Protocol):
    """
    兼容 API Facade 使用的同步会话提供器。
    """

    def __call__(self) -> Generator[object, None, None]:
        """
        生成一个请求独占的同步数据库会话。

        :yields: 请求期间使用的同步会话，退出时由提供器释放
        """
        ...


class RepositoryFactory(Protocol):
    """
    由请求 Session 构造某一明确领域仓储的通用工厂。
    """

    def __call__(self, session: object) -> object:
        """
        绑定请求会话并返回领域仓储。

        :param session: 当前请求持有的数据库会话
        :return: 由调用点约定具体领域类型的仓储
        """
        ...


class StandaloneRepositoryFactory(Protocol):
    """
    构造自持有兼容事务边界的领域仓储。
    """

    def __call__(self) -> object:
        """
        返回无需请求 Session 的领域仓储。

        :return: 自行管理事务边界的兼容仓储
        """
        ...


class SyncUnitOfWorkFactory(Protocol):
    """
    由同步请求 Session 构造事务端口的工厂。
    """

    def __call__(self, session: object) -> object:
        """
        绑定请求会话并返回同步事务端口。

        :param session: 当前请求持有的同步数据库会话
        :return: 控制该会话提交和回滚的事务端口
        """
        ...


@dataclass(frozen=True, slots=True)
class AgentChatRuntime:
    """
    Agent 会话 API 可见的最小数据运行时。

    :param async_session: 请求级异步会话提供器
    :param repository: 将当前会话绑定为 Agent 聊天仓储的工厂
    :param transaction: 将当前会话绑定为异步事务端口的工厂
    :param persistence: Agent 聊天消息持久化服务
    """

    async_session: AsyncSessionProvider
    repository: AgentChatRepositoryFactory
    transaction: AsyncUnitOfWorkFactory
    persistence: AgentChatPersistenceService


@dataclass(frozen=True, slots=True)
class PersistenceRuntime:
    """
    全部 HTTP 业务领域共享的请求会话与事务工厂。

    :param sync_session: 请求级同步数据库会话提供器
    :param async_session: 请求级异步数据库会话提供器
    :param sync_transaction: 为当前同步会话提供提交和回滚能力的工厂
    :param async_transaction: 为当前异步会话提供提交和回滚能力的工厂
    """

    sync_session: SyncSessionProvider
    async_session: AsyncSessionProvider
    sync_transaction: SyncUnitOfWorkFactory
    async_transaction: AsyncUnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class AuthenticationRuntime:
    """
    认证去除后仅保留的 Widget/MCP 密钥作用域工厂。

    :param widget_scope: 创建小组件授权的独占短事务；为空时不提供该能力
    :param mcp_key_scope: 创建 MCP API 密钥授权的独占短事务；为空时不提供该能力
    """

    widget_scope: WidgetScopeFactory | None = None
    mcp_key_scope: McpKeyScopeFactory | None = None


@dataclass(frozen=True, slots=True)
class MessagingRuntime:
    """
    消息历史 API 的显式仓储工厂。

    :param repository: 按请求会话构造消息历史仓储的工厂
    :param helper: 负责消息查询及发送协调的应用门面
    :param queue: 拥有后台消息处理任务的队列管理器
    """

    repository: RepositoryFactory
    helper: MessageHelper
    queue: MessageQueueManager


@dataclass(frozen=True, slots=True)
class HistoryRuntime:
    """
    下载历史领域的数据工厂（整理历史已去除）。

    :param download_repository: 构造下载历史仓储的工厂
    """

    download_repository: RepositoryFactory


@dataclass(frozen=True, slots=True)
class SiteRuntime:
    """
    站点读写领域的显式仓储工厂。

    :param repository: 将当前请求会话绑定为站点仓储的工厂
    :param standalone: 供独立读写操作使用的站点仓储
    """

    repository: RepositoryFactory
    standalone: SiteRepository


@dataclass(frozen=True, slots=True)
class HostRuntime:
    """
    宿主组合根构建且在一个 FastAPI lifespan 内共享的运行时对象。

    :param agent_chat: 请求级 Agent 聊天持久化能力
    :param agent: Agent 数据访问与行为上下文
    :param persistence: 请求级数据库会话和事务工厂
    :param authentication: Widget/MCP 密钥作用域工厂
    :param messaging: 消息历史和队列能力
    :param history: 下载历史数据端口
    :param site: 站点数据端口
    :param system: 系统配置和状态服务
    :param configuration: 进程级配置快照
    :param settings: 可读写的系统设置服务
    :param tasks: 进程级后台任务登记器
    :param rule_analysis: 规则分析服务；为空时未装配
    """

    agent_chat: AgentChatRuntime
    agent: AgentDataContext
    persistence: PersistenceRuntime
    authentication: AuthenticationRuntime
    messaging: MessagingRuntime
    history: HistoryRuntime
    site: SiteRuntime
    system: SystemService
    configuration: RuntimeConfiguration
    settings: RuntimeSettingsService
    tasks: TaskRegistry
    rule_analysis: RuleAnalysisPort | None = None
