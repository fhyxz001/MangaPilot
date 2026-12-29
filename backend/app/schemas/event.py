"""
事件总线消息与链式调用的输入输出契约。
"""

from collections.abc import Mapping as _Mapping
from enum import Enum as _Enum
from pathlib import Path
from typing import Annotated as _Annotated
from typing import Any, Callable, Dict, Iterable, List, Optional, Set
from typing import Literal as _Literal
from typing import Self as _Self
from typing import Union as _Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic import BeforeValidator as _BeforeValidator

from app.schemas.common import JsonData
from app.schemas.context import Context as _ContextSnapshotBase
from app.schemas.context import MediaInfo as _MediaInfoSnapshot
from app.schemas.context import MetaInfo as _MetaInfoSnapshot
from app.schemas.file import FileItem
from app.schemas.types import MediaSource, NotificationChannel

JsonValue = JsonData
"""
事件扩展字段允许的 JSON 值类型。
"""
def _coerce_event_snapshot(value: Any) -> Any:
    """
    把旧运行时对象转换为只用于契约校验的可读取快照。
    """
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python")
    elif hasattr(value, "to_dict") and callable(value.to_dict):
        value = value.to_dict()
    elif isinstance(value, _Enum):
        return value.value
    elif isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, _Mapping):
        return {str(key): _coerce_event_snapshot(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_coerce_event_snapshot(item) for item in value]
    return value


EventJsonValue = _Annotated[JsonValue, _BeforeValidator(_coerce_event_snapshot)]
MediaSnapshot = _Annotated[
    _MediaInfoSnapshot,
    _BeforeValidator(_coerce_event_snapshot),
]
MetaSnapshot = _Annotated[
    _MetaInfoSnapshot,
    _BeforeValidator(_coerce_event_snapshot),
]


class ContextSnapshot(_ContextSnapshotBase):
    """
    资源上下文的稳定事件快照，不替换链路中的运行时 Context。
    """

    allowed_episodes: Optional[Set[int]] = Field(default=None, description="限定允许下载的集号集合，为空时不额外限定")

    model_config = ConfigDict(
        extra="allow",
        from_attributes=True,
        arbitrary_types_allowed=True,
    )

    @model_validator(mode="before")
    @classmethod
    def coerce_runtime_context(cls, value: Any) -> Any:
        """
        允许旧 Context/dataclass 进入校验，同时保持原对象继续投递。
        """
        return _coerce_event_snapshot(value)




class Event(BaseModel):
    """
    事件模型。
    """

    event_type: str = Field(..., description="事件类型")
    event_data: Optional[dict[str, Any]] = Field(default={}, description="事件数据")
    priority: Optional[int] = Field(0, description="事件优先级")


class BaseEventData(BaseModel):
    """
    事件数据的基类，所有具体事件数据类应继承自此类。
    """

    model_config = ConfigDict(from_attributes=True, arbitrary_types_allowed=True)


class ExtensibleEventData(BaseEventData):
    """
    允许附加扩展字段的类型化事件载荷基类。
    """

    model_config = ConfigDict(extra="allow", arbitrary_types_allowed=True)


class EmptyEventData(ExtensibleEventData):
    """
    当前没有固定字段、但仍需进入 typed registry 的事件载荷。
    """








class CommandExecuteEventData(ExtensibleEventData):
    """
    斜杠命令执行事件载荷。
    """

    cmd: str = Field(description="包含参数的完整命令文本")
    user: Optional[Any] = Field(default=None, description="发起用户")
    channel: Optional[str] = Field(default=None, description="消息渠道")
    source: Optional[str] = Field(default=None, description="消息来源")
    processing_status: Optional[Any] = Field(default=None, description="交互处理状态")


class SiteEventData(ExtensibleEventData):
    """
    站点新增、更新、删除或数据刷新事件载荷。
    """

    site_id: Optional[int | str] = Field(default=None, description="站点 ID 或通配符")
    domain: Optional[str] = Field(default=None, description="站点域名")
    name: Optional[str] = Field(default=None, description="站点名称")
    site_url: Optional[str] = Field(default=None, description="站点地址")


class HistoryDeletedEventData(ExtensibleEventData):
    """
    整理历史删除事件的广播载荷。

    单条删除整理记录进入删除步骤后发送：有数据库变更时在事务提交成功后发送，提交
    失败不发送。文件步骤失败、历史记录被保留时仍会发送，因为失败的步骤也可能已经
    改变磁盘（例如文件已删而空目录清理失败）。收到事件不代表记录或文件已删除，
    订阅方和工作流应按 ``history_deleted`` 与 ``source_status``、``destination_status``
    判断实际结果。载荷同时携带原整理记录中的媒体身份与展示字段
    （``title``、``year``、``type``、``media_source``、``media_id``、``seasons``、
    ``episodes``、``image``）及关联下载信息（``downloader``、``download_hash``），
    方便订阅方展示、归类和定位而无需二次查库。批量清空旧整理记录、定期维护清理、
    重新整理前清理旧记录以及同源覆盖替换均不发送本事件。全部字段均允许为空，以
    兼容既有订阅方与自定义触发。
    """

    history_id: Optional[int] = Field(default=None, description="历史记录 ID")
    title: Optional[str] = Field(default=None, description="识别出的标准媒体标题")
    year: Optional[str] = Field(default=None, description="媒体发行年份")
    type: Optional[str] = Field(default=None, description="媒体类型，区分电影、电视剧和音乐")
    media_source: Optional[str] = Field(default=None, description="媒体数据源标识，与 media_id 配对使用")
    media_id: Optional[str] = Field(default=None, description="数据源原生媒体 ID")
    seasons: Optional[str] = Field(default=None, description="已识别的季号或季范围文本")
    episodes: Optional[str] = Field(default=None, description="已识别的集号或集范围文本")
    image: Optional[str] = Field(default=None, description="关联媒体的展示图片地址")
    src: Optional[str] = Field(default=None, description="关联源路径")
    src_storage: Optional[str] = Field(
        default=None,
        description="本次删除实际使用的源存储实例 ID（未登记的旧引用原样保留）",
    )
    src_fileitem: Optional[EventJsonValue] = Field(
        default=None,
        description="已绑定本次删除存储实例的源文件项快照；历史中缺失或无效时为空",
    )
    dest: Optional[str] = Field(default=None, description="关联目标路径")
    dest_storage: Optional[str] = Field(
        default=None,
        description="本次删除实际使用的目标存储实例 ID（未登记的旧引用原样保留）",
    )
    dest_fileitem: Optional[EventJsonValue] = Field(
        default=None,
        description="已绑定本次删除存储实例的目标文件项快照；历史中缺失或无效时为空",
    )
    downloader: Optional[str] = Field(default=None, description="关联下载器名称")
    download_hash: Optional[str] = Field(default=None, description="关联下载任务 hash")
    delete_source: Optional[bool] = Field(default=None, description="本次删除是否请求同步删除源文件")
    delete_destination: Optional[bool] = Field(default=None, description="本次删除是否请求同步删除目标文件")
    source_status: Optional[
        _Literal["not_requested", "deleted", "already_missing", "failed"]
    ] = Field(
        default=None,
        description=(
            "源文件删除步骤结果，沿用删除接口分项状态："
            "not_requested 未请求、deleted 已删除、already_missing 原目标已不存在、"
            "failed 删除或校验失败；记录被保留时也会随事件携带"
        ),
    )
    destination_status: Optional[
        _Literal["not_requested", "deleted", "already_missing", "failed"]
    ] = Field(
        default=None,
        description=(
            "目标文件删除步骤结果，沿用删除接口分项状态："
            "not_requested 未请求、deleted 已删除、already_missing 原目标已不存在、"
            "failed 删除或校验失败；记录被保留时也会随事件携带"
        ),
    )
    history_deleted: Optional[bool] = Field(
        default=None,
        description=(
            "整理历史记录本身是否已从数据库删除；有文件步骤未完成导致记录被保留时"
            "同样会发送本事件，此时该字段为 False"
        ),
    )


class DownloadFileDeletedEventData(ExtensibleEventData):
    """
    下载源文件删除事件载荷。
    """

    src: Optional[str] = Field(default=None, description="已删除的下载源路径")
    hash: Optional[str] = Field(default=None, description="下载任务 hash")


class DownloadDeletedEventData(ExtensibleEventData):
    """
    下载任务删除事件载荷。
    """

    hash: str = Field(description="下载任务 hash")
    torrents: List[Dict[str, Any]] = Field(default_factory=list, description="删除前任务快照")


class UserMessageEventData(ExtensibleEventData):
    """
    未被宿主命令或交互消费的用户文本消息载荷。
    """

    text: str = Field(description="用户文本")
    userid: Optional[Any] = Field(default=None, description="用户 ID")
    channel: Optional[str] = Field(default=None, description="消息渠道")
    source: Optional[str] = Field(default=None, description="消息来源")
    chat_id: Optional[Any] = Field(default=None, description="会话 ID")
    reply_to_message_id: Optional[Any] = Field(default=None, description="回复消息 ID")


class NoticeMessageEventData(ExtensibleEventData):
    """
    宿主向消息模块发送的通知事件载荷。
    """

    type: Optional[Any] = Field(default=None, description="兼容消息类型")
    title: Optional[str] = Field(default=None, description="消息标题")
    text: Optional[str] = Field(default=None, description="消息正文")
    userid: Optional[Any] = Field(default=None, description="目标用户 ID")
    channel: Optional[Any] = Field(default=None, description="目标消息渠道")
    source: Optional[str] = Field(default=None, description="消息来源")


class NotificationEventData(ExtensibleEventData):
    """
    通知生命周期广播事件载荷。

    准备阶段包含 prepared、handled、cancelled 和 queued。单次发送结果包含 sent、
    confirmed、failed、unknown 和 skipped。强制私聊、审批回执和任务结果省略展示内容与目标。
    渠道凭据、内部授权上下文和原始异常不进入载荷。
    """

    status: str = Field(description="通知生命周期状态")
    type: Optional[Any] = Field(default=None, description="兼容消息类型")
    title: Optional[str] = Field(default=None, description="消息标题")
    text: Optional[str] = Field(default=None, description="消息正文")
    image: Optional[str] = Field(default=None, description="消息图片")
    poster: Optional[str] = Field(default=None, description="消息海报")
    link: Optional[str] = Field(default=None, description="消息链接")
    parse_mode: Optional[str] = Field(default=None, description="文本格式提示")
    userid: Optional[Any] = Field(default=None, description="目标用户 ID")
    channel: Optional[Any] = Field(default=None, description="目标消息渠道")
    source: Optional[str] = Field(default=None, description="消息来源")
    success: Optional[bool] = Field(default=None, description="渠道确认时为真，失败或取消时为假，其余为空")
    error: Optional[str] = Field(default=None, description="失败时为固定错误类别 delivery_failed")


class NotificationInterceptEventData(NotificationEventData):
    """
    通知发送前链式拦截载荷。

    插件可以修改标题、正文和展示字段，或将 ``cancel`` 置为 True。路由目标、
    授权上下文、连接身份和历史记录标志不会从该载荷回写，避免事件处理器改变
    通知的安全边界。
    """

    status: str = Field(default="intercepting", description="拦截阶段")
    cancel: bool = Field(default=False, description="是否取消当前通知")
    reason: Optional[str] = Field(default=None, description="取消原因")








class SystemErrorEventData(ExtensibleEventData):
    """
    事件、模块或调度器错误的宿主诊断载荷。
    """

    type: str = Field(description="错误来源类别")
    error: str = Field(description="错误摘要")
    traceback: Optional[str] = Field(default=None, description="错误堆栈")




class MessageActionEventData(ExtensibleEventData):
    """
    定向消息交互动作载荷。
    """

    plugin_id: Optional[str] = Field(default=None, description="目标交互 ID")
    text: Optional[str] = Field(default=None, description="兼容动作文本")
    input_text: Optional[str] = Field(default=None, description="用户输入文本")
    userid: Optional[Any] = Field(default=None, description="用户 ID")
    channel: Optional[str] = Field(default=None, description="消息渠道")
    source: Optional[str] = Field(default=None, description="消息来源")
    input_session_id: Optional[str] = Field(default=None, description="输入会话 ID")
    payload: Any = Field(default=None, description="交互自定义数据")




class NameRecognizeEventData(ExtensibleEventData):
    """
    名称辅助识别的输入和回写字段。
    """

    title: str = Field(description="待识别标题")
    name: Optional[str] = Field(default=None, description="识别后的名称")
    year: Optional[Any] = Field(default=None, description="年份")
    season: Optional[Any] = Field(default=None, description="季号")
    episode: Optional[Any] = Field(default=None, description="集号")








class ConfigChangeEventData(BaseEventData):
    """
    ConfigChange 事件的数据模型。
    """

    key: set[str] = Field(..., description="配置项的键（集合类型）")
    value: Optional[Any] = Field(default=None, description="配置项的新值")
    change_type: str = Field(
        default="update", description="配置项的变更类型，如 'add', 'update', 'delete'"
    )

    @field_validator("key", mode="before")
    @classmethod
    def convert_to_set(cls, v: Any) -> set[str]:
        """
        将输入的 str、list、dict.keys() 等转为 set。
        """
        def normalize(item: Any) -> str:
            """
            把枚举键转换为其持久化值，其余键保持字符串兼容。
            """
            return str(item.value) if isinstance(item, _Enum) else str(item)

        if v is None:
            return set()
        elif isinstance(v, str):
            return {v}
        elif isinstance(v, _Enum):
            return {normalize(v)}
        elif isinstance(v, dict):
            return {normalize(k) for k in v.keys()}
        elif isinstance(v, (list, tuple)):
            return {normalize(item) for item in v}
        elif isinstance(v, set):
            return {normalize(item) for item in v}
        elif isinstance(v, Iterable):
            return {normalize(item) for item in v}
        else:
            return {normalize(v)}


class ChainEventData(BaseEventData):
    """
    链式事件数据的基类，所有具体事件数据类应继承自此类。
    """

    model_config = ConfigDict(from_attributes=True, arbitrary_types_allowed=True)




class ResourceSelectionContractData(ChainEventData):
    """
    ResourceSelection 的稳定输入/输出契约。
    """

    contexts: List[ContextSnapshot] = Field(default_factory=list, description="待选择的资源上下文列表")
    downloader: Optional[str] = Field(default=None, description="下载器")
    origin: Optional[str] = Field(default=None, description="操作来源")
    updated: bool = Field(default=False, description="是否已更新")
    updated_contexts: Optional[List[ContextSnapshot]] = Field(default=None, description="已更新的资源上下文列表")
    source: Optional[str] = Field(default="未知拦截源", description="数据来源")


class ResourceSelectionInputContractData(ChainEventData):
    """
    ResourceSelection 事件输入字段。
    """

    contexts: List[ContextSnapshot] = Field(default_factory=list, description="待选择的资源上下文列表")
    downloader: Optional[str] = Field(default=None, description="下载器")
    origin: Optional[str] = Field(default=None, description="操作来源")


class ResourceSelectionOutputContractData(ChainEventData):
    """
    ResourceSelection 事件回写字段。
    """

    updated: bool = Field(default=False, description="是否已更新")
    updated_contexts: Optional[List[ContextSnapshot]] = Field(default=None, description="已更新的资源上下文列表")
    source: Optional[str] = Field(default="未知拦截源", description="数据来源")


class ResourceDownloadContractData(ChainEventData):
    """
    ResourceDownload 的稳定输入/输出契约。
    """

    context: Optional[ContextSnapshot] = Field(default=None, description="当前资源上下文")
    episodes: Optional[Set[int]] = Field(default=None, description="剧集信息")
    channel: Optional[NotificationChannel] = Field(default=None, description="消息渠道标识")
    origin: Optional[str] = Field(default=None, description="操作来源")
    downloader: Optional[str] = Field(default=None, description="下载器")
    options: Optional[Dict[str, EventJsonValue]] = Field(default=None, description="下载选项")
    cancel: bool = Field(default=False, description="是否取消当前操作")
    source: str = Field(default="未知拦截源", description="数据来源")
    reason: str = Field(default="", description="拦截原因")


class ResourceDownloadInputContractData(ChainEventData):
    """
    ResourceDownload 事件输入字段。
    """

    context: Optional[ContextSnapshot] = Field(default=None, description="当前资源上下文")
    episodes: Optional[Set[int]] = Field(default=None, description="剧集信息")
    channel: Optional[NotificationChannel] = Field(default=None, description="消息渠道标识")
    origin: Optional[str] = Field(default=None, description="操作来源")
    downloader: Optional[str] = Field(default=None, description="下载器")
    options: Optional[Dict[str, EventJsonValue]] = Field(default=None, description="下载选项")


class ResourceDownloadOutputContractData(ChainEventData):
    """
    ResourceDownload 事件回写字段。
    """

    cancel: bool = Field(default=False, description="是否取消当前操作")
    source: str = Field(default="未知拦截源", description="数据来源")
    reason: str = Field(default="", description="拦截原因")


class ResourceSubmitContractData(ChainEventData):
    """
    ResourceSubmit 的稳定输入/输出契约。
    """

    context: Optional[ContextSnapshot] = Field(default=None, description="当前资源上下文")
    hashes: List[str] = Field(default_factory=list, description="种子或磁力解析出的真实 info_hash 列表")
    episodes: Optional[Set[int]] = Field(default=None, description="剧集信息")
    channel: Optional[NotificationChannel] = Field(default=None, description="消息渠道标识")
    origin: Optional[str] = Field(default=None, description="操作来源")
    downloader: Optional[str] = Field(default=None, description="下载器")
    save_path: Optional[str] = Field(default=None, description="最终下载保存路径")
    folder_name: str = Field(default="", description="种子顶层目录名")
    file_list: List[str] = Field(default_factory=list, description="种子内相对文件路径清单")
    user_specified: bool = Field(default=False, description="是否为用户手动明确指定该种子")
    options: Optional[Dict[str, EventJsonValue]] = Field(default=None, description="下载提交选项")
    cancel: bool = Field(default=False, description="是否取消当前提交")
    source: str = Field(default="未知拦截源", description="数据来源")
    reason: str = Field(default="", description="拦截原因")


class ResourceSubmitInputContractData(ChainEventData):
    """
    ResourceSubmit 事件输入字段。
    """

    context: Optional[ContextSnapshot] = Field(default=None, description="当前资源上下文")
    hashes: List[str] = Field(default_factory=list, description="种子或磁力解析出的真实 info_hash 列表")
    episodes: Optional[Set[int]] = Field(default=None, description="剧集信息")
    channel: Optional[NotificationChannel] = Field(default=None, description="消息渠道标识")
    origin: Optional[str] = Field(default=None, description="操作来源")
    downloader: Optional[str] = Field(default=None, description="下载器")
    save_path: Optional[str] = Field(default=None, description="最终下载保存路径")
    folder_name: str = Field(default="", description="种子顶层目录名")
    file_list: List[str] = Field(default_factory=list, description="种子内相对文件路径清单")
    user_specified: bool = Field(default=False, description="是否为用户手动明确指定该种子")
    options: Optional[Dict[str, EventJsonValue]] = Field(default=None, description="下载提交选项")


class ResourceSubmitOutputContractData(ChainEventData):
    """
    ResourceSubmit 事件回写字段。
    """

    cancel: bool = Field(default=False, description="是否取消当前提交")
    source: str = Field(default="未知拦截源", description="数据来源")
    reason: str = Field(default="", description="拦截原因")


class DownloadAddedContractData(BaseEventData):
    """
    DownloadAdded 的稳定下载上下文契约。
    """

    hash: str = Field(description="下载任务 hash")
    context: ContextSnapshot = Field(description="当前资源上下文")
    username: Optional[str] = Field(default=None, description="用户名")
    downloader: Optional[str] = Field(default=None, description="下载器")
    episodes: List[int] = Field(default_factory=list, description="剧集信息")
    source: Optional[str] = Field(default=None, description="数据来源")
    task_action: Optional[str] = Field(
        default=None,
        description=(
            "下载器对任务的实际动作：created 新建、appended 已有任务追加了本次文件、"
            "resumed 按手动指定恢复了已暂停的已有任务、reused 已有任务原样复用；旧版本或重放的历史事件为空"
        ),
    )
    idempotency_key: Optional[str] = Field(default=None, description="宿主生成的幂等键")














class AgentLLMProviderEventData(ChainEventData):
    """
    Agent LLM 供应商选择事件数据。

    事件发出方会带入当前系统配置作为默认值；处理方可覆盖 provider、base_url、
    api_key、model、user_agent、use_proxy 等字段，并通过 selected_provider_id 标记本次选择，方便
    后续用量事件精确回写到同一个配额条目。
    """

    provider: Optional[str] = Field(default=None, description="模型提供商标识")
    base_url: Optional[str] = Field(default=None, description="服务接口的基础地址")
    api_key: Optional[str] = Field(default=None, description="接口访问密钥")
    model: Optional[str] = Field(default=None, description="模型名称")
    base_url_preset: Optional[str] = Field(default=None, description="Base URL 预设ID")
    user_agent: Optional[str] = Field(default=None, description="OpenAI兼容接口User-Agent")
    use_proxy: Optional[bool] = Field(default=None, description="是否使用系统代理")
    thinking_level: Optional[str] = Field(default=None, description="思考模式级别")
    api_protocol: Optional[str] = Field(default=None, description="OpenAI兼容接口API协议：auto/chat_completions/responses")
    web_search_mode: Optional[str] = Field(default=None, description="联网搜索模式：local/builtin/auto/disabled")
    selected_provider_id: Optional[str] = Field(default=None, description="供应商标识")
    selected_provider_name: Optional[str] = Field(default=None, description="供应商名称")
    source: Optional[str] = Field(default=None, description="选择来源")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="扩展元数据")


