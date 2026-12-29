"""
系统配置的显式短会话与事务适配器。
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Optional, Union

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.db.models.systemconfig import SystemConfig
from app.db.uow import SqlAlchemyUnitOfWork
from app.schemas.common import JsonData
from app.schemas.types import SystemConfigKey

# 两份规则配置在行首次创建前也需要跨进程串行化，数字值是本功能固定锁域。
_RULE_CONFIGURATION_ADVISORY_LOCK_KEY = int.from_bytes(b"MPRULES", "big")
_RULE_CONFIGURATION_KEYS = frozenset({
    SystemConfigKey.UserFilterRuleGroups,
    SystemConfigKey.CustomFilterRules,
})


class SessionSystemConfigurationRepository:
    """
    复用调用方 Session 锁定和暂存 SystemConfig，且不拥有提交。
    """

    def __init__(self, session: Session | AsyncSession) -> None:
        """
        绑定规则组命令持有的同步或异步 Session。
        """
        self._session = session

    def _sync_session(self) -> Session:
        """
        返回同步 Session，并拒绝同步异步混用。
        """
        if not isinstance(self._session, Session):
            raise RuntimeError("该系统配置操作需要同步 Session")
        return self._session

    def _async_session(self) -> AsyncSession:
        """
        返回异步 Session，并拒绝同步异步混用。
        """
        if not isinstance(self._session, AsyncSession):
            raise RuntimeError("该系统配置操作需要异步 Session")
        return self._session

    def get_for_update(self, key: SystemConfigKey) -> JsonData:
        """
        同步锁定配置行并返回独立值副本。
        """
        session = self._sync_session()
        if (
            key in _RULE_CONFIGURATION_KEYS
            and session.get_bind().dialect.name == "postgresql"
        ):
            # FOR UPDATE 不会锁定尚不存在的配置行，事务级 advisory lock 补齐首次插入竞争。
            session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": _RULE_CONFIGURATION_ADVISORY_LOCK_KEY},
            )
        if session.get_bind().dialect.name == "sqlite":
            session.execute(update(SystemConfig).where(SystemConfig.key == key.value)
                            .values(id=SystemConfig.id).execution_options(synchronize_session=False))
        record = session.execute(
            select(SystemConfig)
            .where(SystemConfig.key == key.value)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        return copy.deepcopy(record.value if record is not None else None)

    async def async_get_for_update(self, key: SystemConfigKey) -> JsonData:
        """
        异步锁定配置行并返回独立值副本。
        """
        session = self._async_session()
        if (
            key in _RULE_CONFIGURATION_KEYS
            and session.get_bind().dialect.name == "postgresql"
        ):
            # 同步和异步入口共用数据库级锁，锁随调用方事务一并释放。
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": _RULE_CONFIGURATION_ADVISORY_LOCK_KEY},
            )
        if session.get_bind().dialect.name == "sqlite":
            await session.execute(update(SystemConfig).where(SystemConfig.key == key.value)
                                  .values(id=SystemConfig.id).execution_options(synchronize_session=False))
        result = await session.execute(
            select(SystemConfig)
            .where(SystemConfig.key == key.value)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        record = result.scalar_one_or_none()
        return copy.deepcopy(record.value if record is not None else None)

    def stage_set(self, key: SystemConfigKey, value: JsonData) -> None:
        """
        在同步 Session 中暂存配置值，不提交事务。
        """
        session = self._sync_session()
        record = session.execute(
            select(SystemConfig).where(SystemConfig.key == key.value)
        ).scalar_one_or_none()
        if record is None:
            session.add(SystemConfig(key=key.value, value=copy.deepcopy(value)))
        else:
            record.value = copy.deepcopy(value)

    async def async_stage_set(
        self,
        key: SystemConfigKey,
        value: JsonData,
    ) -> None:
        """
        在 AsyncSession 中暂存配置值，不提交事务。
        """
        session = self._async_session()
        result = await session.execute(
            select(SystemConfig).where(SystemConfig.key == key.value)
        )
        record = result.scalar_one_or_none()
        if record is None:
            session.add(SystemConfig(key=key.value, value=copy.deepcopy(value)))
        else:
            record.value = copy.deepcopy(value)


class SystemConfigDirectoryConfigurationStore:
    """
    保存规范化目录配置快照到 SystemConfig。

    分类策略已去除，目录配置按固定路径快照原样规范化保存。
    """

    def __init__(self, session_factory, publish, normalizer) -> None:
        """
        绑定短会话、提交后快照发布器和规范化函数。

        :param session_factory: 会话工厂
        :param publish: 提交后发布回调
        :param normalizer: 目录配置规范化函数
        """
        self._session_factory = session_factory
        self._publish = publish
        self._normalizer = normalizer

    def save(self, value):
        """
        规范化并原子写入目录配置，返回写入结果。

        :param value: 待保存目录配置
        :return: 目录配置写入结果
        """
        from app.application.directory import DirectoryConfigurationWriteResult

        normalized = self._normalizer(value, None)
        serialized = copy.deepcopy(normalized)
        with self._session_factory() as session:
            repo = SessionSystemConfigurationRepository(session)
            current = repo.get_for_update(SystemConfigKey.Directories)
            changed = current != serialized
            if changed:
                repo.stage_set(SystemConfigKey.Directories, serialized)
            SqlAlchemyUnitOfWork(session).commit()
        if changed:
            self._publish({SystemConfigKey.Directories: serialized})
        return DirectoryConfigurationWriteResult(changed=changed, normalized_value=serialized)
