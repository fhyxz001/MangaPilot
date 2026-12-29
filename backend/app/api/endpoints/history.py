"""
提供下载历史查询与删除接口。

整理历史接口已随媒体整理去除；认证去除后下载历史恒为全局查询。
"""

from typing import Any, List

from fastapi import Depends, Response

from app.api.dependencies.auth import require_operation_token, require_web_operation
from app.api.dependencies.history import (
    get_download_history_mutation_command,
    get_history_query_service,
)
from app.api.response import (
    COLLECTION_TOTAL_HEADER,
    COLLECTION_TOTAL_OPENAPI_KEY,
    PositiveCountParam,
    PositivePageParam,
    ResponseAPIRouter,
)
from app.application.history import DownloadHistoryMutationCommand, HistoryQueryService
from app.schemas.history import DownloadHistory as _SchemaDownloadHistory
from app.schemas.response import Response as _SchemaResponse
from app.schemas.token import TokenPayload as _SchemaTokenPayload

router = ResponseAPIRouter()


@router.get(
    "/download",
    summary="查询下载历史记录",
    response_model=List[_SchemaDownloadHistory],
    openapi_extra={COLLECTION_TOTAL_OPENAPI_KEY: True},
)
async def download_history(
    response: Response,
    page: PositivePageParam = 1,
    count: PositiveCountParam = 30,
    query: HistoryQueryService = Depends(get_history_query_service),
    _: _SchemaTokenPayload = Depends(require_operation_token("download.history.list")),
) -> Any:
    """
    按下载时间倒序分页查询下载历史记录，并通过响应头写入精确总数。

    :param response: 由 FastAPI 注入的响应对象，用于设置集合总数响应头
    :param page: 页码，从 1 开始，最小为 1；直接调用传入 None 时默认第 1 页
    :param count: 每页最多返回条数，最小为 1；直接调用传入 None 时默认 30 条
    :param query: 下载与整理历史查询服务
    :param _: 已验证的访问令牌载荷
    :return: 当前分页窗口内的下载历史记录列表
    """
    page = page if page is not None else 1
    count = count if count is not None else 30
    results = await query.list_download(page=page, count=count)
    if response is not None:
        response.headers[COLLECTION_TOTAL_HEADER] = str(await query.count_download())
    return results


@router.delete(
    "/download",
    summary="删除下载历史记录",
    response_model=_SchemaResponse[None],
)
def delete_download_history(
    history_in: _SchemaDownloadHistory,
    command: DownloadHistoryMutationCommand = Depends(get_download_history_mutation_command),
    _: Any = Depends(require_web_operation("download.history.delete")),
) -> Any:
    """
    删除下载历史记录
    """
    result = command.delete(history_in.id)
    return _SchemaResponse(success=result.success, message=result.message)


