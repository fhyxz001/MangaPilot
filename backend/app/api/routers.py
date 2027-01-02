"""
集中登记领域路由的前缀和标签，供 API 入口按需挂载。

MangaPilot 第一批去除后仅保留：用户（默认管理员桩）、站点、消息、Webhook、
资源搜索、下载历史、规则、系统、GitHub 查询、通知、Widget、下载、
仪表盘、存储与种子。认证/插件/订阅/影视/音乐/工作流/媒体整理及
旧 Agent/MCP/LLM 路由均已摘除；书库专用 MCP 单独鉴权、默认关闭。
"""

from typing import NamedTuple

from fastapi import APIRouter

from app.api.endpoints import (
    dashboard,
    doujin,
    doujin_eh,
    doujin_library,
    download,
    github,
    history,
    manga,
    manga_mcp,
    message,
    notification,
    novel,
    rule,
    search,
    site,
    storage,
    system,
    torrent,
    user,
    webhook,
    widget,
)


class RouterSpec(NamedTuple):
    """
    声明一个 v1 端点路由器及其公开路径元数据。

    :param router: 领域端点原始路由器
    :param prefix: 相对 v1 根路径的挂载前缀
    :param tags: 追加到 OpenAPI 操作中的分类标签
    """

    router: APIRouter
    prefix: str
    tags: tuple[str, ...]


API_V1_ROUTER_SPECS: tuple[RouterSpec, ...] = (
    RouterSpec(user.router, "/user", ("user",)),
    RouterSpec(site.router, "/site", ("site",)),
    RouterSpec(message.router, "/message", ("message",)),
    RouterSpec(webhook.router, "/webhook", ("webhook",)),
    RouterSpec(search.router, "/search", ("search",)),
    RouterSpec(history.router, "/history", ("history",)),
    RouterSpec(manga.router, "/manga", ("manga",)),
    RouterSpec(manga_mcp.router, "/manga-mcp", ("manga-mcp",)),
    RouterSpec(doujin.router, "/doujin", ("doujin",)),
    RouterSpec(doujin_library.router, "/doujin", ("doujin",)),
    RouterSpec(doujin_eh.router, "/doujin", ("doujin",)),
    RouterSpec(novel.router, "/novel", ("novel",)),
    RouterSpec(rule.router, "/rule", ("rule",)),
    RouterSpec(system.router, "/system", ("system",)),
    RouterSpec(github.router, "/github", ("github",)),
    RouterSpec(notification.router, "/notification", ("notification",)),
    RouterSpec(widget.router, "/widget", ("widget",)),
    RouterSpec(download.router, "/download", ("download",)),
    RouterSpec(dashboard.router, "/dashboard", ("dashboard",)),
    RouterSpec(storage.router, "/storage", ("storage",)),
    RouterSpec(torrent.router, "/torrent", ("torrent",)),
)