class AgentTokensUsageEventData(BaseEventData):
    """
    Agent Tokens 用量广播事件数据。

    用量事件不携带 API Key，只携带选择事件返回的 selected_provider_id 以及
    聚合后的 令牌统计，避免把密钥扩散给广播订阅者。
    """

    session_id: str = Field(..., description="Agent 会话ID")
    selected_provider_id: Optional[str] = Field(default=None, description="供应商标识")
    selected_provider_name: Optional[str] = Field(default=None, description="供应商名称")
    provider: Optional[str] = Field(default=None, description="实际 LLM provider ID")
    base_url: Optional[str] = Field(default=None, description="服务接口的基础地址")
    model: Optional[str] = Field(default=None, description="模型名称")
    input_tokens: int = Field(default=0, description="输入令牌数")
    output_tokens: int = Field(default=0, description="输出令牌数")
    total_tokens: int = Field(default=0, description="输入和输出的令牌总数")
    cache_read_input_tokens: int = Field(default=0, description="从提示词缓存读取的输入令牌数")
    cache_write_input_tokens: int = Field(default=0, description="写入提示词缓存的输入令牌数")
    uncached_input_tokens: int = Field(default=0, description="未命中提示词缓存的输入令牌数")
    cache_hit_ratio: Optional[float] = Field(default=None, description="从缓存读取的输入令牌数占总输入令牌数的比例；缓存明细不可用或输入为 0 时为 None")
    cache_usage_available: bool = Field(default=False, description="供应商是否返回缓存用量明细")
    model_call_count: int = Field(default=0, description="模型调用次数")
    success: bool = Field(default=False, description="Agent 执行是否成功")
    error: Optional[str] = Field(default=None, description="失败原因")
    started_at: Optional[str] = Field(default=None, description="开始时间")
    finished_at: Optional[str] = Field(default=None, description="结束时间")
    source: str = Field(default="agent", description="事件来源")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="扩展元数据")






