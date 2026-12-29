"""
站点认证与索引资源的本地空实现。

MangaPilot 已移除上游作者认证与闭源站点资源包；提供与 ``sites.pyi`` 对齐的
占位实现，保证宿主模块、API 路由与 Docker 环境可以正常启动。
"""

from typing import Any, List, Optional, Tuple


class SitesHelper:
    """
    站点助手空实现：未加载外部站点认证/索引资源时返回空结果。
    """

    @property
    def auth_version(self) -> str:
        """返回认证资源版本（空实现）。"""
        return ""

    @property
    def indexer_version(self) -> str:
        """返回站点索引资源版本（空实现）。"""
        return ""

    @property
    def auth_level(self) -> int:
        """返回当前用户认证等级（空实现）。"""
        return 0

    def check(self, domain: str) -> Tuple[bool, str]:
        """未加载站点资源时返回不可用提示。"""
        return False, "站点资源未加载"

    def get_indexers(self) -> List[dict[str, Any]]:
        """返回空站点索引列表。"""
        return []

    async def async_get_indexers(self) -> List[dict[str, Any]]:
        """异步返回空站点索引列表。"""
        return []

    def get_indexer(self, domain: str) -> Optional[dict[str, Any]]:
        """未加载站点资源时返回 None。"""
        return None

    async def async_get_indexer(self, domain: str) -> Optional[dict[str, Any]]:
        """异步未加载站点资源时返回 None。"""
        return None

    def get_authsites(self) -> dict[str, Any]:
        """返回空认证站点配置。"""
        return {}

    def get_indexsites(self) -> dict[str, Any]:
        """返回空内置站点索引配置。"""
        return {}

    def check_user(
        self,
        site: Optional[str] = None,
        params: Optional[dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """MangaPilot 已移除作者站点认证。"""
        return False, "站点认证未启用"
