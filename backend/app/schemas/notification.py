"""
通知渠道能力与 API 输出模型。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Annotated as _Annotated
from typing import Any, Dict, List, Literal, Optional, Set
from typing import Union as _Union

from pydantic import AfterValidator as _AfterValidator
from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator
from pydantic import model_validator as _model_validator
from pydantic.json_schema import SkipJsonSchema as _SkipJsonSchema

from app.schemas.common import JsonData
from app.schemas.types import ContentType, NotificationChannel


def parse_notification_template_key(value: str) -> tuple[ContentType, None]:
    """
    校验通知模板键，仅接受现存通知场景。

    :param value: 通知场景值
    :return: 通知场景及空的兼容第二项
    :raises ValueError: 场景未知
    """
    try:
        return ContentType(value), None
    except ValueError as error:
        raise ValueError("通知模板键必须是既有通知场景") from error


def _validate_notification_template_key(value: str) -> str:
    """
    供请求模型校验模板键，原样返回合法值。
    """
    parse_notification_template_key(value)
    return value


NotificationTemplateKey = _Annotated[str, _AfterValidator(_validate_notification_template_key)]


class NotificationTextFormat(str, Enum):
    """通知正文语法枚举，值与 app.foundation.text.render_notification 对齐。"""

    MARKDOWN = "markdown"
    CARD_MARKDOWN = "card_markdown"
    MRKDWN = "mrkdwn"
    RICH_HTML = "rich_html"
    PLAIN = "plain"


class ChannelCapability(str, Enum):
    """通知渠道能力标识。"""

    BUTTONS = "buttons"
    CALLBACKS = "callbacks"
    MARKDOWN = "markdown"
    EDITING = "editing"
    IMAGES = "images"
    NATIVE_IMAGES = "native_images"
    FILE_SENDING = "file_sending"
    PROCESSING_STATUS = "processing_status"


@dataclass(frozen=True)
class ChannelCapabilities:
    """单个通知渠道的能力快照。"""

    capabilities: Set[ChannelCapability] = field(default_factory=set)
    max_button_text_length: int = 32
    max_buttons_per_row: int = 3
    notification_text_bytes: int = 4096
    text_format: Optional[NotificationTextFormat] = None


class ChannelCapabilityManager:
    """通知渠道能力查询入口（保留默认保守能力声明）。"""

    _DEFAULTS: Dict[NotificationChannel, ChannelCapabilities] = {
        NotificationChannel.Telegram: ChannelCapabilities(
            capabilities={
                ChannelCapability.BUTTONS,
                ChannelCapability.CALLBACKS,
                ChannelCapability.MARKDOWN,
                ChannelCapability.EDITING,
                ChannelCapability.IMAGES,
                ChannelCapability.NATIVE_IMAGES,
                ChannelCapability.FILE_SENDING,
                ChannelCapability.PROCESSING_STATUS,
            },
            max_button_text_length=64,
            max_buttons_per_row=4,
            notification_text_bytes=4096,
            text_format=NotificationTextFormat.RICH_HTML,
        ),
        NotificationChannel.Feishu: ChannelCapabilities(
            capabilities={
                ChannelCapability.BUTTONS,
                ChannelCapability.CALLBACKS,
                ChannelCapability.MARKDOWN,
                ChannelCapability.IMAGES,
                ChannelCapability.NATIVE_IMAGES,
            },
            notification_text_bytes=4096,
            text_format=NotificationTextFormat.CARD_MARKDOWN,
        ),
        NotificationChannel.Slack: ChannelCapabilities(
            capabilities={
                ChannelCapability.BUTTONS,
                ChannelCapability.CALLBACKS,
                ChannelCapability.MARKDOWN,
                ChannelCapability.IMAGES,
                ChannelCapability.FILE_SENDING,
            },
            notification_text_bytes=4096,
            text_format=NotificationTextFormat.MRKDWN,
        ),
        NotificationChannel.Discord: ChannelCapabilities(
            capabilities={
                ChannelCapability.BUTTONS,
                ChannelCapability.CALLBACKS,
                ChannelCapability.MARKDOWN,
                ChannelCapability.IMAGES,
                ChannelCapability.FILE_SENDING,
            },
            notification_text_bytes=4096,
            text_format=NotificationTextFormat.MARKDOWN,
        ),
    }

    @classmethod
    def get_capabilities(cls, channel: Optional[NotificationChannel]) -> Optional[ChannelCapabilities]:
        if channel is None:
            return None
        return cls._DEFAULTS.get(channel, ChannelCapabilities())

    @classmethod
    def supports_capability(cls, channel: Optional[NotificationChannel], capability: ChannelCapability) -> bool:
        caps = cls.get_capabilities(channel)
        return bool(caps and capability in caps.capabilities)

    @classmethod
    def supports_buttons(cls, channel: Optional[NotificationChannel]) -> bool:
        return cls.supports_capability(channel, ChannelCapability.BUTTONS)

    @classmethod
    def supports_callbacks(cls, channel: Optional[NotificationChannel]) -> bool:
        return cls.supports_capability(channel, ChannelCapability.CALLBACKS)

    @classmethod
    def supports_markdown(cls, channel: Optional[NotificationChannel]) -> bool:
        return cls.supports_capability(channel, ChannelCapability.MARKDOWN)

    @classmethod
    def supports_editing(cls, channel: Optional[NotificationChannel]) -> bool:
        return cls.supports_capability(channel, ChannelCapability.EDITING)

    @classmethod
    def get_max_button_text_length(cls, channel: Optional[NotificationChannel]) -> int:
        caps = cls.get_capabilities(channel)
        return caps.max_button_text_length if caps else 32

    @classmethod
    def get_max_buttons_per_row(cls, channel: Optional[NotificationChannel]) -> int:
        caps = cls.get_capabilities(channel)
        return caps.max_buttons_per_row if caps else 3

    @classmethod
    def get_notification_text_format(
        cls,
        channel: Optional[NotificationChannel],
        config: Optional[dict[str, object]] = None,
    ) -> Optional[NotificationTextFormat]:
        caps = cls.get_capabilities(channel)
        return caps.text_format if caps else None


class _PermissiveModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class NotificationTemplate(_PermissiveModel):
    title: Optional[str] = None
    text: Optional[str] = None
    rich_message: Optional[str] = None


class NotificationTemplateDefaults(_PermissiveModel):
    defaults: Dict[str, Any] = Field(default_factory=dict)


class TemplateDiagnostic(_PermissiveModel):
    field: str = ""
    message: str = ""
    code: Optional[str] = None
    line: Optional[int] = None
    column: Optional[int] = None


class TemplateContextOption(_PermissiveModel):
    label: str = ""
    value: Any = None
    description: Optional[str] = None


class TemplateContextSelection(_PermissiveModel):
    source: Optional[str] = None
    id: Optional[str] = None
    overrides: Dict[str, Any] = Field(default_factory=dict)


class TemplateContextDescription(_PermissiveModel):
    key: str = ""
    variables: List[str] = Field(default_factory=list)
    sample: Dict[str, Any] = Field(default_factory=dict)


class TemplateContextOptions(_PermissiveModel):
    options: List[TemplateContextOption] = Field(default_factory=list)


class TemplatePreviewRequest(_PermissiveModel):
    key: Optional[str] = None
    template: Optional[NotificationTemplate] = None
    context: Optional[TemplateContextSelection] = None
    channel: Optional[str] = None


class TemplateRenderedMessage(_PermissiveModel):
    title: Optional[str] = None
    text: Optional[str] = None
    rich_message: Optional[str] = None
    channel: Optional[str] = None
    text_format: Optional[str] = None


class TemplatePreviewResponse(_PermissiveModel):
    rendered: Optional[TemplateRenderedMessage] = None
    diagnostics: List[TemplateDiagnostic] = Field(default_factory=list)
    variables: List[str] = Field(default_factory=list)


class TemplateTestRequest(_PermissiveModel):
    key: Optional[str] = None
    template: Optional[NotificationTemplate] = None
    context: Optional[TemplateContextSelection] = None
    channel: Optional[str] = None
    config_id: Optional[str] = None


class TemplateTestResponse(_PermissiveModel):
    success: bool = False
    message: str = ""
    diagnostics: List[TemplateDiagnostic] = Field(default_factory=list)
