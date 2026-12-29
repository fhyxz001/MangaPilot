"""
Chain 兼容门面所需运行时依赖的显式上下文。

插件、订阅、整理、媒体服务器、分类与音乐仓储已随对应功能去除；
插件管理器改为空桩，dispatcher 的插件分支恒返回空。
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from app.application.chain.events import ChainDurableEventWriter
from app.application.configuration import ChainRuntimeConfig
from app.runtime.stop import StopState, runtime_stop_state

if TYPE_CHECKING:
    from app.application.download.failures import DownloadFailureRepository
    from app.application.download.pending import DownloadPendingRepository
    from app.application.history import DownloadHistoryRepository
    from app.application.messaging.message import MessageHelper, MessageQueueManager
    from app.application.rules import SyncRuleGroupMutationService
    from app.application.security.admin import DefaultAdminRepository
    from app.application.site.contract import SiteRepository
    from app.application.site.mutation import SyncSiteReferenceMutationService
    from app.application.system import SystemService

ModuleDispatcherFactory = Callable[..., Any]
ChainRuntimeContextProvider = Callable[[], "ChainRuntimeContext"]


class EmptyPluginManager:
    """
    插件管理器空桩：无插件、无命令、无模块。

    dispatcher 以 ``get_plugin_modules`` 查询插件模块，恒返回空列表，
    因此 ``execute_plugin_modules`` 恒返回空结果。
    """

    def get_plugin_modules(self, method: str) -> list:
        """
        无插件模块。

        :param method: 方法名，忽略
        :return: 空列表
        """
        return []

    def get_plugin_commands(self) -> list:
        """
        无插件命令。

        :return: 空列表
        """
        return []

    def get_running_plugin_ids(self) -> list:
        """
        无运行中插件。

        :return: 空列表
        """
        return []

    def get_plugin_apis(self, plugin_id: str) -> list:
        """
        无插件 API。

        :param plugin_id: 插件 ID，忽略
        :return: 空列表
        """
        return []


@dataclass(frozen=True, slots=True)
class ChainRuntimeContext:
    """
    集中声明 Chain 调度、事件、消息和缓存所需的最小运行时对象。

    :param module_manager: 宿主模块发现与运行状态管理器
    :param event_manager: 进程内事件发布和处理管理器
    :param message_oper: 消息历史持久化操作入口
    :param message_helper: 消息渲染和发送应用服务
    :param file_cache: 链层同步文件缓存入口
    :param async_file_cache: 链层异步文件缓存入口
    :param message_queue: 管理通知排队和投递的消息队列
    :param module_dispatcher_factory: 构造按方法名分发模块调用的调度器工厂
    :param site_repository: 站点配置、用户数据及健康统计仓储
    :param rule_group_mutation_scope: 创建规则组同步修改事务的作用域
    :param site_reference_mutation_scope: 创建站点引用同步清理事务的作用域
    :param download_history_repository: 下载历史和关联文件的仓储
    :param download_failure_repository: 下载失败冷却状态仓储
    :param user_repository: 默认管理员仓储桩
    :param plugin_manager: 插件管理器空桩
    :param durable_event_writer: 业务记录与事件投递意图原子写入端口；None 表示未装配
    :param configuration: 未提供动态读取器时使用的配置快照
    :param configuration_provider: 按调用读取最新配置的函数；None 使用静态快照
    :param stop_state: 查询进程停止请求的状态对象
    :param system_service: 系统操作应用服务；None 表示未装配
    :param download_pending_repository: 下载已受理待确认状态仓储；None 表示未装配
    """

    module_manager: Any
    event_manager: Any
    message_oper: Any
    message_helper: MessageHelper
    file_cache: Any
    async_file_cache: Any
    message_queue: MessageQueueManager
    module_dispatcher_factory: ModuleDispatcherFactory
    site_repository: SiteRepository
    rule_group_mutation_scope: Callable[
        [], AbstractContextManager[SyncRuleGroupMutationService]
    ]
    site_reference_mutation_scope: Callable[
        [], AbstractContextManager[SyncSiteReferenceMutationService]
    ]
    download_history_repository: DownloadHistoryRepository
    download_failure_repository: DownloadFailureRepository
    user_repository: DefaultAdminRepository
    plugin_manager: Any = field(default_factory=EmptyPluginManager)
    durable_event_writer: Optional[ChainDurableEventWriter] = None
    configuration: ChainRuntimeConfig = field(
        default_factory=lambda: ChainRuntimeConfig(media_extensions=())
    )
    configuration_provider: Optional[Callable[[], ChainRuntimeConfig]] = None
    stop_state: StopState = field(default_factory=lambda: runtime_stop_state)
    system_service: Optional[SystemService] = None
    download_pending_repository: Optional[DownloadPendingRepository] = None


def _unconfigured_chain_runtime_context() -> ChainRuntimeContext:
    """
    拒绝在组合根装配前隐式抓取全局管理器。

    :raises RuntimeError: 上下文尚未配置
    """
    raise RuntimeError("Chain 运行上下文尚未由启动组合根配置")


_context_provider: ChainRuntimeContextProvider = _unconfigured_chain_runtime_context


def configure_chain_runtime_context_provider(
    provider: Optional[ChainRuntimeContextProvider],
) -> None:
    """
    由组合根替换 Chain 上下文来源；传入空值恢复未配置状态。

    :param provider: 上下文提供器；None 恢复未配置状态
    """
    global _context_provider
    _context_provider = provider or _unconfigured_chain_runtime_context


def get_chain_runtime_context() -> ChainRuntimeContext:
    """
    返回当前组合根提供的 Chain 运行上下文。

    :return: Chain 运行上下文
    """
    return _context_provider()
