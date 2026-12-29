"""
媒体识别混入类（影视/音乐识别已去除，仅保留空识别桩）。

下载与搜索改走通用种子任务口径：recognize_media 恒返回无身份的
MediaInfo（或 None 当显式身份不完整），不再调用识别模块、共享识别
或插件补充事件。
"""

from typing import Any, ClassVar, Optional, Protocol, cast

from app.chain._contracts import ChainRuntimeMixinHost
from app.domain.context import MediaInfo
from app.domain.meta.metabase import MetaBase
from app.runtime.log import logger
from app.schemas.types import MediaSource, MediaType


class RecognitionSharePort(Protocol):
    """
    共享识别端口兼容协议（识别已去除，恒不装配）。
    """

    def report_recognize_share(self, *args: Any, **kwargs: Any) -> bool:
        """
        上报共享识别结果（桩协议）。
        """
        ...

    async def async_report_recognize_share(self, *args: Any, **kwargs: Any) -> bool:
        """
        异步上报共享识别结果（桩协议）。
        """
        ...

    def query_recognize_share(self, *args: Any, **kwargs: Any) -> Optional[dict[str, Any]]:
        """
        查询共享识别结果（桩协议）。
        """
        ...

    async def async_query_recognize_share(self, *args: Any, **kwargs: Any) -> Optional[dict[str, Any]]:
        """
        异步查询共享识别结果（桩协议）。
        """
        ...

    def to_recognize_params(self, *args: Any, **kwargs: Any) -> Optional[dict[str, Any]]:
        """
        转换共享结果参数（桩协议）。
        """
        ...


_recognition_share_port: Optional[RecognitionSharePort] = None


def configure_recognition_share_port(
        port: RecognitionSharePort,
) -> Optional[RecognitionSharePort]:
    """
    装配共享识别端口兼容入口，返回旧实现。

    :param port: 端口实现
    :return: 此前装配的端口
    """
    global _recognition_share_port
    previous = _recognition_share_port
    _recognition_share_port = port
    return previous


def reset_recognition_share_port(
        port: Optional[RecognitionSharePort] = None,
) -> None:
    """
    恢复共享识别端口兼容入口。

    :param port: 要恢复的端口，省略时回到未装配状态
    """
    global _recognition_share_port
    _recognition_share_port = port


def _empty_mediainfo(meta: Optional[MetaBase], mtype: Optional[MediaType]) -> MediaInfo:
    """
    构造无远端身份的媒体信息，仅回填标题解析字段。

    :param meta: 标题解析元数据
    :param mtype: 限定的媒体类型
    :return: 无身份 MediaInfo
    """
    mediainfo = MediaInfo()
    if meta is not None:
        mediainfo.title = getattr(meta, "name", None) or getattr(meta, "title", None)
        mediainfo.year = getattr(meta, "year", None)
        mediainfo.type = mtype or getattr(meta, "type", None)
        mediainfo.season = getattr(meta, "begin_season", None)
    elif mtype is not None:
        mediainfo.type = mtype
    return mediainfo


class RecognitionMixin:
    """
    为 Chain 提供空识别桩，保留 recognize_media 调用面。
    """

    __mixin_host_protocol__: ClassVar[Any] = ChainRuntimeMixinHost
    eventmanager: Any

    def _finalize_recognition_result(self, mediainfo: Any, **kwargs: Any) -> Any:
        """
        分类已去除，识别结果原样返回。
        """
        return mediainfo

    async def _async_finalize_recognition_result(self, mediainfo: Any, **kwargs: Any) -> Any:
        """
        分类已去除，识别结果原样返回（异步版本）。
        """
        return mediainfo

    def recognize_media(
            self,
            meta: Optional[MetaBase] = None,
            mtype: Optional[MediaType] = None,
            media_source: Optional[MediaSource] = None,
            media_id: Optional[str] = None,
            episode_group: Optional[str] = None,
            cache: bool = True,
            share_meta: Optional[MetaBase] = None,
            music_type: Optional[str] = None,
    ) -> Optional[MediaInfo]:
        """
        识别媒体信息桩：不做远端识别，返回无身份 MediaInfo。

        :param meta: 识别的元数据
        :param mtype: 识别的媒体类型
        :param media_source: 请求级识别数据源
        :param media_id: 数据源原生 ID，必须与 media_source 成对提供
        :param episode_group: 兼容入参，忽略
        :param cache: 兼容入参，忽略
        :param share_meta: 兼容入参，忽略
        :param music_type: 兼容入参，音乐已去除，忽略
        :return: 无远端身份的媒体信息；显式身份不完整时返回 None
        """
        if (media_source is None) != (media_id is None):
            logger.warning("媒体识别需要同时提供有效的 media_source 和 media_id")
            return None
        mediainfo = _empty_mediainfo(meta, mtype)
        if media_source is not None and media_id is not None:
            mediainfo.media_source = media_source
            mediainfo.media_id = media_id
        return mediainfo

    async def async_recognize_media(
            self,
            meta: Optional[MetaBase] = None,
            mtype: Optional[MediaType] = None,
            media_source: Optional[MediaSource] = None,
            media_id: Optional[str] = None,
            episode_group: Optional[str] = None,
            cache: bool = True,
            share_meta: Optional[MetaBase] = None,
            music_type: Optional[str] = None,
    ) -> Optional[MediaInfo]:
        """
        识别媒体信息桩（异步版本），语义同 recognize_media。
        """
        return self.recognize_media(
            meta=meta,
            mtype=mtype,
            media_source=media_source,
            media_id=media_id,
            episode_group=episode_group,
            cache=cache,
            share_meta=share_meta,
            music_type=music_type,
        )

    def recognize_by_meta(
            self,
            meta: MetaBase,
            obtain_images: bool = True,
            **kwargs: Any,
    ) -> Optional[MediaInfo]:
        """
        按元数据识别桩：返回无身份 MediaInfo。

        :param meta: 标题解析元数据
        :param obtain_images: 兼容入参，忽略
        :return: 无远端身份的媒体信息
        """
        return _empty_mediainfo(meta, kwargs.get("mtype"))

    async def async_recognize_by_meta(
            self,
            meta: MetaBase,
            obtain_images: bool = True,
            **kwargs: Any,
    ) -> Optional[MediaInfo]:
        """
        按元数据识别桩（异步版本），语义同 recognize_by_meta。
        """
        return self.recognize_by_meta(meta, obtain_images=obtain_images, **kwargs)
