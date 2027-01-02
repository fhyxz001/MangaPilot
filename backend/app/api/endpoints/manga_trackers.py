"""
Bangumi 与 AniList 进度回写的状态、绑定和手动同步接口。
"""

from typing import Any, Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.settings import load_manga_settings
from app.schemas.response import Response
from app.startup.composition import manga_tracker as tracker
from app.startup.composition.manga import submit

router = ResponseAPIRouter(prefix="/trackers", dependencies=[Depends(get_current_active_superuser)])
_Source = Literal["bangumi", "anilist"]


class TokenCheck(BaseModel):
    """
    令牌核对参数。

    :ivar source: 需要核对的来源
    """

    source: _Source = Field(description="需要核对的来源")


class LinkRequest(BaseModel):
    """
    手动绑定远端条目的参数。

    :ivar source: 条目来源
    :ivar remote_id: 条目编号，留空恢复自动匹配
    """

    source: _Source = Field(description="条目来源")
    remote_id: str = Field("", max_length=20, description="条目编号，留空恢复自动匹配")


def _require_enabled() -> None:
    """
    没有开启任何来源时给出设置指引，避免产生空任务。

    :raises HTTPException: 尚未填写令牌或开启同步
    """
    if not tracker.enabled_trackers(load_manga_settings()):
        raise HTTPException(400, "请先在「设置 → 书库 → 进度同步」填写令牌并开启同步")


def _describe(owner: int, series_id: int) -> list[dict[str, Any]]:
    """
    读取系列绑定，并把系列缺失转为标准响应。

    :param owner: 当前读者编号
    :param series_id: 系列编号
    :return: 每个来源的绑定和最近结果
    :raises HTTPException: 系列不存在
    """
    try:
        return tracker.describe(owner, series_id)
    except LookupError as exc:
        raise HTTPException(404, "该漫画已移出书架") from exc


@router.post("/check", summary="核对 Bangumi 或 AniList 令牌")
def check_token(payload: TokenCheck) -> Response[dict[str, str]]:
    """
    使用已保存的令牌读取账号名称，不写入任何数据。

    :param payload: 需要核对的来源
    :return: 账号名称
    """
    try:
        name = tracker.whoami(payload.source)
    except tracker.TrackerError as exc:
        raise HTTPException(400, str(exc)) from exc
    return Response(success=True, message=f"令牌有效，账号：{name}", data={"username": name})


@router.post("/sync", summary="回写全部已标记或读过的系列")
def sync_all(user: Any = Depends(get_current_active_superuser)) -> Response[dict[str, Any]]:
    """
    加入任务队列逐个处理，可在任务中心查看未匹配的作品。

    :param user: 当前读者
    :return: 任务编号
    """
    _require_enabled()
    return Response(success=True, message="已开始同步阅读进度", data=submit("tracker", {"owner": user.id}))


@router.get("/series/{series_id}", summary="查看系列的远端绑定和同步结果")
def series_trackers(
    series_id: int, user: Any = Depends(get_current_active_superuser)
) -> Response[list[dict[str, Any]]]:
    """
    只读取本地记录，不访问网络。

    :param series_id: 系列编号
    :param user: 当前读者
    :return: 每个来源的绑定和最近结果
    """
    return Response(success=True, data=_describe(user.id, series_id))


@router.put("/series/{series_id}", summary="手动绑定远端条目")
def bind_series(
    series_id: int, payload: LinkRequest, user: Any = Depends(get_current_active_superuser)
) -> Response[list[dict[str, Any]]]:
    """
    保存后不立即回写，由下一次变更或手动同步触发。

    :param series_id: 系列编号
    :param payload: 来源和条目编号
    :param user: 当前读者
    :return: 更新后的绑定
    """
    _describe(user.id, series_id)
    try:
        tracker.set_link(user.id, series_id, payload.source, payload.remote_id)
    except tracker.TrackerError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(success=True, message="绑定已保存", data=_describe(user.id, series_id))


@router.post("/series/{series_id}/sync", summary="立即回写单个系列")
def sync_series(series_id: int, user: Any = Depends(get_current_active_superuser)) -> Response[dict[str, Any]]:
    """
    在当前请求内完成，便于详情页直接展示结果。

    :param series_id: 系列编号
    :param user: 当前读者
    :return: 更新后的绑定和本次说明
    """
    _require_enabled()
    _describe(user.id, series_id)
    result = tracker.run_sync(user.id, series_id)
    failures = [row["error"] for row in result.get("failures", [])]
    return Response(success=True, data={"items": _describe(user.id, series_id),
                                        "message": failures[0] if failures else result["message"]})
