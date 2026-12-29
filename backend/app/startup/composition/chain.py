"""
Chain 无参兼容入口与跨层依赖的宿主组合根。

插件、订阅、整理、媒体服务器、分类、壁纸与共享识别端口已随对应功能去除。
"""

from functools import partial
from typing import Any, Callable, cast

from app.application.chain.context import (
    ChainRuntimeContext,
    configure_chain_runtime_context_provider,
)
from app.application.configuration import ChainRuntimeConfig
from app.application.directory import (
    configure_directory_classification_resolver,
    reset_directory_classification_resolver,
)
from app.application.image import (
    configure_wallpaper_providers,
    reset_wallpaper_providers,
)
from app.application.module import ModuleRuntime, configure_module_runtime
from app.application.security.admin import DefaultAdminRepository
from app.application.system import SystemService
from app.db.adapters.chain import TransactionalChainDurableEventWriter
from app.db.adapters.download import (
    TransactionalDownloadFailureRepository,
    TransactionalDownloadPendingRepository,
)
from app.db.oper.message import MessageOper
from app.db.oper.systemconfig import SystemConfigOper
from app.db.session import SessionFactory, async_session_scope
from app.runtime.cache import AsyncFileCache, FileCache
from app.runtime.events import EventManager
from app.runtime.extensions.module.dispatcher import ModuleInvocationDispatcher
from app.runtime.extensions.module.manager import ModuleManager
from app.runtime.stop import runtime_stop_state
from app.startup.composition.runtime import (
    RuntimeDependencies,
    rule_group_mutation_scope,
    site_reference_mutation_scope,
)

_event_manager_factory: Callable[[], EventManager] = EventManager


def build_chain_runtime_context(
    *,
    dependencies: RuntimeDependencies,
    system_config: SystemConfigOper,
    configuration: Callable[[], ChainRuntimeConfig],
    system_service: SystemService,
    classification_service: Any = None,
) -> ChainRuntimeContext:
    """
    创建 Chain 无参兼容入口共享的运行时对象与数据端口。

    :param dependencies: 共享运行时依赖
    :param system_config: 系统配置持久化访问对象
    :param configuration: Chain 配置快照提供器
    :param system_service: 系统操作应用服务
    :param classification_service: 已去除的分类服务，忽略
    :return: Chain 运行上下文
    """
    return ChainRuntimeContext(
        module_manager=ModuleManager(),
        event_manager=_event_manager_factory(),
        message_oper=MessageOper(),
        message_helper=dependencies.message_helper,
        file_cache=FileCache(),
        async_file_cache=AsyncFileCache(),
        message_queue=dependencies.message_queue,
        module_dispatcher_factory=ModuleInvocationDispatcher,
        site_repository=dependencies.site,
        rule_group_mutation_scope=partial(
            rule_group_mutation_scope,
            system_config.publish_many,
            dependencies.rule_analysis,
        ),
        site_reference_mutation_scope=partial(
            site_reference_mutation_scope,
            system_config.publish_many,
        ),
        download_history_repository=dependencies.download_history,
        download_failure_repository=TransactionalDownloadFailureRepository(SessionFactory, async_session_scope),
        download_pending_repository=TransactionalDownloadPendingRepository(SessionFactory),
        user_repository=DefaultAdminRepository(),
        configuration=configuration(),
        configuration_provider=configuration,
        durable_event_writer=TransactionalChainDurableEventWriter(SessionFactory),
        stop_state=runtime_stop_state,
        system_service=system_service,
    )


def configure_wallpaper_services() -> None:
    """
    壁纸来源（TMDB/媒体服务器）已去除，注入空提供器。
    """
    configure_wallpaper_providers(
        tmdb_wallpaper=lambda: None,
        tmdb_wallpapers=lambda count: [],
        mediaserver_wallpaper=lambda: None,
        mediaserver_wallpapers=lambda count: [],
    )


def configure_directory_classification_service(runtime: Any = None) -> None:
    """
    目录分类解析已随分类功能去除，注入空解析器。

    :param runtime: 已去除的分类运行时，忽略
    """
    configure_directory_classification_resolver(None)


def configure_chain_runtime_context(
    *,
    dependencies: RuntimeDependencies,
    system_config: SystemConfigOper,
    configuration: Callable[[], ChainRuntimeConfig],
    system_service: SystemService,
    classification_service: Any = None,
) -> None:
    """
    登记按需构造的 Chain 上下文，保持无参 Chain 的兼容合同。

    :param dependencies: 共享运行时依赖
    :param system_config: 系统配置持久化访问对象
    :param configuration: Chain 配置快照提供器
    :param system_service: 系统操作应用服务
    :param classification_service: 已去除的分类服务，忽略
    """
    from app.adapters.system.readonlystorage import configure_storage_reader
    from app.application.storage import StorageHelper
    from app.chain.storage import StorageChain

    configure_chain_runtime_context_provider(
        lambda: build_chain_runtime_context(
            dependencies=dependencies,
            system_config=system_config,
            configuration=configuration,
            system_service=system_service,
        )
    )
    configure_storage_reader(StorageChain, StorageHelper.get_storagies)


def configure_module_runtime_provider() -> None:
    """
    在组合层登记惰性宿主模块运行时，不在此阶段实例化具体模块管理器。
    """
    getter = getattr(ModuleManager, "get_existing_instance", None)
    configure_module_runtime(
        lambda: cast(ModuleRuntime, ModuleManager()),
        existing=lambda: cast(ModuleRuntime | None, getter() if callable(getter) else None),
    )


def reset_chain_services() -> None:
    """
    按发布逆序撤销 Chain 无参上下文和壁纸来源。
    """
    from app.adapters.system.readonlystorage import configure_storage_reader

    configure_storage_reader(None, None)
    configure_chain_runtime_context_provider(None)
    reset_directory_classification_resolver()
    reset_wallpaper_providers()


def configure_chain_port_composition() -> None:
    """
    Chain 技术端口（共享识别/订阅分享/整理文件系统）已去除，无操作。
    """


def reset_chain_port_composition() -> None:
    """
    Chain 技术端口已去除，无操作。
    """
