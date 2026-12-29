"""
当前用户接口（默认管理员桩）。

认证去除后仅保留 ``GET /user/current``，恒返回固定超级管理员，
供前端初始化全权限状态。用户管理接口已随认证一并去除。
"""

from typing import Any

from fastapi import Depends

from app.api.dependencies.auth import get_current_active_user_async
from app.api.response import ResponseAPIRouter
from app.application.security.admin import FULL_PERMISSIONS

router = ResponseAPIRouter()


@router.get("/current", summary="当前登录用户信息")
async def read_current_user(
    current_user: Any = Depends(get_current_active_user_async),
) -> dict[str, Any]:
    """
    返回固定默认管理员资料。

    :param current_user: 当前主体（恒为默认管理员）
    :return: 管理员 id/name/权限等资料
    """
    return {
        "id": 1,
        "name": "admin",
        "email": None,
        "is_active": True,
        "is_superuser": True,
        "avatar": None,
        "is_otp": False,
        "permissions": dict(FULL_PERMISSIONS),
        "settings": {},
    }
