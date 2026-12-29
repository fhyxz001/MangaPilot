"""
Web 认证依赖的默认管理员短路桩。

MangaPilot 第一批去除作者认证后，所有校验函数恒返回默认管理员载荷，
不再解析 JWT/API Key。保留原有 Security scheme 定义与函数签名，
避免 485 处 Depends 逐个改动。无鉴权，仅本机/内网部署。
"""

from typing import Annotated, Any, Callable, Optional

from fastapi import Request, Response, Security
from fastapi.security import (
    APIKeyCookie,
    APIKeyHeader,
    APIKeyQuery,
    HTTPBearer,
    OAuth2PasswordBearer,
)

from app.runtime.settings import get_runtime_setting
from app.schemas.token import TokenPayload, default_admin_payload

SuperuserTokenPayloadProvider = Callable[[], TokenPayload]
TokenIdentityValidator = Callable[[TokenPayload], None]
TokenEncoder = Callable[..., str]
TokenDecoder = Callable[[str | None, str], TokenPayload]
JWT_ALGORITHM = "HS256"

oauth2_scheme_manual_error = OAuth2PasswordBearer(
    auto_error=False,
    tokenUrl=f"{get_runtime_setting('API_V1_STR')}/login/access-token",
)
resource_token_cookie = APIKeyCookie(
    name=get_runtime_setting('PROJECT_NAME'),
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


def set_superuser_token_payload_provider(provider: SuperuserTokenPayloadProvider) -> None:
    """
    兼容组合根注入入口，认证去除后忽略。

    :param provider: 载荷提供器，忽略
    """


def reset_superuser_token_payload_provider() -> None:
    """
    兼容组合根清理入口，无操作。
    """


def set_token_identity_validator(validator: TokenIdentityValidator) -> None:
    """
    兼容组合根注入入口，认证去除后忽略。

    :param validator: 身份校验器，忽略
    """


def reset_token_identity_validator() -> None:
    """
    兼容组合根清理入口，无操作。
    """


def configure_token_codec(encoder: TokenEncoder, decoder: TokenDecoder) -> None:
    """
    兼容组合根注入入口，认证去除后忽略。

    :param encoder: 令牌编码器，忽略
    :param decoder: 令牌解码器，忽略
    """


def validate_api_credential_identity() -> TokenPayload:
    """
    返回默认管理员载荷。

    :return: 默认管理员载荷
    """
    return default_admin_payload()


def set_or_refresh_resource_token_cookie(
    request: Request, response: Response, payload: TokenPayload
) -> None:
    """
    资源 Cookie 已随认证去除，无操作。

    :param request: 当前请求，忽略
    :param response: 当前响应，忽略
    :param payload: 主体载荷，忽略
    """


def verify_token(
    request: Request = None,  # type: ignore[assignment]
    response: Response = None,  # type: ignore[assignment]
    jwt_token: Annotated[Optional[str], Security(oauth2_scheme_manual_error)] = None,
    api_key: Annotated[Optional[str], Security(api_key_header)] = None,
    api_token: Annotated[Optional[str], Security(api_token_query)] = None,
) -> TokenPayload:
    """
    恒返回默认管理员载荷，不校验任何凭据。

    :param request: 当前请求，忽略
    :param response: 当前响应，忽略
    :param jwt_token: Bearer 令牌，忽略
    :param api_key: API Key，忽略
    :param api_token: API Token，忽略
    :return: 默认管理员载荷
    """
    return default_admin_payload()


def verify_resource_token(
    resource_token: Annotated[Optional[str], Security(resource_token_cookie)] = None,
) -> TokenPayload:
    """
    恒返回默认管理员载荷。

    :param resource_token: 资源 Cookie，忽略
    :return: 默认管理员载荷
    """
    return default_admin_payload()


def verify_media_stream_token(
    request: Request = None,  # type: ignore[assignment]
    resource_token: Annotated[Optional[str], Security(resource_token_cookie)] = None,
    jwt_token: Annotated[Optional[str], Security(oauth2_scheme_manual_error)] = None,
) -> TokenPayload:
    """
    恒返回默认管理员载荷。

    :param request: 当前请求，忽略
    :param resource_token: 资源 Cookie，忽略
    :param jwt_token: Bearer 令牌，忽略
    :return: 默认管理员载荷
    """
    return default_admin_payload()


def verify_apitoken(
    token: Annotated[Optional[str], Security(api_token_query)] = None,
) -> str:
    """
    不校验 API Token，原样返回或返回占位值。

    :param token: 查询参数令牌
    :return: 传入令牌或占位字符串 admin
    """
    return token or "admin"


def verify_apikey(
    apikey: Annotated[Optional[str], Security(api_key_query)] = None,
) -> str:
    """
    不校验 API Key，原样返回或返回占位值。

    :param apikey: 查询参数密钥
    :return: 传入密钥或占位字符串 admin
    """
    return apikey or "admin"
