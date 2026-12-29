"""
Widget、MCP 密钥与 WebPush 服务的启动组合。

用户认证、PassKey 与渠道授权已去除，请求主体恒为默认管理员。
"""

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from app.application.security.mcpkey import McpKeyScopeFactory
from app.application.security.widget import WidgetScopeFactory
from app.db.adapters.mcpkey import mcp_key_scope
from app.db.adapters.widget import widget_scope
from app.db.session import SessionFactory
from app.startup.composition.webpush import configure_webpush_services, reset_webpush_services

if TYPE_CHECKING:
    from app.application.database import AsyncDatabaseExecutor


@dataclass(frozen=True, slots=True)
class SecurityComposition:
    """
    保存认证去除后保留的作用域工厂。

    :param widget_scope: 创建小组件专用授权的独占短事务；为空时不开放
    :param mcp_key_scope: 创建 MCP API 密钥授权的独占短事务；为空时不开放
    """

    widget_scope: WidgetScopeFactory | None = None
    mcp_key_scope: McpKeyScopeFactory | None = None


def configure_security_services(executor: "AsyncDatabaseExecutor") -> SecurityComposition:
    """
    登记 WebPush 服务并构造 Widget/MCP 密钥作用域工厂。

    :param executor: 当前进程共享的受管数据库执行器，保留入参兼容
    :return: 安全组合结果
    """
    configure_webpush_services()
    return SecurityComposition(
        widget_scope=partial(widget_scope, SessionFactory),
        mcp_key_scope=partial(mcp_key_scope, SessionFactory),
    )


def configure_security_access() -> None:
    """
    Web 认证已短路为默认管理员，无需登记令牌端口。
    """


def reset_security_services() -> None:
    """
    撤销 WebPush 服务。
    """
    reset_webpush_services()


def reset_security_access() -> None:
    """
    Web 认证已短路，无端口需要撤销。
    """
