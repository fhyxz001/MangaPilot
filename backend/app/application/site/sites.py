"""
本地站点目录实现。

MangaPilot 已移除上游闭源站点资源包，改为直接读取站点管理中的本地站点表，
为内置站点爬虫（如 NexusPHP）提供可搜索的索引配置。
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

from sqlalchemy import select


def _build_indexer(site: Any) -> dict[str, Any]:
    """将站点数据库记录转换为索引模块使用的配置字典。"""
    raw_url = (getattr(site, "url", None) or getattr(site, "domain", None) or "").strip()
    if raw_url and not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"
    if raw_url and not raw_url.endswith("/"):
        raw_url += "/"
    return {
        "id": site.id,
        "name": site.name or site.domain or raw_url,
        "domain": raw_url,
        "url": raw_url,
        "pri": site.pri or 0,
        "cookie": site.cookie or "",
        "ua": site.ua,
        "proxy": bool(site.proxy),
        "timeout": site.timeout or 15,
        "result_num": 100,
        "parser": "NexusPhpSpider",
        "schema": "NexusPhp",
        "language": "",
        "downloader": site.downloader or "",
        "limit_interval": site.limit_interval or 0,
        "limit_count": site.limit_count or 0,
        "limit_seconds": site.limit_seconds or 0,
        "public": bool(site.public),
        "is_active": bool(site.is_active),
        "render": bool(site.render),
    }


def _match_site(indexer: dict[str, Any], domain: Optional[str]) -> bool:
    """比较索引配置与给定域名或地址。"""
    if not domain:
        return False
    target = str(domain).strip().lower().rstrip("/")
    site_url = str(indexer.get("url") or indexer.get("domain") or "").strip().lower().rstrip("/")
    site_domain = str(indexer.get("domain") or "").lower()
    hosts = {site_url, site_domain}
    for value in (site_url, site_domain):
        if "://" in value:
            hosts.add(value.split("://", 1)[1].split("/", 1)[0])
    return target in hosts


class SitesHelper:
    """
    站点助手：从本地站点表读取启用站点，作为站点搜索配置来源。
    """

    @property
    def auth_version(self) -> str:
        """返回认证资源版本（本地模式为空）。"""
        return ""

    @property
    def indexer_version(self) -> str:
        """返回站点索引资源版本（本地模式为空）。"""
        return "local"

    @property
    def auth_level(self) -> int:
        """本地模式不限制站点功能。"""
        return 2

    def check(self, domain: str) -> Tuple[bool, str]:
        """不执行外部站点资源流控检查。"""
        return False, ""

    def _load_sites(self) -> List[Any]:
        """同步读取启用的站点记录。"""
        try:
            from app.db.models.site import Site
            from app.db.session import SessionFactory

            with SessionFactory() as session:
                rows = session.execute(
                    select(Site).where(Site.is_active.is_(True)).order_by(Site.pri.asc(), Site.id.asc())
                ).scalars().all()
                return list(rows)
        except Exception:
            return []

    async def _async_load_sites(self) -> List[Any]:
        """异步读取启用的站点记录。"""
        try:
            from app.db.models.site import Site
            from app.db.session import AsyncSessionFactory

            async with AsyncSessionFactory() as session:
                result = await session.execute(
                    select(Site).where(Site.is_active.is_(True)).order_by(Site.pri.asc(), Site.id.asc())
                )
                return list(result.scalars().all())
        except Exception:
            return []

    def get_indexers(self) -> List[dict[str, Any]]:
        """返回本地已启用站点对应的索引配置。"""
        return [_build_indexer(site) for site in self._load_sites()]

    async def async_get_indexers(self) -> List[dict[str, Any]]:
        """异步返回本地已启用站点对应的索引配置。"""
        return [_build_indexer(site) for site in await self._async_load_sites()]

    def get_indexer(self, domain: str) -> Optional[dict[str, Any]]:
        """按域名或地址查找启用站点配置。"""
        for indexer in self.get_indexers():
            if _match_site(indexer, domain):
                return indexer
        return None

    async def async_get_indexer(self, domain: str) -> Optional[dict[str, Any]]:
        """异步按域名或地址查找启用站点配置。"""
        for indexer in await self.async_get_indexers():
            if _match_site(indexer, domain):
                return indexer
        return None

    def get_authsites(self) -> dict[str, Any]:
        """返回空认证站点配置。"""
        return {}

    def get_indexsites(self) -> dict[str, Any]:
        """返回本地站点配置字典，键为站点地址。"""
        return {str(item.get("url") or item.get("domain")): item for item in self.get_indexers()}

    def check_user(
        self,
        site: Optional[str] = None,
        params: Optional[dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """MangaPilot 不启用作者站点认证。"""
        return False, "站点认证未启用"
