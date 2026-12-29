"""
调度器由启动组合根注入的业务能力。
"""

from dataclasses import dataclass
from typing import Any, Callable

from app.schemas.message import Message

JobCallable = Callable[..., Any]


@dataclass(frozen=True, slots=True)
class SchedulerServices:
    """
    保存任务目录所需的已装配业务 callable。

    :param sync_cookies: 同步站点 Cookie 的任务入口
    :param clear_cache: 清理过期缓存的任务入口
    :param cleanup_data: 清理保留期外数据的任务入口
    :param run_modules: 执行模块定时任务的入口
    :param get_wallpapers: 获取并缓存壁纸的任务入口
    :param refresh_site_data: 刷新站点资料的任务入口
    :param put_message: 将消息放入异步队列的任务入口
    :param post_message: 发送指定消息的任务入口
    :param clear_wallpaper_cache: 可选的壁纸缓存清理入口；None 表示未装配
    """

    sync_cookies: JobCallable
    clear_cache: JobCallable
    cleanup_data: JobCallable
    run_modules: JobCallable
    get_wallpapers: JobCallable
    refresh_site_data: JobCallable
    put_message: JobCallable
    post_message: Callable[[Message], Any]
    clear_wallpaper_cache: Callable[[], None] | None = None
