"""
本地用户认证、首次初始化、改密与个人界面配置接口。
"""

from typing import Any, Optional

from fastapi import Body, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.adapters.web.security.access import (
    clear_resource_token_cookie,
    oauth2_scheme_manual_error,
    set_or_refresh_resource_token_cookie,
)
from app.api.dependencies.auth import get_current_active_user, get_current_active_user_async
from app.api.response import ResponseAPIRouter
from app.application.security import local_auth
from app.application.security.admin import UserSnapshot
from app.db.models.systemconfig import SystemConfig
from app.db.session import SessionFactory
from app.schemas.response import Response as _SchemaResponse
from app.schemas.token import TokenPayload

router = ResponseAPIRouter()


class SetupAdminRequest(BaseModel):
    """
    首次启动初始化管理员账号的请求体。

    :ivar username: 管理员用户名
    :ivar password: 初始密码
    """

    username: str = Field(..., min_length=1, max_length=64, description="管理员用户名")
    password: str = Field(..., min_length=6, max_length=128, description="管理员登录密码")


class LoginRequest(BaseModel):
    """
    用户名密码登录请求体。

    :ivar username: 用户名
    :ivar password: 密码
    :ivar remember: 是否延长令牌有效期
    """

    username: str = Field(..., min_length=1, max_length=64, description="用户名")
    password: str = Field(..., min_length=1, max_length=128, description="密码")
    remember: bool = Field(default=True, description="保持登录")


class LogoutRequest(BaseModel):
    """
    注销会话请求体。

    :ivar all_sessions: 为 True 时递增令牌版本并注销所有设备上的旧会话
    """

    all_sessions: bool = Field(default=False, description="是否注销全部设备会话")


class ChangePasswordRequest(BaseModel):
    """
    修改登录密码请求体。

    :ivar current_password: 当前密码
    :ivar new_password: 新密码
    """

    current_password: str = Field(..., min_length=1, max_length=128, description="当前密码")
    new_password: str = Field(..., min_length=6, max_length=128, description="新密码")


def _client_key(request: Request) -> str:
    """
    提取登录限流来源键，优先取直连客户端地址。

    :param request: 当前 HTTP 请求
    :return: 客户端标识字符串
    """
    forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def _serialize_user(user: UserSnapshot) -> dict[str, Any]:
    """
    序列化对前端公开的用户资料，不包含任何密码哈希。

    :param user: 用户快照
    :return: 前端用户对象字典
    """
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "is_active": user.is_active,
        "is_superuser": user.is_superuser,
        "avatar": user.avatar,
        "is_otp": user.is_otp,
        "permissions": dict(user.permissions),
        "settings": dict(user.settings),
    }


def _issue_session(
    request: Request,
    response: Response,
    user: UserSnapshot,
    *,
    remember: bool = True,
) -> dict[str, Any]:
    """
    签发访问 JWT 并写入 HttpOnly 资源 Cookie。

    :param request: 当前请求
    :param response: 当前响应
    :param user: 已认证用户快照
    :param remember: 是否使用长期有效期
    :return: 包含 ``access_token`` 与 ``user`` 的登录响应字典
    """
    access_token = local_auth.create_access_token(user, remember=remember)
    payload = TokenPayload(
        sub=user.id,
        username=user.name,
        super_user=user.is_superuser,
        level=2,
        purpose="authentication",
    )
    set_or_refresh_resource_token_cookie(request, response, payload, force=True)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": _serialize_user(user),
    }


@router.get("/auth-status", summary="查询系统认证初始化状态（公开）")
async def auth_status() -> dict[str, Any]:
    """
    公开接口，供前端路由守卫与启动页探测服务连通性及是否需要首次初始化管理员账号。

    已初始化时不返回用户名，避免登录前暴露账号名。

    :return: 初始化状态与未初始化时的推荐默认用户名
    """
    initialized = local_auth.is_initialized()
    return {
        "initialized": initialized,
        "configured_username": None if initialized else local_auth.get_initial_username(),
    }


