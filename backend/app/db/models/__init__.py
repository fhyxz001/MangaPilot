"""
ORM 模型的惰性兼容导出与显式注册入口。
"""

from importlib import import_module
from typing import Any

from . import _identity  # noqa: F401  注册全局媒体身份写入不变量

_MODEL_EXPORTS = {
    "AgentChat": ("app.db.models.agentchat", "AgentChat"),
    "AgentInvocation": ("app.db.models.agentinvocation", "AgentInvocation"),
    "AgentTask": ("app.db.models.agenttask", "AgentTask"),
    "AgentTaskRun": ("app.db.models.agenttaskrun", "AgentTaskRun"),
    "DownloadFailure": ("app.db.models.downloadfailure", "DownloadFailure"),
    "DownloadFiles": ("app.db.models.downloadhistory", "DownloadFiles"),
    "DownloadHistory": ("app.db.models.downloadhistory", "DownloadHistory"),
    "DownloadPending": ("app.db.models.downloadpending", "DownloadPending"),
    "MangaIngestRecord": ("app.db.models.manga", "MangaIngestRecord"),
    "MangaTask": ("app.db.models.manga", "MangaTask"),
    "MangaHistory": ("app.db.models.manga", "MangaHistory"),
    "MangaItem": ("app.db.models.manga", "MangaItem"),
    "MangaSeries": ("app.db.models.manga", "MangaSeries"),
    "McpApiKey": ("app.db.models.mcpkey", "McpApiKey"),
    "Message": ("app.db.models.message", "Message"),
    "OutboxMessage": ("app.db.models.outbox", "OutboxMessage"),
    "Site": ("app.db.models.site", "Site"),
    "SiteIcon": ("app.db.models.siteicon", "SiteIcon"),
    "SiteStatistic": ("app.db.models.sitestatistic", "SiteStatistic"),
    "SiteUserData": ("app.db.models.siteuserdata", "SiteUserData"),
    "SystemConfig": ("app.db.models.systemconfig", "SystemConfig"),
    "WidgetRegistration": ("app.db.models.widget", "WidgetRegistration"),
}


def load_all_models() -> None:
    """
    显式导入全部 ORM 模型，供建表和 Alembic 元数据收集使用。
    """
    import_module("app.db.models.webpush")
    import_module("app.db.models.downloadtask")
    for module_name, _ in dict.fromkeys(_MODEL_EXPORTS.values()):
        import_module(module_name)


def __getattr__(name: str) -> Any:
    """
    按需解析旧模型包级导出，并缓存模型类。
    """
    contract = _MODEL_EXPORTS.get(name)
    if contract is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, symbol_name = contract
    value = getattr(import_module(module_name), symbol_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """
    返回模型包的兼容公开面。
    """
    return sorted({*globals(), *_MODEL_EXPORTS, "load_all_models"})


__all__ = [*_MODEL_EXPORTS, "load_all_models"]