class CommandRegisterEventData(ChainEventData):
    """
    CommandRegister 事件的数据模型。
    """

    # 输入参数
    commands: Dict[str, dict[str, Any]] = Field(..., description="菜单命令")
    origin: str = Field(..., description="事件源，可以是 Chain 或具体的模块名称")
    service: Optional[str] = Field(..., description="服务名称")

    # 输出参数
    cancel: bool = Field(default=False, description="是否取消认证，默认值为 False")
    source: str = Field(default="未知拦截源", description="拦截源，默认值为 \"未知拦截源\"")






class ResourceSelectionEventData(BaseModel):
    """
    ResourceSelection 事件的数据模型。
    """

    # 输入参数
    contexts: Any = Field(None, description="当前待选择的资源上下文列表")
    downloader: Optional[str] = Field(None, description="下载器")
    origin: Optional[str] = Field(None, description="来源")

    # 输出参数
    updated: bool = Field(default=False, description="是否已更新，默认值为 False")
    updated_contexts: Optional[List[Any]] = Field(
        default=None, description="已更新的资源上下文列表，默认值为 None"
    )
    source: Optional[str] = Field(default="未知拦截源", description="更新源，默认值为 \"未知更新源\"")


class ResourceDownloadEventData(ChainEventData):
    """
    ResourceDownload 事件的数据模型。
    """

    # 输入参数
    context: Any = Field(None, description="当前资源上下文")
    episodes: Optional[Set[int]] = Field(None, description="需要下载的集数")
    channel: Optional[NotificationChannel] = Field(None, description="通知渠道")
    origin: Optional[str] = Field(None, description="来源（消息通知、Subscribe、Manual等）")
    downloader: Optional[str] = Field(None, description="下载器")
    options: Optional[dict[str, Any]] = Field(default={}, description="其他参数")

    # 输出参数
    cancel: bool = Field(default=False, description="是否取消下载，默认值为 False")
    source: str = Field(default="未知拦截源", description="拦截源，默认值为 \"未知拦截源\"")
    reason: str = Field(default="", description="拦截原因，描述拦截的具体原因")


