"""
Web 认证依赖：校验 Bearer JWT、全局 API Token 及只读资源 HttpOnly Cookie。

变更请求（POST/PUT/PATCH/DELETE）必须携带 Bearer JWT 或 API Key/Token，防止 CSRF；
安全只读请求（GET/HEAD，包括封面、阅读页图片和流式接口）额外接受同源 HttpOnly 资源 Cookie。
"""

from typing import Annotated, Callable, Optional

from fastapi import HTTPException, Request, Response, Security
from fastapi.security import (
    APIKeyCookie,
    APIKeyHeader,
    APIKeyQuery,
    HTTPBearer,
    OAuth2PasswordBearer,
)

from app.application.security import local_auth
from app.runtime.settings import get_runtime_setting
from app.schemas.token import TokenPayload

SuperuserTokenPayloadProvider = Callable[[], TokenPayload]
TokenIdentityValidator = Callable[[TokenPayload], None]
TokenEncoder = Callable[..., str]
TokenDecoder = Callable[[str | None, str], TokenPayload]
JWT_ALGORITHM = local_auth.JWT_ALGORITHM

_SAFE_COOKIE_METHODS = frozenset({"GET", "HEAD"})
_UNAUTHORIZED_HEADERS = {
    "WWW-Authenticate": "Bearer",
    "X-Auth-Error": "unauthorized",
}

oauth2_scheme_manual_error = OAuth2PasswordBearer(
    auto_error=False,
    tokenUrl=f"{get_runtime_setting('API_V1_STR')}/user/login",
)
resource_token_cookie = APIKeyCookie(
    name=get_runtime_setting("PROJECT_NAME"),
    auto_error=False,
    scheme_name="resource_token_cookie",
)
api_token_query = APIKeyQuery(name="token", auto_error=False, scheme_name="api_token_query")
api_key_header = APIKeyHeader(name="X-API-KEY", auto_error=False, scheme_name="api_key_header")
api_key_query = APIKeyQuery(name="apikey", auto_error=False, scheme_name="api_key_query")
openai_bearer_scheme = HTTPBearer(auto_error=False)
anthropic_api_key_header = APIKeyHeader(
    name="x-api-key", auto_error=False, scheme_name="anthropic_api_key_header"
)


def _resource_cookie_name() -> str:
    """
    返回资源 Cookie 名称，与 ``resource_token_cookie`` 保持一致。

    :return: 非空 Cookie 键名
    """
    return str(get_runtime_setting("PROJECT_NAME", "MangaPilot") or "MangaPilot")


def _is_secure_request(request: Optional[Request]) -> bool:
    """
    判断请求是否经由 HTTPS 抵达，用于设置 Cookie 的 ``Secure`` 属性。

    :param request: 当前 HTTP 请求
    :return: 为 HTTPS 请求时返回 True
    """
    if request is None:
        return False
    if request.url.scheme == "https":
        return True
    forwarded = request.headers.get("x-forwarded-proto", "")
    first = forwarded.split(",", 1)[0].strip().lower()
    return first == "https"


def _unauthorized(detail: str = "登录已失效，请重新登录") -> HTTPException:
    """
    构造带标准认证失败响应头的 401 异常，便于前端区分系统会话失效与上游站点鉴权失败。

    :param detail: 展示给调用方的错误提示
    :return: 401 ``HTTPException``
    """
    return HTTPException(status_code=401, detail=detail, headers=dict(_UNAUTHORIZED_HEADERS))


def set_superuser_token_payload_provider(provider: SuperuserTokenPayloadProvider) -> None:
    """
    保留启动组合根注入兼容入口。

    :param provider: 载荷提供器
    """


def reset_superuser_token_payload_provider() -> None:
    """
    保留启动组合根清理兼容入口。
    """


def set_token_identity_validator(validator: TokenIdentityValidator) -> None:
    """
    保留启动组合根注入兼容入口。

    :param validator: 身份校验器
    """


def reset_token_identity_validator() -> None:
    """
    保留启动组合根清理兼容入口。
    """


def configure_token_codec(encoder: TokenEncoder, decoder: TokenDecoder) -> None:
    """
    保留启动组合根注入兼容入口。

    :param encoder: 令牌编码器
    :param decoder: 令牌解码器
    """


def validate_api_credential_identity() -> TokenPayload:
    """
    返回全局 API 凭据对应的管理员主体载荷。

    :return: 主管理员 ``TokenPayload``
    """
    return local_auth.api_token_payload()


def set_or_refresh_resource_token_cookie(
    request: Optional[Request],
    response: Optional[Response],
    payload: TokenPayload,
    *,
    force: bool = False,
) -> None:
    """
    为已认证会话写入或续期 HttpOnly 资源 Cookie，供浏览器图片和阅读页读取使用。

    :param request: 当前 HTTP 请求
    :param response: 当前 HTTP 响应
    :param payload: 已校验通过的主体载荷
    :param force: 为 True 时无条件覆盖旧 Cookie（如登录或改密时）
    """
    if response is None:
        return
    cookie_name = _resource_cookie_name()
    if not force and request is not None:
        existing = request.cookies.get(cookie_name)
        if existing:
            decoded = local_auth.decode_resource_token(existing)
            if decoded is not None and decoded.sub == payload.sub:
                return
    token = local_auth.create_resource_token(payload)
    response.set_cookie(
        key=cookie_name,
        value=token,
        max_age=local_auth.resource_cookie_max_age(),
        httponly=True,
        samesite="lax",
        secure=_is_secure_request(request),
        path="/",
    )


