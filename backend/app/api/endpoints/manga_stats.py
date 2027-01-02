"""
阅读流水上报、阅读统计与跨设备智能书架接口（挂载于漫画路由下）。
"""

from datetime import datetime
from typing import Any, Literal

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.db.adapters import manga_stats as store
from app.schemas.response import Response

router = ResponseAPIRouter(dependencies=[Depends(get_current_active_superuser)])
_SHELVES = "smart-shelves"


class ReadingEntry(BaseModel):
    """
    一段连续阅读，由阅读器按实际停留时间计算。

    :ivar id: 客户端生成的唯一标识，用于重试去重
    :ivar source: 漫画来源
    :ivar item: 来源内的卷册或章节编号
    :ivar series: 系列标题，没有系列时为空
    :ivar title: 卷册标题
    :ivar seconds: 前台停留秒数，已排除长时间无操作
    :ivar pages: 本段看过的不同页数
    :ivar finished: 本段是否读完该卷
    :ivar at: 本段结束时间，Unix 秒
    """

    id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$", description="客户端生成的唯一标识")
    source: Literal["local", "doujin", "115", "suwayomi", "novel"] = Field(description="漫画来源或轻小说")
    item: int = Field(ge=0, le=2**63 - 1, description="来源内的卷册或章节编号")
    series: str = Field("", max_length=512, description="系列标题")
    title: str = Field("", max_length=512, description="卷册标题")
    seconds: int = Field(ge=0, le=7200, description="前台停留秒数")
    pages: int = Field(ge=0, le=5000, description="看过的不同页数")
    finished: bool = Field(False, description="是否读完该卷")
    at: float = Field(gt=0, description="结束时间，Unix 秒")


class ReadingBatch(BaseModel):
    """
    单次上报的阅读片段。

    :ivar entries: 待写入的片段，离线积压时分批提交
    """

    entries: list[ReadingEntry] = Field(min_length=1, max_length=200, description="待写入的片段")


class SmartShelf(BaseModel):
    """
    一个命名的筛选条件。

    :ivar name: 书架名称
    :ivar filters: 筛选字段与取值
    """

    name: str = Field(min_length=1, max_length=30, description="书架名称")
    filters: dict[str, str | int | float | bool] = Field(default_factory=dict, description="筛选字段与取值")

    @field_validator("filters")
    @classmethod
    def limit_filters(cls, value: dict) -> dict:
        """
        限制条件数量和长度，避免把任意数据写入配置目录。
        """
        if len(value) > 40 or any(len(key) > 40 or len(str(item)) > 500 for key, item in value.items()):
            raise ValueError("筛选条件过多或过长")
        return value


class SmartShelfList(BaseModel):
    """
    当前用户的全部智能书架。

    :ivar shelves: 按展示顺序排列的书架
    """

    shelves: list[SmartShelf] = Field(max_length=100, description="按展示顺序排列的书架")


@router.post("/reading/log", summary="上报阅读片段")
def log_reading(payload: ReadingBatch, user: Any = Depends(get_current_active_superuser)) -> Response[dict[str, int]]:
    """
    追加阅读流水，重复提交不会重复计时。

    :param payload: 一批阅读片段
    :param user: 当前读者
    :return: 新写入的条数
    """
    return Response(success=True, data={"count": store.append(user.id, [row.model_dump() for row in payload.entries])})


@router.get("/reading/stats", summary="查询年度阅读统计")
def reading_stats(
    year: int | None = Query(None, ge=2000, le=2999, description="公历年份，默认今年"),
    user: Any = Depends(get_current_active_superuser),
) -> Response[dict[str, Any]]:
    """
    按北京时间汇总时长、热力图、连续天数和作品排行。

    :param year: 公历年份
    :param user: 当前读者
    :return: 年度统计
    """
    return Response(success=True, data=store.summary(user.id, year or datetime.now(store.ZONE).year))


@router.get("/smart-shelves", summary="读取跨设备智能书架")
def get_shelves(user: Any = Depends(get_current_active_superuser)) -> Response[dict[str, Any]]:
    """
    从未同步过时 ``saved`` 为假，由客户端上传本机已有书架。

    :param user: 当前读者
    :return: 是否保存过，以及书架列表
    """
    saved = store.document(user.id, _SHELVES)
    return Response(success=True, data={"saved": saved is not None, "shelves": saved["value"] if saved else []})


@router.put("/smart-shelves", summary="保存跨设备智能书架")
def save_shelves(payload: SmartShelfList, user: Any = Depends(get_current_active_superuser)) -> Response[dict[str, Any]]:
    """
    整体替换书架列表，名称不可重复。

    :param payload: 全部智能书架
    :param user: 当前读者
    :return: 保存后的书架列表
    """
    names = [shelf.name.strip() for shelf in payload.shelves]
    if len(set(names)) != len(names) or not all(names):
        raise HTTPException(422, "智能书架名称不能为空或重复")
    saved = store.document(user.id, _SHELVES, [shelf.model_dump() for shelf in payload.shelves])
    return Response(success=True, data={"saved": True, "shelves": saved["value"] if saved else []})