class ResourceSubmitEventData(ChainEventData):
    """
    ResourceSubmit 事件的数据模型，在种子内容解析完成后、提交下载器之前触发。
    """

    # 输入参数
    context: Any = Field(None, description="当前资源上下文")
    hashes: List[str] = Field(default_factory=list, description="种子或磁力解析出的真实 info_hash 列表")
    episodes: Optional[Set[int]] = Field(None, description="需要下载的集数")
    channel: Optional[NotificationChannel] = Field(None, description="通知渠道")
    origin: Optional[str] = Field(None, description="来源（消息通知、Subscribe、Manual等）")
    downloader: Optional[str] = Field(None, description="下载器")
    save_path: Optional[str] = Field(None, description="最终下载保存路径")
    folder_name: str = Field(default="", description="种子顶层目录名")
    file_list: List[str] = Field(default_factory=list, description="种子内相对文件路径清单")
    user_specified: bool = Field(default=False, description="是否为用户手动明确指定该种子")
    options: Optional[dict[str, Any]] = Field(default_factory=dict, description="其他参数")

    # 输出参数
    cancel: bool = Field(default=False, description="是否取消提交下载器，默认值为 False")
    source: str = Field(default="未知拦截源", description="拦截源，默认值为 \"未知拦截源\"")
    reason: str = Field(default="", description="拦截原因，描述拦截的具体原因")


















