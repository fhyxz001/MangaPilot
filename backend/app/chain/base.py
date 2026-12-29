"""
业务处理链的运行依赖装配、模块调度与通用协作能力。
"""

from __future__ import annotations

import json
import pickle
import traceback
from abc import ABCMeta
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Set, Tuple, Union, cast

from app.application.chain.context import ChainRuntimeContext, get_chain_runtime_context
from app.application.configuration import (
    ChainRuntimeConfig,
    get_chain_runtime_config_snapshot,
)
from app.chain._messaging import MessageProcessingMixin, NotificationMixin
from app.chain._recognition import RecognitionMixin
from app.domain.context import Context, MediaInfo, TorrentInfo
from app.domain.meta.metabase import MetaBase
from app.runtime.locks import downloader_task_locks
from app.runtime.log import logger
from app.schemas.download import PendingDownloadCheckResult
from app.schemas.exception import BusinessRejectedError, NotificationDeliveryError, RateLimitExceededException
from app.schemas.file import FileItem
from app.schemas.event import WebhookEventInfo
from app.schemas.message import IncomingMessage, Message
from app.schemas.download import DownloaderFile, DownloaderTorrent
from app.schemas.types import (
    EventType,
    MediaImageType,
    MediaSourceSelection,
    MediaType,
    TorrentStatus,
)

if TYPE_CHECKING:
    from app.domain import torrent as torrent_rules


# 同一任务结果的同类渠道故障每天提示一次，发送尝试和日志不受影响。
_TASK_DELIVERY_ERROR_TTL_SECONDS = 24 * 60 * 60


