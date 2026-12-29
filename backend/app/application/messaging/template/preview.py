"""
通知模板管理的只读上下文、完整草稿预览和显式试发用例。

仅保留下载开始场景：上下文来自下载历史记录或手填覆盖值，
不识别媒体、不查询订阅/整理/插件数据。
"""

import json
from collections.abc import Awaitable, Callable
from typing import Any, Optional

from app.application.configuration import get_chain_runtime_config_snapshot
from app.application.history import HistoryQueryService
from app.application.messaging.message import TemplateHelper
from app.application.messaging.template.context import TemplateSnapshot
from app.application.messaging.template.contract import TemplateChannelFormatPort
from app.application.messaging.template.defaults import DEFAULT_TEMPLATES
from app.application.messaging.template.render import TemplateRenderError, render_content
from app.application.messaging.template.sandbox import is_template_variable
from app.domain.context import MediaInfo, TorrentInfo
from app.domain.html import TelegramRichHtmlError
from app.domain.meta.metavideo import MetaVideo
from app.schemas.history import DownloadHistory
from app.schemas.message import Message
from app.schemas.notification import (
    NotificationTemplateDefaults,
    TemplateContextDescription,
    TemplateContextOption,
    TemplateContextOptions,
    TemplateContextSelection,
    TemplateDiagnostic,
    TemplatePreviewRequest,
    TemplatePreviewResponse,
    TemplateRenderedMessage,
    TemplateTestRequest,
    TemplateTestResponse,
    parse_notification_template_key,
)
from app.schemas.types import ContentType, MessageType


def _object_variables(value: dict[Any, Any], path: str) -> list[str]:
    """
    只从已安全投影的记录快照生成属性路径，不遍历业务对象或方法。

    :param value: 已剔除私有与敏感数据的字典
    :param path: 当前对象展示路径
    :return: 可用于编辑器提示的公开属性目录
    """
    result = []
    for name, item in value.items():
        if item is None:
            continue
        if isinstance(name, str) and name.isidentifier() and name not in vars(dict):
            child = f"{path}.{name}"
        else:
            child = f"{path}[{json.dumps(name, ensure_ascii=False)}]"
        if isinstance(item, dict):
            result.extend(_object_variables(item, child))
        else:
            result.append(child)
    return result


def _variables(context: Optional[dict[str, Any]] = None) -> list[str]:
    """
    返回当前实际投影的数据和对象字段路径，不维护静态模板变量名单。

    :param context: 当前独立投影后的展示上下文
    :return: 有界标量根路径及已安全化的嵌套属性路径
    """
    if not context:
        return []
    roots: list[str] = []
    paths: list[str] = []
    for name, value in context.items():
        if value is None or not is_template_variable(name):
            continue
        if isinstance(value, dict):
            paths.extend(_object_variables(value, name))
        else:
            roots.append(name)
    roots.sort()
    paths.sort()
    roots.extend(paths)
    return roots


def _safe_value(value: object) -> bool:
    """
    限制预览覆盖值的标量与列表规模，不接受任意对象或嵌套映射。
    """
    if value is None or isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, str):
        return len(value) <= 8192
    return isinstance(value, list) and len(value) <= 100 and all(
        item is None or isinstance(item, (bool, int, float)) or isinstance(item, str) and len(item) <= 1024
        for item in value
    )


def _record_media(record: DownloadHistory) -> MediaInfo:
    """
    从下载历史构造本地媒体摘要，用于候选标签和模板展示。

    :param record: 下载历史记录
    :return: 不含外部识别结果的媒体摘要
    """
    return MediaInfo(
        title=record.title or "",
        year=record.year,
        media_source=record.media_source,
        media_id=record.media_id,
        poster_path=record.poster,
        backdrop_path=record.image,
    )


def _record_option(record: DownloadHistory) -> TemplateContextOption:
    """
    仅计算选择器实际展示的字段，兼容缺少标题的旧历史。

    :param record: 下载历史记录
    :return: 标识、类型及展示标签
    """
    media = _record_media(record)
    label = media.title_year
    if not label and record.torrent_name:
        meta = MetaVideo(record.torrent_name)
        label = MediaInfo(title=meta.name, year=str(meta.year) if meta.year else None).title_year
    return TemplateContextOption(id=str(record.id), label=label or record.torrent_name or "", media_type=record.type)