class StorageOperSelectionEventData(ChainEventData):
    """
    存储适配器选择事件，保留旧首实例类型视图并提供精确实例身份。
    """

    # 输入参数
    storage: Optional[str] = Field(default=None, description="兼容引用：首实例为旧类型，后续实例为精确 ID")
    storage_id: Optional[str] = Field(default=None, description="请求实例的稳定 ID；旧事件可能省略")
    storage_type: Optional[str] = Field(default=None, description="存储提供方类型；旧事件可能省略")

    # 输出参数
    storage_oper: Optional[Callable[..., Any]] = Field(default=None, description="存储操作对象")










class DownloadAddedEventData(BaseEventData):
    """
    DownloadAdded 广播事件的兼容 payload。
    """

    hash: str = Field(description="下载任务 hash")
    context: Any = Field(description="下载上下文对象")
    username: Optional[str] = Field(default=None, description="发起下载的用户")
    downloader: Optional[str] = Field(default=None, description="下载器名称")
    episodes: List[int] = Field(default_factory=list, description="下载剧集列表")
    source: Optional[str] = Field(default=None, description="下载来源")
    task_action: Optional[str] = Field(
        default=None,
        description=(
            "下载器对任务的实际动作：created 新建、appended 已有任务追加了本次文件、"
            "resumed 按手动指定恢复了已暂停的已有任务、reused 已有任务原样复用；旧版本或重放的历史事件为空"
        ),
    )
    idempotency_key: Optional[str] = Field(default=None, description="宿主生成的幂等键")


