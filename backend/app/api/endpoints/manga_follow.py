"""由漫画路由挂载的追更管理接口。"""

from fastapi import Depends, HTTPException, Query

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.schemas.response import Response
from app.startup.composition.manga_follow import FollowRule, configure, enqueue, overview

router = ResponseAPIRouter(dependencies=[Depends(get_current_active_superuser)])


@router.get("/follow/list", summary="查看系列缺号及追更状态")
def list_follow(series_id: int | None = Query(None, gt=0)) -> Response[list[dict]]:
    """指定系列时也返回尚未保存的默认规则。"""
    try:
        return Response(success=True, data=overview(series_id))
    except LookupError as exc:
        raise HTTPException(404, detail="漫画系列不存在") from exc


@router.put("/follow/{series_id}", summary="保存追更设置")
def save_follow(series_id: int, rule: FollowRule, reset: bool = False) -> Response[dict]:
    """保存后按计划执行，不在请求线程触发联网。"""
    try:
        configure(series_id, rule, reset)
    except LookupError as exc:
        raise HTTPException(404, detail="漫画系列不存在") from exc
    return Response(success=True, message="追更设置已保存", data={})


@router.post("/follow/{series_id}/check", summary="立即执行一次追更检查")
def check_follow(series_id: int) -> Response[dict]:
    """通过现有持久化队列执行，遵循已保存的搜索和下载开关。"""
    try:
        enqueue(series_id)
    except LookupError as exc:
        raise HTTPException(404, detail="请先保存追更规则") from exc
    return Response(success=True, message="已请求追更检查", data={})


@router.delete("/follow/{series_id}", summary="移除追更规则")
def remove_follow(series_id: int) -> Response[dict]:
    """不删除已下载文件或已提交的下载任务。"""
    configure(series_id, None)
    return Response(success=True, message="已取消追更", data={})
