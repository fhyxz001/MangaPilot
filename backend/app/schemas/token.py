"""
令牌载荷的最小桩。

认证去除后不再签发/校验令牌；保留 ``TokenPayload`` 类型供保留侧
依赖签名与 Agent 代码引用，实例恒为默认管理员载荷。
"""

from typing import Optional

from pydantic import BaseModel, Field


class TokenPayload(BaseModel):
    """
    请求主体载荷，认证去除后恒为默认管理员。

    :ivar sub: 用户 ID，恒为 1
    :ivar username: 用户名，恒为 admin
    :ivar super_user: 是否超级用户，恒为 True
    :ivar level: 权限级别
    :ivar purpose: 令牌用途
    :ivar agent_channel: Agent 渠道绑定（保留字段）
    :ivar agent_channel_user: Agent 渠道用户绑定（保留字段）
    :ivar agent_authorization_id: 渠道授权身份（保留字段）
    :ivar agent_operation: 受控操作（保留字段）
    :ivar agent_method: 内部请求方法（保留字段）
    :ivar agent_path: 内部请求路径（保留字段）
    """

    sub: Optional[int] = Field(default=1, description="用户ID")
    username: Optional[str] = Field(default="admin", description="用户名")
    super_user: Optional[bool] = Field(default=True, description="超级用户")
    level: Optional[int] = Field(default=1, description="权限级别")
    purpose: Optional[str] = Field(default="authentication", description="令牌用途")
    agent_channel: Optional[str] = Field(default=None, description="Agent 渠道绑定")
    agent_channel_user: Optional[str] = Field(default=None, description="Agent 渠道用户绑定")
    agent_authorization_id: Optional[str] = Field(default=None, description="渠道授权身份")
    agent_operation: Optional[str] = Field(default=None, description="受控操作")
    agent_method: Optional[str] = Field(default=None, description="内部请求方法")
    agent_path: Optional[str] = Field(default=None, description="内部请求路径")


def default_admin_payload() -> TokenPayload:
    """
    构造默认管理员载荷。

    :return: sub=1、username=admin、super_user=True 的载荷
    """
    return TokenPayload()