@router.post("/setup", summary="首次初始化管理员账号（仅未初始化时可用）")
async def setup_admin(
    payload: SetupAdminRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """
    在首次启动尚未创建账号时创建管理员并直接登录。

    :param payload: 管理员用户名与密码
    :param request: 当前请求
    :param response: 当前响应
    :return: 访问令牌与管理员资料
    :raises HTTPException: 已初始化时返回 409，参数非法时返回 400
    """
    if local_auth.is_initialized():
        raise HTTPException(status_code=409, detail="系统已完成初始化，请直接登录")
    try:
        user = local_auth.setup_admin(payload.username, payload.password)
    except local_auth.AuthError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return _issue_session(request, response, user, remember=True)


@router.post("/login", summary="管理员登录")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """
    校验本地账号密码并签发访问 JWT 与 HttpOnly 资源 Cookie。

    :param payload: 登录用户名、密码与保持登录选项
    :param request: 当前请求
    :param response: 当前响应
    :return: 访问令牌与用户资料
    :raises HTTPException: 未初始化返回 409，触发限流返回 429，凭据错误返回 401
    """
    if not local_auth.is_initialized():
        raise HTTPException(status_code=409, detail="系统尚未初始化，请先设置管理员密码")
    try:
        user = local_auth.authenticate(
            payload.username,
            payload.password,
            client_key=_client_key(request),
        )
    except local_auth.AuthRateLimitError as error:
        raise HTTPException(status_code=429, detail=str(error)) from error
    if user is None:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return _issue_session(request, response, user, remember=payload.remember)


@router.post("/logout", summary="退出登录并清除会话 Cookie")
async def logout(
    request: Request,
    response: Response,
    payload: Optional[LogoutRequest] = Body(default=None),
    jwt_token: Optional[str] = Depends(oauth2_scheme_manual_error),
) -> _SchemaResponse[dict[str, bool]]:
    """
    清除浏览器中的资源 Cookie；当 ``all_sessions`` 为真且携带有效令牌时同时使全部旧令牌失效。

    :param request: 当前请求
    :param response: 当前响应
    :param payload: 可选注销参数
    :param jwt_token: 可选 Bearer 令牌
    :return: 注销结果
    """
    clear_resource_token_cookie(request, response)
    if payload and payload.all_sessions and jwt_token:
        decoded = local_auth.decode_access_token(jwt_token)
        if decoded is not None and decoded.sub is not None:
            local_auth.bump_token_version(int(decoded.sub))
    return _SchemaResponse(success=True, message="已退出登录", data={"logged_out": True})


@router.post("/password", summary="修改当前用户密码")
async def update_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: UserSnapshot = Depends(get_current_active_user_async),
) -> _SchemaResponse[dict[str, Any]]:
    """
    验证当前密码后更新密码哈希，吊销其他设备上的旧令牌并为当前会话签发新令牌。

    :param payload: 原密码与新密码
    :param request: 当前请求
    :param response: 当前响应
    :param current_user: 当前登录用户
    :return: 新会话令牌与用户信息
    :raises HTTPException: 原密码错误或新密码不符合规则时返回 400
    """
    try:
        updated = local_auth.change_password(
            current_user.id,
            payload.current_password,
            payload.new_password,
        )
    except local_auth.AuthError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    session_data = _issue_session(request, response, updated, remember=True)
    return _SchemaResponse(success=True, message="密码已更新，其他设备会话已失效", data=session_data)


@router.get("/current", summary="当前登录用户信息")
async def read_current_user(
    current_user: UserSnapshot = Depends(get_current_active_user_async),
) -> dict[str, Any]:
    """
    返回当前已认证用户的资料与权限。

    :param current_user: 当前主体
    :return: 用户资料字典
    """
    return _serialize_user(current_user)


@router.get("/config/{key}", summary="读取当前用户界面配置")
def get_user_config(
    key: str,
    current_user: UserSnapshot = Depends(get_current_active_user),
) -> _SchemaResponse[dict[str, Any]]:
    """
    从 ``SystemConfig`` 表按 ``user_config:{user_id}:{key}`` 读取界面偏好配置。

    :param key: 配置项名称
    :param current_user: 当前用户
    :return: 配置值
    """
    storage_key = f"user_config:{current_user.id}:{key}"
    session = SessionFactory()
    try:
        row = SystemConfig.get_by_key(session, storage_key)
        return _SchemaResponse(success=True, data={"value": row.value if row is not None else None})
    finally:
        session.close()


@router.post("/config/{key}", summary="保存当前用户界面配置")
def set_user_config(
    key: str,
    value: Any = Body(default=None),
    current_user: UserSnapshot = Depends(get_current_active_user),
) -> _SchemaResponse[dict[str, Any]]:
    """
    将界面偏好配置持久化到 ``SystemConfig`` 表（键前缀 ``user_config:{user_id}:``）。

    :param key: 配置项名称
    :param value: 待保存值
    :param current_user: 当前用户
    :return: 保存后的值
    """
    storage_key = f"user_config:{current_user.id}:{key}"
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
