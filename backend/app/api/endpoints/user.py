"""
当前用户与临时硬编码登录接口。

当前阶段鉴权写死为固定账号（用户名：admin，密码：admin），
保留 ``GET /user/current`` 与 ``POST /user/login``。
"""

from typing import Any

from fastapi import Body, Depends, HTTPException
from pydantic import BaseModel

from app.api.dependencies.auth import get_current_active_user, get_current_active_user_async
from app.api.response import ResponseAPIRouter
from app.application.security.admin import FULL_PERMISSIONS
from app.db.models.systemconfig import SystemConfig
from app.db.session import SessionFactory
from app.schemas.response import Response as _SchemaResponse

HARDCODED_USERNAME = "admin"
HARDCODED_PASSWORD = "admin"
_USER_CONFIG_PREFIX = "user_config:1:"

router = ResponseAPIRouter()


class LoginRequest(BaseModel):
    """硬编码登录请求体。"""

    username: str
    password: str


@router.post("/login", summary="管理员登录（硬编码 admin/admin）")
async def login(payload: LoginRequest) -> dict[str, Any]:
    """
    临时硬编码登录校验：仅接受 admin / admin。
    """
    if payload.username != HARDCODED_USERNAME or payload.password != HARDCODED_PASSWORD:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return {
        "access_token": "hardcoded-admin-token",
        "token_type": "bearer",
        "user": {
            "id": 1,
            "name": HARDCODED_USERNAME,
            "is_active": True,
            "is_superuser": True,
            "permissions": dict(FULL_PERMISSIONS),
        },
    }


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


@router.get("/config/{key}", summary="读取默认管理员用户配置")
def get_user_config(
    key: str,
    _: Any = Depends(get_current_active_user),
) -> _SchemaResponse[dict[str, Any]]:
    """
    从 SystemConfig 表按 ``user_config:1:{key}`` 读取界面偏好配置（如仪表盘布局与主题设置）。
    """
    session = SessionFactory()
    try:
        row = SystemConfig.get_by_key(session, f"{_USER_CONFIG_PREFIX}{key}")
        return _SchemaResponse(success=True, data={"value": row.value if row is not None else None})
    finally:
        session.close()


@router.post("/config/{key}", summary="保存默认管理员用户配置")
def set_user_config(
    key: str,
    value: Any = Body(default=None),
    _: Any = Depends(get_current_active_user),
) -> _SchemaResponse[dict[str, Any]]:
    """
    将界面偏好配置持久化到 SystemConfig 表（键前缀 ``user_config:1:``）。
    """
    storage_key = f"{_USER_CONFIG_PREFIX}{key}"
    session = SessionFactory()
    try:
        row = SystemConfig.get_by_key(session, storage_key)
        if row is None:
            session.add(SystemConfig(key=storage_key, value=value))
        else:
            row.value = value
        session.commit()
        return _SchemaResponse(success=True, data={"value": value})
    finally:
        session.close()
