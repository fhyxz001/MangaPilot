"""
默认管理员桩。

MangaPilot 第一批去除作者认证后，系统不再有用户账号与渠道授权：
所有请求主体固定为超级管理员（id=1、name=admin、全权限）。
本模块替代已删除的 ``security.user`` / ``security.authorization``，
为保留侧（通知、下载、WebPush、Widget 等）提供最小身份面。
无鉴权，仅适用于本机/内网部署。
"""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

FULL_PERMISSIONS: dict[str, Any] = {
    "discovery": True,
    "search": True,
    "subscribe": True,
    "manage": True,
    "agent": True,
    "admin": True,
    "features": {},
}


@dataclass(frozen=True, slots=True)
class UserSnapshot:
    """
    固定默认管理员的只读身份快照，字段与原用户快照保持一致。

    :param id: 固定管理员 ID，恒为 1
    :param name: 固定管理员名，恒为 admin
    :param email: 未设置，恒为 None
    :param is_active: 恒为 True
    :param is_superuser: 恒为 True
    :param avatar: 未设置，恒为 None
    :param is_otp: 恒为 False
    :param permissions: 全权限映射
    :param settings: 个性化设置，恒为空
    :param notification_identity: 通知绑定身份，恒为空
    :param account_type: 恒为 local
    :param authorization_id: 渠道授权身份，恒为 None
    """

    id: int = 1
    name: str = "admin"
    email: Optional[str] = None
    is_active: bool = True
    is_superuser: bool = True
    avatar: Optional[str] = None
    is_otp: bool = False
    permissions: Mapping[str, Any] = field(default_factory=lambda: dict(FULL_PERMISSIONS))
    settings: Mapping[str, Any] = field(default_factory=dict)
    notification_identity: str = ""
    account_type: str = "local"
    authorization_id: str | None = None

    @classmethod
    def build(cls, **_kwargs: Any) -> "UserSnapshot":
        """
        兼容原快照构造入口，忽略入参并返回固定管理员。

        :return: 固定默认管理员快照
        """
        return DEFAULT_ADMIN


DEFAULT_ADMIN = UserSnapshot()


def get_default_admin() -> UserSnapshot:
    """
    返回固定默认管理员。

    :return: id=1、name=admin、全权限的超级管理员快照
    """
    return DEFAULT_ADMIN


@dataclass(frozen=True, slots=True)
class OwnerNotificationSettings:
    """
    通知归属设置桩，恒指向默认管理员。

    :param username: 管理员用户名
    :param targets: 通知目标映射
    """

    username: str = "admin"
    targets: Mapping[str, Any] = field(default_factory=dict)


class ChainUserRepository(Protocol):
    """
    用户查询端口的最小桩协议，所有查询都返回默认管理员。
    """

    def get_by_id(self, user_id: int) -> Optional[UserSnapshot]:
        """
        按 ID 返回默认管理员。

        :param user_id: 忽略的查询 ID
        :return: 默认管理员快照
        """
        ...

    def get_by_name(self, name: str) -> Optional[UserSnapshot]:
        """
        按名返回默认管理员。

        :param name: 忽略的查询名
        :return: 默认管理员快照
        """
        ...


class UserRepository(Protocol):
    """
    用户仓储端口的最小桩协议。
    """

    def get_by_id(self, user_id: int) -> Optional[UserSnapshot]:
        """
        按 ID 返回默认管理员。

        :param user_id: 忽略的查询 ID
        :return: 默认管理员快照
        """
        ...


def get_configured_user_id_lookup() -> Callable[[int], Optional[UserSnapshot]]:
    """
    返回按 ID 查询用户的函数，恒返回默认管理员。

    :return: 忽略入参、返回默认管理员的查询函数
    """
    return lambda _user_id: DEFAULT_ADMIN


def get_configured_user_name_lookup() -> Callable[[str], Optional[UserSnapshot]]:
    """
    返回按名查询用户的函数，恒返回默认管理员。

    :return: 忽略入参、返回默认管理员的查询函数
    """
    return lambda _name: DEFAULT_ADMIN


def get_configured_user_channel_lookup() -> Callable[..., Optional[str]]:
    """
    返回渠道身份到用户名的查询函数，恒返回 admin。

    :return: 忽略入参、返回 admin 的查询函数
    """
    return lambda **_kwargs: "admin"


def get_channel_authorization() -> None:
    """
    渠道授权已随认证去除，恒返回 None；调用方按无渠道授权处理。

    :return: None
    """
    return None


