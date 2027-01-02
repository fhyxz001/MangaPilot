"""
身份与权限依赖：从已校验的令牌载荷解析本地账号，并检查启用与管理员状态。
"""

from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException

from app.adapters.web.security.access import verify_resource_token, verify_token
from app.application.security import local_auth
from app.application.security.admin import DEFAULT_ADMIN, UserSnapshot
from app.schemas.token import TokenPayload as _SchemaTokenPayload

_AUTH_HEADERS = {"WWW-Authenticate": "Bearer", "X-Auth-Error": "unauthorized"}


def _resolve_user(token_data: _SchemaTokenPayload) -> UserSnapshot:
    """
    将已校验令牌映射到本地只读用户快照。

    :param token_data: 通过签名校验的主体载荷
    :return: 对应的 ``UserSnapshot``
    :raises HTTPException: 账号已被移除时返回 401
    """
    if token_data.purpose == "api_token":
        return local_auth.get_primary_admin() or DEFAULT_ADMIN
    if token_data.sub is not None:
        user = local_auth.get_user_by_id(int(token_data.sub))
        if user is not None:
            return user
    raise HTTPException(status_code=401, detail="用户不存在或会话已失效", headers=_AUTH_HEADERS)


def get_current_user(
    token_data: _SchemaTokenPayload = Depends(verify_token),
) -> UserSnapshot:
    """
    返回当前请求对应的已认证用户快照。

    :param token_data: 校验通过的令牌载荷
    :return: 用户快照
    """
    return _resolve_user(token_data)


async def get_current_user_async(
    token_data: _SchemaTokenPayload = Depends(verify_token),
) -> UserSnapshot:
    """
    异步返回当前请求对应的已认证用户快照。

    :param token_data: 校验通过的令牌载荷
    :return: 用户快照
    """
    return _resolve_user(token_data)


def get_current_active_user(
    current_user: UserSnapshot = Depends(get_current_user),
) -> UserSnapshot:
    """
    校验当前用户处于启用状态。

    :param current_user: 当前主体
    :return: 启用中的用户快照
    :raises HTTPException: 用户已禁用时返回 403
    """
    if not current_user.is_active:
        raise HTTPException(status_code=403, detail="当前账号已被禁用")
    return current_user


async def get_current_active_user_async(
    current_user: UserSnapshot = Depends(get_current_user_async),
) -> UserSnapshot:
    """
    异步校验当前用户处于启用状态。

    :param current_user: 当前主体
    :return: 启用中的用户快照
    :raises HTTPException: 用户已禁用时返回 403
    """
    if not current_user.is_active:
        raise HTTPException(status_code=403, detail="当前账号已被禁用")
    return current_user


def agent_access_allowed(current_user: Any) -> bool:
    """
    检查主体是否允许访问 Agent 功能。

    :param current_user: 当前主体
    :return: 已启用且为超级管理员或具备 agent 权限时返回 True
    """
    return bool(
        getattr(current_user, "is_active", False)
        and (getattr(current_user, "is_superuser", False) or (getattr(current_user, "permissions", None) or {}).get("agent"))
    )


def ensure_agent_access(current_user: Any) -> Any:
    """
    断言主体具备 Agent 访问权限。

    :param current_user: 当前主体
    :return: 当前主体
    :raises HTTPException: 无权限时返回 403
    """
    if not agent_access_allowed(current_user):
        raise HTTPException(status_code=403, detail="没有访问权限")
    return current_user


def require_agent_access(current_user: UserSnapshot = Depends(get_current_active_user)) -> UserSnapshot:
    """
    Agent 路由访问依赖。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return ensure_agent_access(current_user)


async def require_agent_access_async(
    current_user: UserSnapshot = Depends(get_current_active_user_async),
) -> UserSnapshot:
    """
    Agent 路由异步访问依赖。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return ensure_agent_access(current_user)


def require_agent_resource_access(
    token: _SchemaTokenPayload = Depends(verify_resource_token),
) -> _SchemaTokenPayload:
    """
    Agent 资源访问依赖，要求具备有效资源或访问令牌。

    :param token: 主体载荷
    :return: 主体载荷
    """
    return token


def is_web_operation_allowed(current_user: Any, operation_id: str) -> bool:
    """
    判断当前用户是否具备网页操作权限。

    :param current_user: 当前主体
    :param operation_id: 操作标识
    :return: 启用中的管理员返回 True
    """
    return bool(getattr(current_user, "is_active", False) and getattr(current_user, "is_superuser", False))