def clear_resource_token_cookie(
    request: Optional[Request],
    response: Optional[Response],
) -> None:
    """
    注销时清除浏览器中的资源 Cookie。

    :param request: 当前 HTTP 请求
    :param response: 当前 HTTP 响应
    """
    if response is None:
        return
    response.delete_cookie(
        key=_resource_cookie_name(),
        path="/",
        httponly=True,
        samesite="lax",
        secure=_is_secure_request(request),
    )


def verify_token(
    request: Request = None,  # type: ignore[assignment]
    response: Response = None,  # type: ignore[assignment]
    jwt_token: Annotated[Optional[str], Security(oauth2_scheme_manual_error)] = None,
    api_key: Annotated[Optional[str], Security(api_key_header)] = None,
    api_token: Annotated[Optional[str], Security(api_token_query)] = None,
) -> TokenPayload:
    """
    校验访问凭据：支持 Bearer JWT、``X-API-KEY`` / ``token`` 全局令牌，以及安全只读请求的资源 Cookie。

    :param request: 当前 HTTP 请求
    :param response: 当前 HTTP 响应（用于在 Bearer 认证通过时补发或续期资源 Cookie）
    :param jwt_token: Authorization Bearer JWT
    :param api_key: ``X-API-KEY`` 请求头
    :param api_token: 查询参数 ``token``
    :return: 校验通过的 ``TokenPayload``
    :raises HTTPException: 凭据缺失或无效时返回 401
    """
    if jwt_token:
        payload = local_auth.decode_access_token(jwt_token)
        if payload is None:
            raise _unauthorized("登录令牌无效或已过期，请重新登录")
        set_or_refresh_resource_token_cookie(request, response, payload)
        return payload

    if api_key is not None or api_token is not None:
        candidate = api_key if api_key is not None else api_token
        if local_auth.verify_api_token(candidate):
            return local_auth.api_token_payload()
        raise _unauthorized("API 令牌无效")

    # 浏览器 <img> 标签与文件下载无法附带 Authorization 头，仅在安全只读方法下接受 HttpOnly 资源 Cookie。
    if request is not None and request.method.upper() in _SAFE_COOKIE_METHODS:
        cookie_val = request.cookies.get(_resource_cookie_name())
        if cookie_val:
            payload = local_auth.decode_resource_token(cookie_val)
            if payload is not None:
                return payload

    raise _unauthorized()


def verify_resource_token(
    resource_token: Annotated[Optional[str], Security(resource_token_cookie)] = None,
    jwt_token: Annotated[Optional[str], Security(oauth2_scheme_manual_error)] = None,
    api_token: Annotated[Optional[str], Security(api_token_query)] = None,
) -> TokenPayload:
    """
    校验资源访问令牌：支持 HttpOnly 资源 Cookie、Bearer JWT 或全局 ``API_TOKEN``。

    :param resource_token: 资源 Cookie 令牌
    :param jwt_token: 可选 Bearer JWT
    :param api_token: 可选查询参数 ``token``
    :return: 校验通过的 ``TokenPayload``
    :raises HTTPException: 凭据缺失或无效时返回 401
    """
    if resource_token:
        payload = local_auth.decode_resource_token(resource_token)
        if payload is not None:
            return payload
    if jwt_token:
        payload = local_auth.decode_access_token(jwt_token)
        if payload is not None:
            return payload
    if api_token and local_auth.verify_api_token(api_token):
        return local_auth.api_token_payload()
    raise _unauthorized()


def verify_media_stream_token(
    request: Request = None,  # type: ignore[assignment]
    resource_token: Annotated[Optional[str], Security(resource_token_cookie)] = None,
    jwt_token: Annotated[Optional[str], Security(oauth2_scheme_manual_error)] = None,
) -> TokenPayload:
    """
    校验媒体流请求凭据：支持资源 Cookie 与 Bearer JWT。

    :param request: 当前请求
    :param resource_token: 资源 Cookie 令牌
    :param jwt_token: Bearer JWT
    :return: 校验通过的 ``TokenPayload``
    :raises HTTPException: 凭据缺失或无效时返回 401
    """
    if resource_token:
        payload = local_auth.decode_resource_token(resource_token)
        if payload is not None:
            return payload
    if jwt_token:
        payload = local_auth.decode_access_token(jwt_token)
        if payload is not None:
            return payload
    raise _unauthorized()


def verify_apitoken(
    token: Annotated[Optional[str], Security(api_token_query)] = None,
) -> str:
    """
    校验查询参数中的全局 ``API_TOKEN``。

    :param token: 查询参数令牌
    :return: 校验通过的令牌原文
    :raises HTTPException: 令牌缺失或与系统配置不匹配时返回 401
    """
    if not local_auth.verify_api_token(token):
        raise _unauthorized("API Token 无效")
    return str(token)


def verify_apikey(
    apikey: Annotated[Optional[str], Security(api_key_query)] = None,
) -> str:
    """
    校验查询参数中的全局 ``API_TOKEN``（兼容 ``apikey`` 参数名）。

    :param apikey: 查询参数密钥
    :return: 校验通过的密钥原文
    :raises HTTPException: 密钥缺失或与系统配置不匹配时返回 401
    """
    if not local_auth.verify_api_token(apikey):
        raise _unauthorized("API Key 无效")
    return str(apikey)
