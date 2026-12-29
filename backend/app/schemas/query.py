"""
插件只读数据查询使用的稳定筛选、分页与数据投影合同。
"""

from enum import Enum
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import JsonData
from app.schemas.media import normalize_media_source
from app.schemas.types import MediaSource, MediaType

T = TypeVar("T")

DEFAULT_QUERY_PAGE_SIZE = 50
MAX_QUERY_PAGE_SIZE = 200


class _QueryInput(BaseModel):
    """
    查询输入共同的严格字段合同。
    """

    model_config = ConfigDict(extra="forbid")


class QuerySortField(str, Enum):
    """
    所有公开数据查询共同支持的稳定排序字段。
    """

    # 按记录日期排序
    DATE = "date"
    # 按记录标识排序
    ID = "id"


class QuerySortDirection(str, Enum):
    """
    公开查询的排序方向。
    """

    # 按字段值升序排列
    ASC = "asc"
    # 按字段值降序排列
    DESC = "desc"


class QuerySort(_QueryInput):
    """
    声明公开查询的稳定排序字段与方向。

    日期排序将空日期置于升序开头、降序末尾，并以同方向 ID 打破日期并列；ID
    本身唯一，因此按 ID 排序不依赖数据库的隐式行顺序。
    """

    field: QuerySortField = Field(default=QuerySortField.DATE, description="排序依据的字段")
    direction: QuerySortDirection = Field(default=QuerySortDirection.DESC, description="排序方向，支持升序和降序")


class QueryPageRequest(_QueryInput):
    """
    限制单次读取规模，并通过显式排序为跨页扫描提供稳定顺序。
    """

    page: int = Field(default=1, ge=1, description="页码，从 1 开始")
    count: int = Field(
        default=DEFAULT_QUERY_PAGE_SIZE,
        ge=1,
        le=MAX_QUERY_PAGE_SIZE, description="每页记录数，默认 50，范围为 1 至 200")
    sort: QuerySort = Field(default_factory=QuerySort, description="分页查询的排序规则，默认按日期降序")


class QueryPage(BaseModel, Generic[T]):
    """
    公开查询返回的分页 DTO。
    """

    items: list[T] = Field(default_factory=list, description="当前页条目列表")
    total: int = Field(default=0, ge=0, description="总条目数量")
    page: int = Field(default=1, ge=1, description="页码，从 1 开始")
    count: int = Field(
        default=DEFAULT_QUERY_PAGE_SIZE,
        ge=1,
        le=MAX_QUERY_PAGE_SIZE, description="每页记录数，默认 50，范围为 1 至 200")

    @property
    def has_next(self) -> bool:
        """
        返回当前分页后是否仍有记录。
        """
        return self.page * self.count < self.total


class MediaIdentityQuery(_QueryInput):
    """
    允许省略身份，但显式筛选时要求来源与原生 ID 成对有效。
    """

    media_source: Optional[MediaSource] = Field(default=None, description="媒体数据源")
    media_id: Optional[str] = Field(default=None, description="数据源原生 ID")

    @model_validator(mode="after")
    def _validate_media_identity(self) -> "MediaIdentityQuery":
        """
        规范化 ID，并拒绝显式半对、空白或零值身份。
        """
        source_provided = "media_source" in self.model_fields_set
        id_provided = "media_id" in self.model_fields_set
        normalized_id = str(self.media_id).strip() if self.media_id is not None else None
        if source_provided != id_provided or bool(self.media_source) != bool(normalized_id):
            raise ValueError("media_source 和 media_id 必须同时提供")
        if normalized_id == "0":
            raise ValueError("media_id 不能为 0")
        object.__setattr__(self, "media_id", normalized_id)
        return self


class _QuerySnapshot(BaseModel):
    """
    只读查询 DTO 的媒体身份与脏数据归一化边界。
    """

    media_source: Optional[MediaSource] = Field(default=None, description="媒体数据源")
    media_id: Optional[str] = Field(default=None, description="数据源原生 ID")

    model_config = ConfigDict(from_attributes=True)

    @field_validator("media_source", mode="before")
    @classmethod
    def _normalize_source(cls, value: Any) -> Optional[MediaSource]:
        """
        未知旧来源不应使整页查询失败，统一降级为空身份。
        """
        return normalize_media_source(value)

    @model_validator(mode="after")
    def _normalize_identity_pair(self) -> "_QuerySnapshot":
        """
        输出中的脏半对身份按无身份处理，避免向插件传播不可用主键。
        """
        normalized_id = str(self.media_id).strip() if self.media_id is not None else ""
        if not self.media_source or not normalized_id or normalized_id == "0":
            object.__setattr__(self, "media_source", None)
            object.__setattr__(self, "media_id", None)
        else:
            object.__setattr__(self, "media_id", normalized_id)
        return self