class ChainBase(RecognitionMixin, MessageProcessingMixin, NotificationMixin, metaclass=ABCMeta):
    """
    处理链基类。

    具体模块遵守各门面声明的输入与返回契约；按名称动态分发后在门面边界恢复静态类型。
    """

    def __init__(self, runtime_context: Optional[ChainRuntimeContext] = None) -> None:
        """
        公共初始化；未显式传入上下文时继续使用兼容运行时 能力提供方。
        """
        context = runtime_context or get_chain_runtime_context()
        self.modulemanager = context.module_manager
        self.eventmanager = context.event_manager
        self.messageoper = context.message_oper
        self.messagehelper = context.message_helper
        self.pluginmanager = context.plugin_manager
        self.filecache = context.file_cache
        self.async_filecache = context.async_file_cache
        self.site_repository = context.site_repository
        self.rule_group_mutation_scope = context.rule_group_mutation_scope
        self.site_reference_mutation_scope = context.site_reference_mutation_scope
        self.download_history_repository = context.download_history_repository
        self.download_failure_repository = context.download_failure_repository
        self.download_pending_repository = context.download_pending_repository
        self.user_repository = context.user_repository
        # 已去除功能的兼容属性（恒 None，调用方应已摘除分支）
        self.classification_service = None
        self.transfer_history_repository = None
        self._runtime_config_provider = context.configuration_provider
        self._runtime_config = context.configuration
        self.stop_state = context.stop_state
        self.system_service = context.system_service
        self.durable_event_writer = context.durable_event_writer
        self._module_dispatcher = context.module_dispatcher_factory(
            module_catalog=self.modulemanager,
            plugin_catalog=self.pluginmanager,
            plugin_error_handler=self.__handle_plugin_error,
            system_error_handler=self.__handle_system_error,
            rate_limit_handler=self.__handle_rate_limit_error,
        )
        self.messagequeue = context.message_queue.bind(self.run_module)

    @property
    def runtime_config(self) -> ChainRuntimeConfig:
        """
        返回当前运行配置；显式注入实例仍保留稳定快照语义。
        """
        provider = cast(
            Optional[Callable[[], ChainRuntimeConfig]],
            getattr(self, "_runtime_config_provider", None),
        )
        if provider is not None:
            return provider()
        configuration = cast(
            Optional[ChainRuntimeConfig],
            getattr(self, "_runtime_config", None),
        )
        if configuration is None:
            return get_chain_runtime_config_snapshot()
        return configuration

    @runtime_config.setter
    def runtime_config(self, configuration: ChainRuntimeConfig) -> None:
        """
        保存显式注入的 Chain 配置快照并停止自动配置读取。
        """
        self._runtime_config_provider = None
        self._runtime_config = configuration

    def _decode_cache(self, _filename: str, content: bytes) -> Any:
        """
        解码链使用的缓存，默认保持通用的 pickle 格式。

        :param _filename: 缓存键，允许业务链识别自己的格式
        :param content: 缓存后端返回的字节
        :return: 已解码的缓存值
        """
        return pickle.loads(content)

    def _encode_cache(self, _filename: str, cache: Any) -> bytes:
        """
        编码链使用的缓存，默认保持通用的 pickle 格式。

        :param _filename: 缓存键，允许业务链识别自己的格式
        :param cache: 待保存的业务数据
        :return: 写入缓存后端的字节
        """
        return pickle.dumps(cache)

    def load_cache(self, filename: str) -> Any:
        """
        从同步缓存后端读取并解码业务数据。

        :param filename: 缓存键
        :return: 缓存值；未找到或解码失败时返回 None
        """
        content = self.filecache.get(filename)
        if not content:
            return None
        try:
            return self._decode_cache(filename, content)
        except Exception as err:
            logger.error(f"加载缓存 {filename} 出错：{str(err)}")
            return None

    async def async_load_cache(self, filename: str) -> Any:
        """
        从异步缓存后端读取并解码业务数据。

        :param filename: 缓存键
        :return: 缓存值；未找到或解码失败时返回 None
        """
        content = await self.async_filecache.get(filename)
        if not content:
            return None
        try:
            return self._decode_cache(filename, content)
        except Exception as err:
            logger.error(f"异步加载缓存 {filename} 出错：{str(err)}")
            return None

    async def async_save_cache(self, cache: Any, filename: str, *, strict: bool = False) -> None:
        """
        异步保存缓存，默认保留失败日志合同。

        :param cache: 待序列化的业务快照
        :param filename: 目标缓存键
        :param strict: 为True时向需要确认落盘的用例传播失败
        """
        try:
            await self.async_filecache.set(filename, self._encode_cache(filename, cache))
        except Exception as err:
            logger.error(f"异步保存缓存 {filename} 出错：{str(err)}")
            if strict:
                raise
            return

    def save_cache(self, cache: Any, filename: str, *, strict: bool = False) -> None:
        """
        保存同步缓存，默认保留旧调用的失败日志合同。

        :param cache: 待序列化的业务快照
        :param filename: 目标缓存键
        :param strict: 为 True 时向需要确认保存的用例传播失败
        """
        try:
            self.filecache.set(filename, self._encode_cache(filename, cache))
        except Exception as err:
            logger.error(f"保存缓存 {filename} 出错：{str(err)}")
            if strict:
                raise
            return

    def remove_cache(self, filename: str) -> None:
        """
        删除缓存，同时删除Redis和本地缓存
        """
        self.filecache.delete(filename)

    async def async_remove_cache(self, filename: str) -> None:
        """
        异步删除缓存，同时删除Redis和本地缓存
        """
        await self.async_filecache.delete(filename)

    def __handle_plugin_error(self, err: Exception, plugin_id: str, plugin_name: str, method: str, **kwargs: Any) -> None:
        """
        处理插件模块执行错误，通知保留调用位置和异常原因，完整堆栈写入日志与事件。
        """
        if kwargs.get("raise_exception"):
            raise err
        logger.error(f"运行插件 {plugin_id} 模块 {method} 出错：{str(err)}\n{traceback.format_exc()}")
        self.messagehelper.put(
            title=f"{plugin_name} 运行失败",
            message=f"{plugin_id}.{method}：{str(err).strip() or type(err).__name__}",
            role="plugin",
            level="error",
        )
        self.eventmanager.send_event(
            EventType.SystemError,
            {
                "type": "plugin",
                "plugin_id": plugin_id,
                "plugin_name": plugin_name,
                "plugin_method": method,
                "error": str(err),
                "traceback": traceback.format_exc(),
            },
        )

    def __handle_system_error(self, err: Exception, module_id: str, module_name: str, method: str, **kwargs: Any) -> None:
        """
        处理系统模块执行错误，通知保留调用位置和异常原因，完整堆栈写入日志与事件。
        """
        if isinstance(err, BusinessRejectedError):
            logger.info(f"模块 {module_id}.{method} 拒绝处理：{str(err)}")
            return
        message = kwargs.get("message")
        if (
            isinstance(err, NotificationDeliveryError) and isinstance(message, Message)
            and message.delivery_kind == "task_result"
        ):
            self._report_task_delivery_failure(err, message, module_id, module_name, method)
            if kwargs.get("raise_exception"):
                raise err
            return
        if kwargs.get("raise_exception"):
            raise err
        logger.error(f"运行模块 {module_id}.{method} 出错：{str(err)}\n{traceback.format_exc()}")
        self.messagehelper.put(
            title=f"{module_name}运行失败",
            message=f"{module_id}.{method}：{str(err).strip() or type(err).__name__}",
            role="system",
            level="error",
        )
        self.eventmanager.send_event(
            EventType.SystemError,
            {
                "type": "module",
                "module_id": module_id,
                "module_name": module_name,
                "module_method": method,
                "error": str(err),
                "traceback": traceback.format_exc(),
            },
        )

    def _report_task_delivery_failure(
        self, error: NotificationDeliveryError, message: Message,
        module_id: str, module_name: str, method: str,
    ) -> None:
        """
        保留每次任务结果投递失败日志，相同连接、收件人、结果标题及原因在一天内提示一次。

        仅合并通知中心提示，不重新发送、不回退目标，也不广播任务执行错误。
        """
        logger.warning(f"定时任务结果投递失败：{module_id}.{method}：{error}")
        key = json.dumps([
            "task_delivery_failure", module_id, method, message.channel, message.source,
            message.delivery_connection, message.userid, message.task_recipient, message.title, str(error),
        ], ensure_ascii=False, default=str)
        self.messagehelper.put(
            title=f"{module_name}投递失败",
            message=f"{module_id}.{method}：{error}",
            role="system", level="warning", dedup_key=key, dedup_ttl=_TASK_DELIVERY_ERROR_TTL_SECONDS,
        )

    @staticmethod
    def __handle_rate_limit_error(
        err: RateLimitExceededException, source_type: str, source_id: str, method: str, **kwargs: Any
    ) -> None:
        """
        处理本地限流跳过，避免预期的限流状态进入系统错误告警。
        """
        if kwargs.get("raise_exception"):
            raise err
        logger.info(f"{source_type} {source_id}.{method} 已限流，跳过执行：{str(err)}")

    def run_module(
        self,
        method: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """
        运行包含该方法的所有模块，然后返回结果
        当kwargs包含命名参数raise_exception时，如模块方法抛出异常且raise_exception为True，则同步抛出异常

        :param method: 模块方法名称
        """
        return self._module_dispatcher.dispatch(method, *args, **kwargs)

    def run_module_strict(
        self,
        method: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """
        运行模块并传播 能力提供方 异常，供必须区分空结果与查询失败的能力使用。
        """
        return self._module_dispatcher.dispatch_strict(method, *args, **kwargs)

    def prepare_notification_parts(self, message: Message) -> None:
        """
        在收集清单的上下文中调用宿主通知提供方。
        """
        self.deliver_host_notification(message)

    def prepare_notification_plugins(self, message: Message) -> bool:
        """
        插件已去除，通知恒由宿主继续处理。

        :param message: 当前路由消息
        :return: 恒 True，继续宿主预检与发送
        """
        return True

    def deliver_host_notification(self, message: Message) -> Any:
        """
        执行宿主通知提供方。

        :param message: 本次路由的通知
        :return: 宿主提供方的聚合结果
        """
        return self._module_dispatcher.execute_system_modules("post_message", None, message=message, strict_errors=True)

    async def async_run_module(
        self,
        method: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """
        异步运行包含该方法的所有模块，然后返回结果
        当kwargs包含命名参数raise_exception时，如模块方法抛出异常且raise_exception为True，则同步抛出异常
        支持异步和同步方法的混合调用

        :param method: 模块方法名称
        """
        return await self._module_dispatcher.async_dispatch(
            method,
            *args,
            **kwargs,
        )
















    def message_parser(self, source: str, body: Any, form: Any, args: Any) -> Optional[IncomingMessage]:
        """
        解析消息内容，返回字典，注意以下约定值：
        userid: 用户ID
        username: 用户名
        text: 内容

        :param source: 消息来源（渠道配置名称）
        :param body: 请求体
        :param form: 表单
        :param args: 参数
        :return: 消息渠道、消息内容
        """
        return cast(Optional[IncomingMessage], self.run_module("message_parser", source=source, body=body, form=form, args=args))

    def webhook_parser(self, body: Any, form: Any, args: Any) -> Optional[WebhookEventInfo]:
        """
        解析Webhook报文体

        :param body:  请求体
        :param form:  请求表单
        :param args:  请求参数
        :return: 字典，解析为消息时需要包含：title、text、image
        """
        return cast(Optional[WebhookEventInfo], self.run_module("webhook_parser", body=body, form=form, args=args))







    def get_search_page_size(
        self,
        site: dict[str, Any],
        keyword: Optional[str] = None,
    ) -> Optional[int]:
        """
        获取站点搜索单页容量；返回 None 表示当前搜索入口不支持可靠翻页。
        """
        return cast(Optional[int], self.run_module("get_search_page_size", site=site, keyword=keyword))

    def search_torrents(
        self,
        site: dict[str, Any],
        keyword: str,
        mtype: Optional[MediaType] = None,
        page: Optional[int] = 0,
    ) -> List[TorrentInfo]:
        """
        搜索一个站点的种子资源

        :param site:  站点
        :param keyword:  搜索关键词
        :param mtype:  媒体类型
        :param page:  页码
        :reutrn: 资源列表
        """
        return cast(List[TorrentInfo], self.run_module("search_torrents", site=site, keyword=keyword, mtype=mtype, page=page))


    def search_plugin_torrents(
        self,
        keyword: str,
        mtype: Optional[MediaType] = None,
        page: Optional[int] = 0,
    ) -> List[TorrentInfo]:
        """
        插件资源源已去除，恒返回空列表。
        """
        return []

    def search_site_torrents(
        self,
        site: dict[str, Any],
        keyword: str,
        mtype: Optional[MediaType] = None,
        page: Optional[int] = 0,
    ) -> List[TorrentInfo]:
        """
        仅搜索指定站点索引器。
        """
        return (
            self._module_dispatcher.execute_system_modules(
                "search_torrents", None, site=site, keyword=keyword, mtype=mtype, page=page
            )
            or []
        )


    async def async_search_torrents(
        self,
        site: dict[str, Any],
        keyword: str,
        mtype: Optional[MediaType] = None,
        page: Optional[int] = 0,
    ) -> List[TorrentInfo]:
        """
        异步搜索一个站点的种子资源

        :param site:  站点
        :param keyword:  搜索关键词
        :param mtype:  媒体类型
        :param page:  页码
        :reutrn: 资源列表
        """
        return cast(List[TorrentInfo], await self.async_run_module("async_search_torrents", site=site, keyword=keyword, mtype=mtype, page=page))


    async def async_search_plugin_torrents(
        self,
        keyword: str,
        mtype: Optional[MediaType] = None,
        page: Optional[int] = 0,
    ) -> List[TorrentInfo]:
        """
        插件资源源已去除，恒返回空列表（异步版本）。
        """
        return []

    async def async_search_site_torrents(
        self,
        site: dict[str, Any],
        keyword: str,
        mtype: Optional[MediaType] = None,
        page: Optional[int] = 0,
    ) -> List[TorrentInfo]:
        """
        异步搜索指定站点索引器。
        """
        return (
            await self._module_dispatcher.async_execute_system_modules(
                "async_search_torrents", None, site=site, keyword=keyword, mtype=mtype, page=page
            )
            or []
        )


    def refresh_torrents(
        self,
        site: dict[str, Any],
        keyword: Optional[str] = None,
        cat: Optional[str] = None,
        page: Optional[int] = 0,
        mtype: Optional[MediaType] = None,
    ) -> List[TorrentInfo]:
        """
        获取站点最新一页的种子，多个站点需要多线程处理

        :param site:  站点
        :param keyword:  标题
        :param cat:  分类
        :param page:  页码
        :param mtype: 媒体类型
        :reutrn: 种子资源列表
        """
        return cast(List[TorrentInfo], self.run_module("refresh_torrents", site=site, keyword=keyword, cat=cat, page=page, mtype=mtype))

    async def async_refresh_torrents(
        self,
        site: dict[str, Any],
        keyword: Optional[str] = None,
        cat: Optional[str] = None,
        page: Optional[int] = 0,
        mtype: Optional[MediaType] = None,
    ) -> List[TorrentInfo]:
        """
        异步获取站点最新一页的种子，多个站点需要多线程处理

        :param site:  站点
        :param keyword:  标题
        :param cat:  分类
        :param page:  页码
        :param mtype: 媒体类型
        :reutrn: 种子资源列表
        """
        return cast(List[TorrentInfo], await self.async_run_module(
            "async_refresh_torrents", site=site, keyword=keyword, cat=cat, page=page, mtype=mtype
        ))

    def filter_torrents(
        self,
        rule_groups: List[str],
        torrent_list: List[TorrentInfo],
        mediainfo: Optional[MediaInfo] = None,
    ) -> List[TorrentInfo]:
        """
        过滤种子资源

        :param rule_groups:  过滤规则组名称列表
        :param torrent_list:  资源列表
        :param mediainfo:  识别的媒体信息
        :return: 过滤后的资源列表，添加资源优先级
        """
        # 基础链随进程启动，规则解析依赖仅在实际过滤时加载。
        from app.application.rules import filter_dispatch_scope

        with filter_dispatch_scope():
            return cast(List[TorrentInfo], self.run_module(
                "filter_torrents",
                rule_groups=rule_groups,
                torrent_list=torrent_list,
                mediainfo=mediainfo,
            ))

    def download(
        self,
        content: Union[Path, str, bytes],
        download_dir: Path,
        cookie: Optional[str],
        episodes: Optional[Set[int]] = None,
        category: Optional[str] = None,
        label: Optional[str] = None,
        downloader: Optional[str] = None,
        custom_words: Optional[str] = None,
        episode_selection: Optional[torrent_rules.EpisodeSelection] = None,
        confirmed_selection: Optional[torrent_rules.ConfirmedSelection] = None,
        user_specified: bool = False,
    ) -> Optional[Tuple[Optional[str], Optional[str], Optional[str], str]]:
        """
        根据种子文件，选择并添加下载任务

        :param content:  种子文件地址或者磁力链接或者种子内容
        :param download_dir:  下载目录
        :param cookie: 下载种子所需的站点 Cookie
        :param episodes:  需要下载的集数
        :param category:  种子分类
        :param label:  标签
        :param downloader:  下载器
        :param custom_words: 来源识别词，选集须与解析采用相同规则
        :param episode_selection: 目标季与已确认的原始集号对应关系，旧模块可不接收
        :param confirmed_selection: MP 此前在同一种子上确认选中过的文件（按下载器分开），用于识别被别人取消的文件；
            None 表示没有下载历史，旧模块可不接收
        :param user_specified: 用户明确指定了这个种子：同一 hash 已存在时重新选中被取消的目标，任务已暂停且目标
            未下完时恢复任务；旧模块可不接收
        :return: 下载器名称、种子Hash、种子文件布局、错误原因
        """
        return cast(Optional[Tuple[Optional[str], Optional[str], Optional[str], str]], self.run_module(
            "download",
            content=content,
            download_dir=download_dir,
            cookie=cookie,
            episodes=episodes,
            category=category,
            label=label,
            downloader=downloader,
            custom_words=custom_words,
            episode_selection=episode_selection,
            confirmed_selection=confirmed_selection,
            user_specified=user_specified,
        ))

    def confirm_pending_download(
        self,
        hashes: List[str],
        downloader: Optional[str] = None,
        episodes: Optional[Set[int]] = None,
        custom_words: Optional[str] = None,
        episode_selection: Optional[torrent_rules.EpisodeSelection] = None,
        confirmed_selection: Optional[torrent_rules.ConfirmedSelection] = None,
        user_specified: bool = False,
    ) -> Optional[PendingDownloadCheckResult]:
        """
        按已知种子哈希向下载器核对一笔已受理但尚未确认的下载提交，并在任务可见后完成必要收尾。

        :param hashes: 由种子内容解析出的已知小写 v1/v2 哈希列表
        :param downloader: 受理或请求指向的下载器名称；省略时核对默认下载器
        :param episodes: 本次提交的目标集数集合；非空时在任务出现后补做选集或已有任务核验
        :param custom_words: 来源识别词，用于与首次提交保持一致的选集解析
        :param episode_selection: 冻结的目标季与季集映射
        :param confirmed_selection: MP 此前在同一种子上确认选中过的文件记录
        :param user_specified: 是否为用户明确指定的种子
        :return: 下载器核对结果；不支持该能力的下载器返回 None
        """
        return cast(Optional[PendingDownloadCheckResult], self.run_module(
            "confirm_pending_download",
            hashes=hashes,
            downloader=downloader,
            episodes=episodes,
            custom_words=custom_words,
            episode_selection=episode_selection,
            confirmed_selection=confirmed_selection,
            user_specified=user_specified,
        ))

    def download_added(
        self,
        context: Context,
        download_dir: Path,
        torrent_content: Optional[Union[str, bytes]] = None,
    ) -> None:
        """
        添加下载任务成功后的模块附加处理分发

        :param context:  上下文，包括识别信息、媒体信息、种子信息
        :param download_dir:  下载目录
        :param torrent_content: 种子内容，如果有则直接使用该内容，否则从 context 中获取种子文件路径
        :return: None，该方法可被多个模块同时处理
        """
        return cast(None, self.run_module(
            "download_added",
            context=context,
            torrent_content=torrent_content,
            download_dir=download_dir,
        ))

    def list_torrents(
        self,
        status: Optional[TorrentStatus] = None,
        hashs: Optional[Union[list[str], str]] = None,
        downloader: Optional[str] = None,
        include_all_tags: bool = False,
    ) -> Optional[List[DownloaderTorrent]]:
        """
        获取下载器种子列表

        :param status:  种子状态
        :param hashs:  种子Hash
        :param downloader:  下载器
        :param include_all_tags:  是否包含未打内置标签的下载任务
        :return: 下载器中符合状态的种子列表
        """
        return cast(Optional[List[DownloaderTorrent]], self.run_module(
            "list_torrents",
            status=status,
            hashs=hashs,
            downloader=downloader,
            include_all_tags=include_all_tags,
        ))





    def remove_torrents(
        self,
        hashs: Union[str, list[str]],
        delete_file: bool = True,
        downloader: Optional[str] = None,
    ) -> bool:
        """
        删除下载器种子

        与订阅追加文件等同一任务上的读写按 hash 互斥，见 ``_hold_task_locks``：订阅刚受理的追加
        不会和删除交错，删除后下载链也不会把已删除的任务记成已受理。

        :param hashs:  种子Hash
        :param delete_file: 是否删除文件
        :param downloader:  下载器
        :return: 下载器模块报告的操作结果，成功时为 True
        """
        with self._hold_task_locks(hashs):
            return cast(bool, self.run_module(
                "remove_torrents",
                hashs=hashs,
                delete_file=delete_file,
                downloader=downloader,
            ))

    @staticmethod
    def _hold_task_locks(hashs: Union[str, list[str]]) -> AbstractContextManager[None]:
        """
        持有指定下载任务的按 hash 互斥锁，见 ``app.runtime.locks.downloader_task_locks``。
        锁可重入，已持有锁的流程再调用这些方法不会死锁。

        :param hashs: 种子 hash 或 hash 列表
        :return: 上下文管理器，退出时释放锁
        """
        return downloader_task_locks.hold([hashs] if isinstance(hashs, str) else hashs)

    def start_torrents(self, hashs: Union[list[str], str], downloader: Optional[str] = None) -> bool:
        """
        开始下载

        与同一任务上的读写按 hash 互斥，见 ``_hold_task_locks``。

        :param hashs:  种子Hash
        :param downloader:  下载器
        :return: 下载器模块报告的操作结果，成功时为 True
        """
        with self._hold_task_locks(hashs):
            return cast(bool, self.run_module("start_torrents", hashs=hashs, downloader=downloader))

    def stop_torrents(self, hashs: Union[list[str], str], downloader: Optional[str] = None) -> bool:
        """
        停止下载

        与同一任务上的读写按 hash 互斥，见 ``_hold_task_locks``。

        :param hashs:  种子Hash
        :param downloader:  下载器
        :return: 下载器模块报告的操作结果，成功时为 True
        """
        with self._hold_task_locks(hashs):
            return cast(bool, self.run_module("stop_torrents", hashs=hashs, downloader=downloader))

    def set_torrents_tag(self, hashs: Union[list[str], str], tags: list[str], downloader: Optional[str] = None) -> bool:
        """
        设置种子标签

        与同一任务上的读写按 hash 互斥，见 ``_hold_task_locks``。

        :param hashs:  种子Hash
        :param tags:  标签列表
        :param downloader:  下载器
        :return: 下载器模块报告的操作结果，成功时为 True
        """
        with self._hold_task_locks(hashs):
            return cast(bool, self.run_module("set_torrents_tag", hashs=hashs, tags=tags, downloader=downloader))

    def update_torrent(
        self,
        hash_string: str,
        downloader: Optional[str] = None,
        download_limit: Optional[float] = None,
        upload_limit: Optional[float] = None,
        tracker_list: Optional[list[str]] = None,
        save_path: Optional[str] = None,
        category: Optional[str] = None,
        ratio_limit: Optional[float] = None,
        seeding_time_limit: Optional[int] = None,
    ) -> Optional[Dict[str, bool]]:
        """
        修改下载任务属性。

        :param hash_string: 种子Hash
        :param downloader: 下载器
        :param download_limit: 下载限速，单位 KB/s
        :param upload_limit: 上传限速，单位 KB/s
        :param tracker_list: Tracker URL列表
        :param save_path: 保存目录
        :param category: 分类
        :param ratio_limit: 分享率限制
        :param seeding_time_limit: 做种时间限制，单位分钟
        :return: 各项修改结果

        与同一任务上的读写按 hash 互斥，见 ``_hold_task_locks``。
        """
        with self._hold_task_locks(hash_string):
            return cast(Optional[Dict[str, bool]], self.run_module(
                "update_torrent",
                hash_string=hash_string,
                downloader=downloader,
                download_limit=download_limit,
                upload_limit=upload_limit,
                tracker_list=tracker_list,
                save_path=save_path,
                category=category,
                ratio_limit=ratio_limit,
                seeding_time_limit=seeding_time_limit,
            ))

    def get_torrent_trackers(
        self,
        hash_string: str,
        downloader: Optional[str] = None,
    ) -> Optional[Dict[str, List[str]]]:
        """
        查询下载任务Tracker列表。

        :param hash_string: 种子Hash
        :param downloader: 下载器
        :return: 下载器名称到Tracker列表的映射
        """
        return cast(Optional[Dict[str, List[str]]], self.run_module(
            "get_torrent_trackers",
            hash_string=hash_string,
            downloader=downloader,
        ))

    def torrent_files(self, tid: str, downloader: Optional[str] = None) -> Optional[List[DownloaderFile]]:
        """
        获取种子文件

        :param tid:  种子Hash
        :param downloader:  下载器
        :return: 与下载器 SDK 解耦的统一文件项列表
        """
        return cast(Optional[List[DownloaderFile]], self.run_module("torrent_files", tid=tid, downloader=downloader))




    def register_commands(self, commands: Dict[str, dict[str, Any]]) -> None:
        """
        注册菜单命令
        """
        self.run_module("register_commands", commands=commands)

    def scheduler_job(self) -> None:
        """
        定时任务，每10分钟调用一次，模块实现该接口以实现定时服务
        """
        self.run_module("scheduler_job")

    def clear_cache(self) -> None:
        """
        清理缓存，模块实现该接口响应清理缓存事件
        """
        self.run_module("clear_cache")