class WebhookEventInfo(ExtensibleEventData):
    """
    Webhook 事件信息（通用入站事件载荷）。
    """

    event: Optional[str] = Field(default=None, description="事件名称")
    channel: Optional[str] = Field(default=None, description="消息渠道标识")
    server_name: Optional[str] = Field(default=None, description="来源服务名称")
    item_type: Optional[str] = Field(default=None, description="类型")
    item_name: Optional[str] = Field(default=None, description="条目名称")
    item_id: Optional[str] = Field(default=None, description="条目 ID")
    item_path: Optional[str] = Field(default=None, description="条目文件路径")
    season_id: Optional[str] = Field(default=None, description="季标识")
    episode_id: Optional[str] = Field(default=None, description="单集标识")
    media_source: Optional[MediaSource] = Field(default=None, description="媒体数据源")
    media_id: Optional[str] = Field(default=None, description="数据源原生 ID")
    overview: Optional[str] = Field(default=None, description="简介")
    percentage: Optional[float] = Field(default=None, description="播放进度百分比，通常为 0 至 100；来源未提供或无法计算时为 None")
    ip: Optional[str] = Field(default=None, description="来源 IP")
    device_name: Optional[str] = Field(default=None, description="设备名称")
    client: Optional[str] = Field(default=None, description="客户端名称")
    user_name: Optional[str] = Field(default=None, description="用户名")
    image_url: Optional[str] = Field(default=None, description="展示图片地址")
    item_favorite: Optional[bool] = Field(default=None, description="条目是否已被收藏")
    save_reason: Optional[str] = Field(default=None, description="保存原因")
    item_isvirtual: Optional[bool] = Field(default=None, description="条目是否为虚拟条目")
    media_type: Optional[str] = Field(default=None, description="适用媒体类型")
    json_object: Optional[dict[str, JsonData]] = Field(default_factory=dict, description="原始事件内容")
