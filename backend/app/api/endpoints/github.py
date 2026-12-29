"""
GitHub 社区信息接口。

作者认证与 GitHub 授权流程已去除，仅保留社区勋章查询。
"""

from dataclasses import asdict

from fastapi import Depends

from app.api.dependencies.auth import get_current_active_superuser_async
from app.api.dependencies.github import get_community_medal_service
from app.api.principal import ApiPrincipal
from app.api.response import ResponseAPIRouter
from app.application.community.medals import CommunityMedalService
from app.schemas.github import GithubCommunityProfile
from app.schemas.response import Response as _SchemaResponse

router = ResponseAPIRouter()


@router.get(
    "/community",
    summary="查询当前 GitHub 用户的社区勋章",
    response_model=_SchemaResponse[GithubCommunityProfile],
)
async def get_community_profile(
    refresh: bool = False,
    _: ApiPrincipal = Depends(get_current_active_superuser_async),
    community: CommunityMedalService = Depends(get_community_medal_service),
) -> _SchemaResponse[GithubCommunityProfile]:
    """
    返回配置的 GitHub 身份社区勋章信息。

    :param refresh: 是否强制刷新
    :param _: 默认管理员主体
    :param community: 社区勋章服务
    :return: 社区勋章资料
    """
    profile = await community.profile(refresh=refresh)
    return _SchemaResponse(success=True, data=GithubCommunityProfile.model_validate(asdict(profile)))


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