class DownloadHistorySnapshot(_QuerySnapshot):
    """
    下载历史的稳定只读快照。
    """

    id: int = Field(description="记录标识")
    path: Optional[str] = Field(default=None, description="文件或目录路径")
    type: Optional[str] = Field(default=None, description="类型标识")
    title: Optional[str] = Field(default=None, description="标题")
    year: Optional[str] = Field(default=None, description="媒体发行年份")
    music_type: Optional[str] = Field(default=None, description="音乐实体类型：recording 单曲、album 专辑")
    seasons: Optional[str] = Field(default=None, description="季季集清单")
    episodes: Optional[str] = Field(default=None, description="剧集信息")
    image: Optional[str] = Field(default=None, description="图片")
    poster: Optional[str] = Field(default=None, description="海报")
    downloader: Optional[str] = Field(default=None, description="下载器")
    download_hash: Optional[str] = Field(default=None, description="下载任务 hash")
    torrent_name: Optional[str] = Field(default=None, description="种子名称")
    torrent_description: Optional[str] = Field(default=None, description="种子描述")
    torrent_site: Optional[str] = Field(default=None, description="站点")
    userid: Optional[str] = Field(default=None, description="用户 ID")
    username: Optional[str] = Field(default=None, description="用户名")
    channel: Optional[str] = Field(default=None, description="消息渠道标识")
    date: Optional[str] = Field(default=None, description="时间")
    note: Optional[JsonData] = Field(default=None, description="附加信息")
    media_category_id: Optional[str] = Field(default=None, description="自定义媒体类别稳定标识")
    media_category: Optional[str] = Field(default=None, description="自定义媒体类别兼容路径快照")
    classification_rule_id: Optional[str] = Field(default=None, description="命中的分类规则标识")
    classification_policy_revision: Optional[int] = Field(default=None, description="执行分类时的策略版本")
    classification_source: Optional[str] = Field(default=None, description="最终采用的分类来源")
    episode_group: Optional[str] = Field(default=None, description="剧集组")
    custom_words: Optional[str] = Field(default=None, description="自定义识别词")








class DownloadHistoryFilter(MediaIdentityQuery):
    """
    下载历史的组合筛选合同。

    所有非空字段按 AND 组合，tuple 字段内部按 IN 匹配；除 ``text`` 外的字符串
    字段均精确匹配。``text`` 对标题和路径执行转义后的字面包含查询，不把 ``%``
    或 ``_`` 解释为通配符。``music_type=recording`` 同时匹配旧 NULL 记录。
    """

    ids: tuple[int, ...] = Field(default=(), description="按记录标识筛选，为空时不限制")
    media_types: tuple[MediaType, ...] = Field(default=(), description="按媒体类型筛选，为空时不限制")
    title: Optional[str] = Field(default=None, description="标题")
    text: Optional[str] = Field(default=None, description="文本内容")
    year: Optional[str] = Field(default=None, description="媒体发行年份")
    seasons: Optional[str] = Field(default=None, description="季季集清单")
    episodes: Optional[str] = Field(default=None, description="剧集信息")
    path: Optional[str] = Field(default=None, description="文件或目录路径")
    download_hash: Optional[str] = Field(default=None, description="下载任务 hash")
    username: Optional[str] = Field(default=None, description="用户名")
    usernames: tuple[str, ...] = Field(default=(), description="按用户名筛选，为空时不限制")
    music_type: Optional[str] = Field(default=None, description="音乐实体类型：recording 单曲、album 专辑")
    episode_group: Optional[str] = Field(default=None, description="剧集组")




__all__ = [
    "DEFAULT_QUERY_PAGE_SIZE",
    "MAX_QUERY_PAGE_SIZE",
    "DownloadHistoryFilter",
    "DownloadHistorySnapshot",
    "MediaIdentityQuery",
    "QueryPage",
    "QueryPageRequest",
    "QuerySort",
    "QuerySortDirection",
    "QuerySortField",
]
