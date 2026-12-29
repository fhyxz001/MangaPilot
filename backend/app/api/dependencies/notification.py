"""
通知模板管理用例的请求级依赖装配。
"""

from fastapi import Depends

from app.api.dependencies.history import get_history_query_service
from app.application.history import HistoryQueryService
from app.application.messaging.template.preview import NotificationTemplatePreviewService
from app.startup.composition.system import compose_notification_template_preview_service


def get_notification_template_preview_service(
    history: HistoryQueryService = Depends(get_history_query_service),
) -> NotificationTemplatePreviewService:
    """
    复用下载历史查询端口构造请求级模板预览服务。

    :param history: 下载历史查询用例
    :return: 请求级通知模板预览和试发服务
    """
    return compose_notification_template_preview_service(history=history)