def ensure_web_operation(current_user: Any, operation_id: str) -> Any:
    """
    断言当前用户具备指定网页操作权限。

    :param current_user: 当前主体
    :param operation_id: 操作标识
    :return: 当前主体
    :raises HTTPException: 权限不足时返回 403
    """
    if not is_web_operation_allowed(current_user, operation_id):
        raise HTTPException(status_code=403, detail="权限不足")
    return current_user


def require_web_operation(operation_id: str) -> Callable[..., UserSnapshot]:
    """
    构造网页操作权限依赖。

    :param operation_id: 操作标识
    :return: 校验并返回当前主体的依赖函数
    """

    def check(current_user: UserSnapshot = Depends(get_current_active_user)) -> UserSnapshot:
        """
        校验操作权限并返回当前主体。

        :param current_user: 当前主体
        :return: 当前主体
        """
        return ensure_web_operation(current_user, operation_id)

    return check


def require_web_operation_async(operation_id: str) -> Callable[..., Any]:
    """
    构造异步网页操作权限依赖。

    :param operation_id: 操作标识
    :return: 校验并返回当前主体的异步依赖函数
    """

    async def check(current_user: UserSnapshot = Depends(get_current_active_user_async)) -> UserSnapshot:
        """
        异步校验操作权限并返回当前主体。

        :param current_user: 当前主体
        :return: 当前主体
        """
        return ensure_web_operation(current_user, operation_id)

    return check


def require_operation_token(
    *operation_ids: str, resource: bool = False
) -> Callable[..., _SchemaTokenPayload]:
    """
    构造操作令牌依赖。

    :param operation_ids: 操作标识
    :param resource: 是否使用资源令牌校验
    :return: 返回已校验令牌载荷的依赖函数
    """
    verify = verify_resource_token if resource else verify_token

    def check(token: _SchemaTokenPayload = Depends(verify)) -> _SchemaTokenPayload:
        """
        校验令牌并返回主体载荷。

        :param token: 主体载荷
        :return: 主体载荷
        """
        if not token.super_user:
            raise HTTPException(status_code=403, detail="权限不足")
        return token

    return check


def require_web_permission(category: str, feature: str | None = None) -> Callable[..., Any]:
    """
    构造分类权限依赖。

    :param category: 权限分类
    :param feature: 功能键
    :return: 返回当前主体的异步依赖函数
    """

    async def check(current_user: UserSnapshot = Depends(get_current_active_user_async)) -> UserSnapshot:
        """
        校验分类权限并返回当前主体。

        :param current_user: 当前主体
        :return: 当前主体
        """
        if not (current_user.is_superuser or (current_user.permissions or {}).get(category)):
            raise HTTPException(status_code=403, detail="权限不足")
        return current_user

    return check


def require_subscribe_operation(operation_id: str) -> Callable[..., Any]:
    """
    兼容保留依赖，沿用操作权限校验。

    :param operation_id: 操作标识
    :return: 异步权限依赖函数
    """
    return require_web_operation_async(operation_id)


def get_current_download_viewer(
    current_user: UserSnapshot = Depends(get_current_active_user),
) -> UserSnapshot:
    """
    校验下载任务查看权限。

    :param current_user: 当前主体
    :return: 当前主体
    """
    return current_user


def get_current_active_manage_user(
    current_user: UserSnapshot = Depends(get_current_active_user),
) -> UserSnapshot:
    """
    校验管理权限。

    :param current_user: 当前主体
    :return: 当前主体
    """
    if not (current_user.is_superuser or (current_user.permissions or {}).get("manage")):
        raise HTTPException(status_code=403, detail="权限不足")
    return current_user


async def get_current_active_manage_user_async(
    current_user: UserSnapshot = Depends(get_current_active_user_async),
) -> UserSnapshot:
    """
    异步校验管理权限。

    :param current_user: 当前主体
    :return: 当前主体
    """
    if not (current_user.is_superuser or (current_user.permissions or {}).get("manage")):
        raise HTTPException(status_code=403, detail="权限不足")
    return current_user


def get_current_active_superuser(
    current_user: UserSnapshot = Depends(get_current_active_user),
) -> UserSnapshot:
    """
    校验当前主体为超级管理员。

    :param current_user: 当前主体
    :return: 超级管理员快照
    :raises HTTPException: 非超级管理员时返回 403
    """
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user


async def get_current_active_superuser_async(
    current_user: UserSnapshot = Depends(get_current_active_user_async),
) -> UserSnapshot:
    """
    异步校验当前主体为超级管理员。

    :param current_user: 当前主体
    :return: 超级管理员快照
    :raises HTTPException: 非超级管理员时返回 403
    """
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user
