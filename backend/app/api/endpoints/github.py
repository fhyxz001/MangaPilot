"""
GitHub 授权状态兼容接口。
"""

from fastapi import Depends

from app.api.dependencies.auth import get_current_active_superuser_async
from app.api.principal import ApiPrincipal
from app.api.response import ResponseAPIRouter
from app.schemas.response import Response as _SchemaResponse

router = ResponseAPIRouter()


@router.get(
    "/auth/status",
    summary="查询 GitHub Token 状态（MangaPilot 已移除授权流程，返回未配置）",
    response_model=_SchemaResponse[dict],
)
async def get_github_auth_status(
    _: ApiPrincipal = Depends(get_current_active_superuser_async),
) -> _SchemaResponse[dict]:
    """返回未配置的 GitHub Token 脱敏状态，避免设置页长期停留在检测中。"""
    return _SchemaResponse(
        success=True,
        data={
            "configured": False,
            "valid": None,
            "source": None,
            "login": None,
            "masked_token": None,
            "expires_at": None,
            "needs_reauthorization": False,
        },
    )
