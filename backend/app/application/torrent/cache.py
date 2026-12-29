"""
种子缓存相关的应用用例。
"""

import copy
from collections.abc import Awaitable, Callable, Iterable
from typing import Any, NamedTuple, Optional

from app.domain.context import Context, MediaInfo
from app.domain.metainfo import MetaInfo
from app.foundation.crypto import HashUtils
from app.runtime.cache import async_cache_mutation
from app.runtime.log import logger
from app.schemas.types import MediaSource


class TorrentCacheWindow(NamedTuple):
    """
    种子缓存列表的统计及所选明细。

    :ivar candidate_count: 缓存候选总数，包含缺少种子详情的旧条目
    :ivar sites: 有缓存的站点数，包含缓存中的空站
    :ivar total: 当前筛选条件命中的种子总数
    :ivar site_names: 未过滤的站点名称，按名称去重排序
    :ivar entries: 保持原站点和种子顺序的当前窗口明细
    """

    candidate_count: int
    sites: int
    total: int
    site_names: list[str]
    entries: list[tuple[str, Context]]


def collect_torrent_cache_window(
    sites: Iterable[tuple[str, list[Context]]],
    *,
    title: str | None,
    site: str | None,
    start: int = 0,
    stop: int | None = None,
) -> TorrentCacheWindow:
    """
    逐站计算种子缓存统计，只持有属于当前窗口的候选。

    :param sites: 按既有缓存顺序提供各站的候选
    :param title: 可选的大小写无关标题子串
    :param site: 可选的精确站点名称
    :param start: 从零开始的命中位置
    :param stop: 窗口结束位置，None 表示保留余下全部命中
    :return: 全局统计及分页窗口
    """
    title_filter = title.casefold() if title else ""
    entries: list[tuple[str, Context]] = []
    site_names: set[str] = set()
    count = sites_count = total = 0
    for domain, contexts in sites:
        sites_count += 1
        count += len(contexts)
        for context in contexts:
            torrent = context.torrent_info
            if torrent is None:
                continue
            if torrent.site_name:
                site_names.add(torrent.site_name)
            if site and torrent.site_name != site:
                continue
            if title_filter and title_filter not in (torrent.title or "").casefold():
                continue
            if total >= start and (stop is None or total < stop):
                entries.append((domain, context))
            total += 1
    return TorrentCacheWindow(count, sites_count, total, sorted(site_names), entries)


class TorrentCacheRecognitionService:
    """
    种子缓存条目重新识别用例（媒体识别已去除，仅刷新标题解析）。
    """

    def __init__(self, torrents_chain: Any, media_chain: Any = None,
                 reset_download_failure: Optional[Callable[[list[Context]], Awaitable[None]]] = None) -> None:
        """
        初始化缓存依赖；media_chain 为兼容入参，忽略。

        :param torrents_chain: 提供缓存读取与持久化的种子链
        :param media_chain: 兼容入参，忽略
        :param reset_download_failure: 缓存成功保存后清除下载失败退避的回调
        """
        self.torrents_chain = torrents_chain
        self.reset_download_failure = reset_download_failure

    async def execute(
        self,
        domain: str,
        torrent_hash: str,
        media_source: Optional[MediaSource] = None,
        media_id: Optional[str] = None,
        music_type: Any = None,
    ) -> tuple[bool, str, Optional[dict[str, object]]]:
        """
        重新解析缓存条目标题并持久化；不再做远端媒体识别。

        :param domain: 站点域名
        :param torrent_hash: 种子 hash（title+description 的 md5）
        :param media_source: 兼容入参，忽略
        :param media_id: 兼容入参，忽略
        :param music_type: 兼容入参，音乐已去除，忽略
        :return: 成功标识、用户消息和响应数据三元组
        """
        cache_data = await self.torrents_chain.async_get_torrents()
        if domain not in cache_data:
            return False, f"站点 {domain} 缓存不存在", None
        target_context = next(
            (
                context
                for context in cache_data[domain]
                if context.torrent_info is not None
                and HashUtils.md5(
                    f"{context.torrent_info.title}{context.torrent_info.description}"
                )
                == torrent_hash
            ),
            None,
        )
        if not target_context or target_context.torrent_info is None:
            return False, "未找到指定的种子", None
        meta = MetaInfo(
            title=target_context.torrent_info.title,
            subtitle=target_context.torrent_info.description,
        )
        mediainfo = MediaInfo()
        async with async_cache_mutation("torrent-snapshots"):
            latest = await self.torrents_chain.async_get_torrents()
            current = next((context for context in latest.get(domain, [])
                            if context.torrent_info is not None
                            and HashUtils.md5(f"{context.torrent_info.title}{context.torrent_info.description}")
                            == torrent_hash), None)
            if current is None:
                return False, "种子缓存已刷新，目标条目不存在", None
            original = copy.copy(current)
            current.meta_info = meta
            current.media_info = mediainfo
            current.match_source = "unknown"
            current.candidate_recognized = False
            current.media_info_is_target = False
            current.media_recognize_fail_count = 1
            video_cache, _music_cache = self.torrents_chain.split_cache_contexts(latest)
            video_file, _music_file = self.torrents_chain.cache_files()
            try:
                await self.torrents_chain.async_save_cache(video_cache, video_file, strict=True)
            except Exception:
                return False, "种子缓存保存失败，请稍后重试", None
        return True, "重新识别完成", {
            "media_name": "",
            "media_year": "",
            "media_type": "",
            "media_source": None,
            "media_id": None,
            "music_type": None,
        }
