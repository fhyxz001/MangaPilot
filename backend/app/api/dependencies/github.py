"""
GitHub API 的应用服务依赖。
"""

from fastapi import Depends, HTTPException

from app.api.context import get_host_runtime
from app.application.community.medals import CommunityMedalService
from app.startup.composition.context import HostRuntime


def get_community_medal_service(
    runtime: HostRuntime = Depends(get_host_runtime),
) -> CommunityMedalService:
    """
    复用实例启动装配的社区勋章服务，不在请求中构造网络客户端或缓存。

    :param runtime: 宿主运行时
    :return: 社区勋章服务
    """
    if runtime.system.github_community is None:
        raise HTTPException(status_code=503, detail="社区勋章服务尚未初始化")
    return runtime.system.github_community
