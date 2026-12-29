"""
通知渠道能力与 API 输出模型。
"""

from dataclasses import dataclass
from enum import Enum
from typing import Annotated as _Annotated
from typing import Dict, Literal, Optional, Set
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
