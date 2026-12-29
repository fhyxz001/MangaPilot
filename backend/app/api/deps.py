"""
FastAPI 依赖兼容聚合入口。

新代码按领域从 ``app.api.dependencies`` 导入；本模块只保留现存依赖的历史名字。
"""

from app.api.dependencies.agent import (
    get_agent_chat_service,
    get_message_query_service,
)
from app.api.dependencies.auth import (
    get_current_active_manage_user,
    get_current_active_manage_user_async,
    get_current_active_superuser,
    get_current_active_superuser_async,
    get_current_active_user,
    get_current_active_user_async,
    get_current_user,
    get_current_user_async,
)
from app.api.dependencies.history import (
    get_dashboard_query_service,
    get_download_history_mutation_command,
    get_history_query_service,
)
from app.api.dependencies.site import (
    get_site_mutation_command,
    get_site_query_service,
    get_site_sync_query_service,
)

__all__ = [
    "get_agent_chat_service",
    "get_current_active_manage_user",
    "get_current_active_manage_user_async",
    "get_current_active_superuser",
    "get_current_active_superuser_async",
    "get_current_active_user",
    "get_current_active_user_async",
    "get_current_user",
    "get_current_user_async",
    "get_dashboard_query_service",
    "get_download_history_mutation_command",
    "get_history_query_service",
    "get_message_query_service",
    "get_site_mutation_command",
    "get_site_query_service",
    "get_site_sync_query_service",
]