def _record_context(record: DownloadHistory) -> dict[str, Any]:
    """
    复用正式构建器派生下载通知上下文。

    :param record: 已选下载历史记录
    :return: 供手填值覆盖和统一投影的通知上下文
    """
    media = _record_media(record)
    meta = MetaVideo(record.torrent_name) if record.torrent_name else None
    torrent = TorrentInfo(
        title=record.torrent_name,
        site_name=record.torrent_site,
        description=record.torrent_description,
    )
    return TemplateHelper().notification_builder.build(
        ContentType.DownloadAdded,
        None,
        meta=meta,
        mediainfo=media,
        torrentinfo=torrent,
        username=record.username,
        current_time=record.date,
        download_episodes=record.episodes,
    )


class NotificationTemplatePreviewService:
    """
    通过下载历史查询构造上下文，并共用正式内容生成和渠道格式规则。
    """

    def __init__(
        self,
        *,
        history: HistoryQueryService,
        send: Callable[[Message], Awaitable[None]],
        formatter: TemplateChannelFormatPort,
        **_ignored: Any,
    ) -> None:
        """
        注入只读下载历史查询和由宿主拥有的正式发送入口。

        :param history: 下载历史公开查询服务
        :param send: 显式测试才调用的实际通知入口
        :param formatter: 正式渠道的无发送正文选择与编码接口
        :param _ignored: 已去除功能的兼容入参，忽略
        """
        self._history = history
        self._send = send
        self._formatter = formatter

    @staticmethod
    def describe(template_key: str) -> TemplateContextDescription:
        """
        描述代码默认来源，不读取业务记录或执行模板。

        :param template_key: 通知场景
        :return: 默认模板、来源和公开变量目录
        :raises ValueError: 模板键无效
        """
        scene, _ = parse_notification_template_key(template_key)
        return TemplateContextDescription(
            template_type=template_key,
            defaults=NotificationTemplateDefaults.model_validate({
                key: value for key, value in DEFAULT_TEMPLATES[scene.value].items()
                if key in {"title", "text", "rich_message"}
            }),
            source_label="下载历史",
            variables=[],
        )

    async def describe_with_default(self, template_key: str) -> TemplateContextDescription:
        """
        返回场景描述，并用有界查询选择最近可用下载记录。

        :param template_key: 通知场景
        :return: 默认模板、固定来源名称、变量目录及可选的真实记录选项
        :raises ValueError: 模板键无效
        """
        description = self.describe(template_key)
        records, _total = await self._history.list_template_records(page=1, count=1, latest_only=True)
        if records:
            description.default_record = _record_option(records[0])
        return description

    async def options(
        self, template_key: str, *, page: int = 1, count: int = 20, media_type: str | None = None,
        query: str | None = None,
    ) -> TemplateContextOptions:
        """
        分页列出下载历史记录供上下文选择。

        :param template_key: 通知场景
        :param page: 页码，从一开始
        :param count: 每页条数，最多一百
        :param media_type: 可选类型筛选；省略表示全部
        :param query: 标题或下载种子名的字面包含检索
        :return: 最小公开投影及同一查询范围总数
        """
        if page < 1 or not 1 <= count <= 100:
            raise ValueError("上下文分页无效")
        keyword = (query or "").strip()
        if len(keyword) > 100:
            raise ValueError("检索关键词超过允许长度")
        parse_notification_template_key(template_key)
        records, total = await self._history.list_template_records(
            page=page, count=count, media_type=media_type, keyword=keyword or None,
        )
        return TemplateContextOptions(
            items=[_record_option(record) for record in records], page=page, count=count, total=total,
        )

    async def _context(
        self, template_key: str, selection: TemplateContextSelection,
    ) -> tuple[TemplateSnapshot, Message]:
        """
        校验覆盖值后，从下载历史按主键加载记录；不复制投递身份。

        :param template_key: 通知场景
        :param selection: 真实记录引用和允许的公开覆盖值
        :return: 合并投影后的展示上下文，以及不受手填值影响的系统消息
        :raises ValueError: 记录或覆盖值无效，或合并上下文超过安全限制
        """
        overrides = selection.overrides
        if len(overrides) > 1000 or any(not _safe_value(value) for value in overrides.values()):
            raise ValueError("上下文覆盖值类型不受支持或超过允许规模")
        parse_notification_template_key(template_key)
        context: dict[str, Any] = {}
        record: DownloadHistory | None = None
        if selection.record_id is not None:
            try:
                record_id = int(selection.record_id)
            except (ValueError, TypeError) as error:
                raise ValueError("上下文记录主键无效") from error
            if record_id < 1:
                raise ValueError("上下文记录主键无效")
            record = await self._history.get_download(record_id)
            if record is None:
                raise ValueError("上下文记录不存在，请重新选择")
            context = _record_context(record)
        if not context and not overrides:
            raise ValueError("请选择真实记录或输入公开上下文覆盖值")
        base = self._system_message(record, context.get("__mediainfo__"))
        context.update(overrides)
        return TemplateSnapshot(context, overrides), base

    @staticmethod
    def _system_message(record: DownloadHistory | None, media: MediaInfo | None) -> Message:
        """
        系统图片和详情入口独立于可编辑变量，不继承所选记录的投递身份。
        """
        config = get_chain_runtime_config_snapshot()
        image = media.get_message_image() if media else None
        poster = media.get_poster_image() if media else None
        if record is not None:
            image = image or record.image or record.poster
            poster = poster or record.poster
        return Message(
            ctype=ContentType.DownloadAdded,
            mtype=MessageType.Download,
            link=config.downloading_url,
            image=image or None,
            poster=poster or None,
        )

    async def _render(self, request: TemplatePreviewRequest) -> tuple[TemplatePreviewResponse, Message | None]:
        """
        完整草稿一次渲染；错误不以正式发送回退路径掩盖。
        """
        snapshot, base = await self._context(request.template_type, request.context)
        context = snapshot.values
        try:
            rendered = render_content(base, request.template, snapshot, validate_draft=True)
            source, rich_message_format, fallback_text = self._formatter.rich_payload(rendered)
            chunks = self._formatter.encode(source, rich_message_format) if source else []
            if source and not chunks:
                raise ValueError("富文本编码后没有可发送分段")
        except TemplateRenderError as error:
            return TemplatePreviewResponse(
                valid=False, empty=True, errors=[error.diagnostic], variables=_variables(context),
                variable_values=snapshot.response_values(),
            ), None
        except (TelegramRichHtmlError, ValueError, TypeError) as error:
            return TemplatePreviewResponse(
                valid=False, empty=True,
                errors=[TemplateDiagnostic(
                    field="rich_message",
                    message=str(error) if isinstance(error, TelegramRichHtmlError) else "富文本转换失败",
                )],
                variables=_variables(context), variable_values=snapshot.response_values(),
            ), None
        rich = request.format == "rich" and bool(source)
        response = TemplatePreviewResponse(
            valid=True, empty=False, variables=_variables(context), variable_values=snapshot.response_values(),
            encoded_chunks=chunks,
            fallback_reason="当前内容没有富文本，采用普通标题和正文" if request.format == "rich" and not rich else None,
            message=TemplateRenderedMessage(
                format="rich" if rich else "plain", title=rendered.title, text=rendered.text,
                html=source if rich else None,
                fallback_text=fallback_text if rich else None,
                image=rendered.image if not rich else None,
            ),
        )
        return response, rendered

    async def preview(self, request: TemplatePreviewRequest) -> TemplatePreviewResponse:
        """
        预览完整草稿；没有保存、入队或平台发送副作用。

        :param request: 完整草稿与临时上下文
        :return: 权威校验结果和当前格式实际输出
        """
        response, _ = await self._render(request)
        return response

    async def test(self, request: TemplateTestRequest) -> TemplateTestResponse:
        """
        重新渲染当前草稿，并在有效时调用正式通知入口。

        :param request: 管理员显式提交的全部渠道测试请求
        :return: 已受理标识及校验结果；不声称渠道全部送达
        """
        response, rendered = await self._render(request)
        if rendered is None:
            return TemplateTestResponse(accepted=False, preview=response)
        await self._send(rendered)
        return TemplateTestResponse(accepted=True, preview=response)
