"""
数据库治理能力的宿主组合根。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.adapters.system.backup.database import (
    PostgreSQLBackupBackend,
    SQLiteBackupBackend,
    compact_sqlite_database,
)
from app.adapters.system.backup.files import BackupFiles
from app.application.backup import (
    BackupPolicy,
    DatabaseBackupBackend,
    DatabaseBackupService,
)
from app.application.database import (
    DatabaseGovernance,
    DatabaseHealthService,
    configure_database_governance,
    reset_database_governance,
)
from app.application.maintenance import (
    DataCleanupService,
    read_cleanup_policy,
)
from app.application.query import (
    DataQueryService,
    configure_data_query_service,
    reset_data_query_service,
)
from app.db.adapters.query import SqlAlchemyDataQueryAdapter
from app.db.adapters.transaction import TransactionalWriteRunner
from app.db.engine import get_engine
from app.db.health import probe_database
from app.db.maintenance import DatabaseCleanupRepository
from app.db.oper.systemconfig import SystemConfigOper
from app.db.session import (
    SessionFactory,
    async_session_scope,
)
from app.db.uow import (
    configure_transaction_runners,
    reset_transaction_runners,
)
from app.db.worker import DatabaseWorker
from app.runtime.log import logger
from app.runtime.settings import get_runtime_setting


@dataclass(frozen=True, slots=True)
class DatabaseRuntime:
    """
    保存数据库 worker 与兼容写入口共享的事务执行器。

    :param worker: 在专属线程执行同步数据库短事务的进程级 worker
    :param transaction: 提供单次独占会话的写事务执行器
    """

    worker: DatabaseWorker
    transaction: TransactionalWriteRunner


@dataclass(frozen=True, slots=True)
class DatabaseComposition:
    """
    保存初始化器后续装配所需的数据库查询能力。

    :param data_query: 已配置数据库访问端口的数据查询服务
    """

    data_query: DataQueryService


_database_runtime: DatabaseRuntime | None = None
_database_runtime_starting = False


async def start_database_runtime() -> DatabaseRuntime:
    """
    启动进程唯一数据库 worker，并登记兼容写事务 runner。
    """
    global _database_runtime, _database_runtime_starting
    if _database_runtime is not None or _database_runtime_starting:
        raise RuntimeError("数据库 runtime 已由当前进程持有")
    _database_runtime_starting = True
    try:
        transaction = TransactionalWriteRunner(
            sync_session=SessionFactory,
            async_session=async_session_scope,
        )
        worker = DatabaseWorker()
        await worker.start()
        configure_transaction_runners(
            sync=transaction.sync,
            async_=transaction.async_,
        )
        runtime = DatabaseRuntime(worker=worker, transaction=transaction)
        _database_runtime = runtime
        return runtime
    finally:
        _database_runtime_starting = False


async def stop_database_runtime() -> None:
    """
    关闭数据库 worker；失败时保留 owner 供诊断和重试。
    """
    global _database_runtime
    runtime = _database_runtime
    if runtime is not None:
        await runtime.worker.shutdown()
        _database_runtime = None


def database_runtime_active() -> bool:
    """
    返回数据库 worker 是否仍由当前进程持有。
    """
    return _database_runtime is not None




def compose_database_services(
    *,
    runtime: DatabaseRuntime,
    system_config: SystemConfigOper,
) -> DatabaseComposition:
    """
    组合下载历史查询所需实现。

    :param runtime: 数据库运行时
    :param system_config: 系统配置访问对象，保留入参兼容
    :return: 数据库组合结果
    """
    data_query_adapter = SqlAlchemyDataQueryAdapter(SessionFactory)
    data_query = DataQueryService(
        histories=data_query_adapter,
        async_executor=runtime.worker,
    )
    return DatabaseComposition(data_query=data_query)


def publish_database_services(composition: DatabaseComposition) -> None:
    """
    一次性发布当前 lifespan 的查询服务。

    :param composition: 数据库组合结果
    """
    configure_data_query_service(composition.data_query)






def reset_database_services() -> None:
    """
    撤销当前 lifespan 发布的全部数据库派生服务。
    """
    reset_database_governance()
    reset_transaction_runners()
    reset_data_query_service()


def compact_database() -> tuple[int, int]:
    """
    从当前配置解析主库并离线压缩，避免初始化在线引擎和改变日志模式。

    :return: 压缩前和压缩后的 SQLite 数据库字节数
    """
    if get_runtime_setting("DB_TYPE").lower() != "sqlite":
        raise ValueError("数据库离线压缩仅支持 SQLite")
    database: Path = get_runtime_setting("DB_SQLITE_PATH")
    return compact_sqlite_database(database)


def build_database_governance() -> DatabaseGovernance:
    """
    以缓存同步引擎为事实源构造一个完整数据库治理门面。
    """
    engine = get_engine()
    dialect = engine.dialect.name
    backup_backend: DatabaseBackupBackend
    if dialect == "sqlite":
        backup_backend = SQLiteBackupBackend(engine)
    elif dialect == "postgresql":
        backup_backend = PostgreSQLBackupBackend(engine)
    else:
        raise RuntimeError(f"不支持的数据库类型：{dialect}")

    def backup_plugin_databases() -> None:
        """
        插件已去除，无插件数据库需要备份。
        """

    return DatabaseGovernance(
        health=DatabaseHealthService(probe_database),
        cleanup=DataCleanupService(
            repository=DatabaseCleanupRepository(session_factory=SessionFactory),
            policy_reader=read_cleanup_policy,
        ),
        backup=DatabaseBackupService(
            backend=backup_backend,
            artifact_store_factory=BackupFiles,
            policy_reader=read_backup_policy,
        ),
        plugin_backup=backup_plugin_databases,
    )


def configure_database() -> None:
    """
    构造并登记宿主进程唯一的数据库治理门面。
    """
    configure_database_governance(build_database_governance())


def read_backup_policy() -> BackupPolicy:
    """
    读取一次可热更新的数据库备份目录与保留策略。
    """
    return BackupPolicy(
        root=get_runtime_setting("DATABASE_BACKUP_PATH"),
        retention_days=get_runtime_setting("DB_BACKUP_RETENTION_DAYS"),
        max_count=get_runtime_setting("DB_BACKUP_MAX_COUNT"),
    )
