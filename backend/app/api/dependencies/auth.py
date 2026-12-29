"""
身份与权限依赖的默认管理员短路桩。

认证去除后所有依赖恒返回固定超级管理员（id=1、name=admin、全权限），
权限工厂全部放行。保留原函数名与签名，避免各端点逐个改 Depends。
无鉴权，仅本机/内网部署。
"""

from collections.abc import Callable
from typing import Any

from fastapi import Depends

from app.adapters.web.security.access import verify_resource_token, verify_token
from app.application.security.admin import DEFAULT_ADMIN, UserSnapshot
from app.schemas.token import TokenPayload as _SchemaTokenPayload


def get_current_user(
    token_data: _SchemaTokenPayload = Depends(verify_token),
) -> UserSnapshot:
    """
    返回固定默认管理员。

    :param token_data: 主体载荷，忽略
    :return: 默认管理员快照
    """
    return DEFAULT_ADMIN


async def get_current_user_async(
    token_data: _SchemaTokenPayload = Depends(verify_token),
) -> UserSnapshot:
    """
    异步返回固定默认管理员。

    :param token_data: 主体载荷，忽略
    :return: 默认管理员快照
    """
    return DEFAULT_ADMIN


def get_current_active_user(
    current_user: Any = Depends(get_current_user),
) -> Any:
    """
    返回当前主体（恒为激活的默认管理员）。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


async def get_current_active_user_async(
    current_user: Any = Depends(get_current_user_async),
) -> Any:
    """
    异步返回当前主体。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


def agent_access_allowed(current_user: Any) -> bool:
    """
    Agent 访问恒放行。

    :param current_user: 当前主体，忽略
    :return: True
    """
    return True


def ensure_agent_access(current_user: Any) -> Any:
    """
    Agent 访问恒放行并返回主体。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


def require_agent_access(current_user: Any = Depends(get_current_active_user)) -> Any:
    """
    Agent 路由访问依赖，恒放行。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


async def require_agent_access_async(
    current_user: Any = Depends(get_current_active_user_async),
) -> Any:
    """
    Agent 路由异步访问依赖，恒放行。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


def require_agent_resource_access(
    token: _SchemaTokenPayload = Depends(verify_resource_token),
) -> _SchemaTokenPayload:
    """
    Agent 资源访问恒放行并返回载荷。

    :param token: 主体载荷
    :return: 主体载荷
    """
    return token


def is_web_operation_allowed(current_user: Any, operation_id: str) -> bool:
    """
    网页操作恒放行。

    :param current_user: 当前主体，忽略
    :param operation_id: 操作标识，忽略
    :return: True
    """
    return True


def ensure_web_operation(current_user: Any, operation_id: str) -> Any:
    """
    网页操作恒放行并返回主体。

    :param current_user: 当前主体
    :param operation_id: 操作标识，忽略
    :return: 当前主体
    """
    return current_user


def require_web_operation(operation_id: str) -> Callable[..., Any]:
    """
    构造恒放行的操作权限依赖。

    :param operation_id: 操作标识，忽略
    :return: 返回当前主体的依赖函数
    """

    def check(current_user: Any = Depends(get_current_active_user)) -> Any:
        """
        返回当前主体。

        :param current_user: 当前主体
        :return: 当前主体
        """
        return current_user

    return check


def require_web_operation_async(operation_id: str) -> Callable[..., Any]:
    """
    构造恒放行的异步操作权限依赖。

    :param operation_id: 操作标识，忽略
    :return: 返回当前主体的依赖函数
    """

    async def check(current_user: Any = Depends(get_current_active_user_async)) -> Any:
        """
        返回当前主体。

        :param current_user: 当前主体
        :return: 当前主体
        """
        return current_user

    return check


def require_operation_token(
    *operation_ids: str, resource: bool = False
) -> Callable[..., _SchemaTokenPayload]:
    """
    构造恒放行的操作令牌依赖。

    :param operation_ids: 操作标识，忽略
    :param resource: 是否资源令牌，忽略
    :return: 返回默认管理员载荷的依赖函数
    """
    verify = verify_resource_token if resource else verify_token

    def check(token: _SchemaTokenPayload = Depends(verify)) -> _SchemaTokenPayload:
        """
        返回主体载荷。

        :param token: 主体载荷
        :return: 主体载荷
        """
        return token

    return check


def require_web_permission(category: str, feature: str | None = None) -> Callable[..., Any]:
    """
    构造恒放行的分类权限依赖。

    :param category: 权限分类，忽略
    :param feature: 功能键，忽略
    :return: 返回当前主体的依赖函数
    """

    async def check(current_user: Any = Depends(get_current_active_user_async)) -> Any:
        """
        返回当前主体。

        :param current_user: 当前主体
        :return: 当前主体
        """
        return current_user

    return check


def require_subscribe_operation(operation_id: str) -> Callable[..., Any]:
    """
    订阅已去除；保留恒放行依赖供残留引用使用。

    :param operation_id: 操作标识，忽略
    :return: 返回当前主体的依赖函数
    """
    return require_web_operation_async(operation_id)


def get_current_download_viewer(
    current_user: Any = Depends(get_current_active_user),
) -> Any:
    """
    返回当前主体，下载查看恒放行。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


def get_current_active_manage_user(
    current_user: Any = Depends(get_current_active_user),
) -> Any:
    """
    返回当前主体，管理权限恒放行。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


async def get_current_active_manage_user_async(
    current_user: Any = Depends(get_current_active_user_async),
) -> Any:
    """
    异步返回当前主体，管理权限恒放行。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


def get_current_active_superuser(
    current_user: Any = Depends(get_current_active_user),
) -> Any:
    """
    返回当前主体，超级管理员恒放行。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


async def get_current_active_superuser_async(
    current_user: Any = Depends(get_current_active_user_async),
) -> Any:
    """
    异步返回当前主体，超级管理员恒放行。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user