def channel_search_auto_download(channel: str, source: str, sender_id: str) -> bool:
    """
    渠道搜索自动下载已随订阅/授权去除，恒为 False。

    :param channel: 渠道名，忽略
    :param source: 来源，忽略
    :param sender_id: 发送者，忽略
    :return: False
    """
    return False


@contextmanager
def scoped_admission(proof: Any = None) -> Iterator[None]:
    """
    渠道准入上下文桩，不做任何校验。

    :param proof: 准入证明，忽略
    :return: 空上下文
    """
    yield


class ChannelAuthorizationService:
    """
    渠道授权服务桩：主体恒为默认管理员，其余能力为空。
    """

    def principal(self, member_id: str, *, capability: str | None = None) -> UserSnapshot:
        """
        返回默认管理员主体。

        :param member_id: 成员标识，忽略
        :param capability: 能力名，忽略
        :return: 默认管理员快照
        """
        return DEFAULT_ADMIN

    def authorize_operation(self, member_id: str, operation_id: str) -> UserSnapshot:
        """
        任意操作恒放行并返回默认管理员。

        :param member_id: 成员标识，忽略
        :param operation_id: 操作标识，忽略
        :return: 默认管理员快照
        """
        return DEFAULT_ADMIN

    def resolve(self, channel: str, source: str, sender_id: str, *, capability: str | None = None) -> UserSnapshot:
        """
        返回默认管理员主体。

        :param channel: 渠道名，忽略
        :param source: 来源，忽略
        :param sender_id: 发送者，忽略
        :param capability: 能力名，忽略
        :return: 默认管理员快照
        """
        return DEFAULT_ADMIN

    def is_admin(self, channel: str, source: str, sender_id: str) -> bool:
        """
        恒为管理员。

        :param channel: 渠道名，忽略
        :param source: 来源，忽略
        :param sender_id: 发送者，忽略
        :return: True
        """
        return True

    def list_members(self) -> list:
        """
        无渠道成员。

        :return: 空列表
        """
        return []

    def find(self, *args: Any, **kwargs: Any) -> None:
        """
        无渠道成员记录。

        :return: None
        """
        return None


class DefaultAdminRepository:
    """
    用户仓储桩：所有查询恒指向默认管理员，通知设置恒为空目标。
    """

    def get_by_id(self, user_id: int) -> UserSnapshot:
        """
        按 ID 返回默认管理员。

        :param user_id: 忽略的查询 ID
        :return: 默认管理员快照
        """
        return DEFAULT_ADMIN

    async def async_get_by_id(self, user_id: int) -> UserSnapshot:
        """
        异步按 ID 返回默认管理员。

        :param user_id: 忽略的查询 ID
        :return: 默认管理员快照
        """
        return DEFAULT_ADMIN

    def get_by_name(self, name: str) -> UserSnapshot:
        """
        按名返回默认管理员。

        :param name: 忽略的查询名
        :return: 默认管理员快照
        """
        return DEFAULT_ADMIN

    async def async_get_by_name(self, name: str) -> UserSnapshot:
        """
        异步按名返回默认管理员。

        :param name: 忽略的查询名
        :return: 默认管理员快照
        """
        return DEFAULT_ADMIN

    def get_notification_settings(self, name: str) -> dict:
        """
        返回空通知设置。

        :param name: 忽略的用户名
        :return: 空映射
        """
        return {}

    async def async_get_notification_settings(self, name: str) -> dict:
        """
        异步返回空通知设置。

        :param name: 忽略的用户名
        :return: 空映射
        """
        return {}

    def get_owner_notification_settings(self, owner_identity: str) -> OwnerNotificationSettings:
        """
        返回默认管理员通知归属设置。

        :param owner_identity: 忽略的归属标识
        :return: 管理员归属设置
        """
        return OwnerNotificationSettings()

    async def async_get_owner_notification_settings(
        self, owner_identity: str
    ) -> OwnerNotificationSettings:
        """
        异步返回默认管理员通知归属设置。

        :param owner_identity: 忽略的归属标识
        :return: 管理员归属设置
        """
        return OwnerNotificationSettings()

    def get_notification_broadcast_targets(self) -> dict:
        """
        无广播目标。

        :return: 空映射
        """
        return {}

    async def async_get_notification_broadcast_targets(self) -> dict:
        """
        异步无广播目标。

        :return: 空映射
        """
        return {}

    def find_name_by_bindings(self, bindings: Any, *, match_any: bool = False) -> str:
        """
        渠道绑定恒映射到 admin。

        :param bindings: 绑定映射，忽略
        :param match_any: 匹配方式，忽略
        :return: admin
        """
        return "admin"
