"""
本地站点目录与专站搜索适配器映射。

读取本地站点表，按站点显式覆盖、域名归属或凭据特征自动匹配专站爬虫
（如 M-Team、朱雀、HDDolby、HDArea、ColaPT、RousiPro、SunnyPT、Piggo、
Yema、Milkie、FluxTorrent、StageAbove、HaiDan、TorrentLeech 与通用 NexusPHP），
并补全专站所需的 ``apikey``、``token`` 与自定义 API 地址。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Tuple
from urllib.parse import urlsplit

from sqlalchemy import select

from app.domain import site as site_rules


@dataclass(frozen=True, slots=True)
class SpecializedParserSpec:
    """
    声明单个受支持站点搜索适配器的元数据。

    :param name: 索引模块 ``SPIDER_PARSER_CLASSES`` 中的精确键名
    :param label: 界面展示名称
    :param schema: 对应的用户资料解析框架名（``SiteSchema`` 值）
    :param auth_mode: 建议的凭据方式（``cookie``、``apikey`` 或 ``token``）
    :param domains: 默认自动识别的主域名列表
    :param description: 简短适配器说明
    :param extra_settings: 合并到索引字典的额外站点选项
    """

    name: str
    label: str
    schema: str
    auth_mode: str
    domains: tuple[str, ...] = ()
    description: str = ""
    extra_settings: tuple[tuple[str, Any], ...] = ()


SPECIALIZED_PARSER_SPECS: tuple[SpecializedParserSpec, ...] = (
    SpecializedParserSpec(
        name="NexusPhpSpider",
        label="通用 NexusPHP（默认）",
        schema="NexusPhp",
        auth_mode="cookie",
        domains=("azusa.wiki",),
        description="标准 NexusPHP torrents.php 列表搜索，适合大多数 Cookie 站点",
    ),
    SpecializedParserSpec(
        name="mTorrent",
        label="M-Team（mTorrent API）",
        schema="MTorrent",
        auth_mode="apikey",
        domains=("m-team.cc", "m-team.io"),
        description="使用 M-Team 开放 API 搜索与换票，请填写 API Key",
    ),
    SpecializedParserSpec(
        name="TNodeSpider",
        label="朱雀（TNode API）",
        schema="TNode",
        auth_mode="cookie",
        domains=("zhuque.in",),
        description="TNode 页面令牌与 JSON 搜索接口",
    ),
    SpecializedParserSpec(
        name="HDDolby",
        label="HDDolby（API）",
        schema="HDDolby",
        auth_mode="apikey",
        domains=("hddolby.com",),
        description="HDDolby API 搜索并生成 downhash 下载链接",
    ),
    SpecializedParserSpec(
        name="HDArea",
        label="高清视界 HDArea（REST API）",
        schema="HDArea",
        auth_mode="apikey",
        domains=("hdarea.club", "hdarea.co"),
        description="高清视界开放 REST API，不依赖 Cookie",
    ),
    SpecializedParserSpec(
        name="ColaPT",
        label="可乐 ColaPT（开放 API）",
        schema="ColaPT",
        auth_mode="apikey",
        domains=("colapt.com",),
        description="可乐开放 API，请填写具读取与下载权限的 API Key",
    ),
    SpecializedParserSpec(
        name="RousiPro",
        label="Rousi.pro（PeerGo API）",
        schema="RousiPro",
        auth_mode="apikey",
        domains=("rousi.pro",),
        description="Rousi.pro PeerGo 兼容 API，需 torrent:read 与 torrent:download 权限",
    ),
    SpecializedParserSpec(
        name="SunnyPT",
        label="SunnyPT（API）",
        schema="SunnyPT",
        auth_mode="apikey",
        domains=("sunnypt.top",),
        description="SunnyPT 开放 API 搜索适配器",
    ),
    SpecializedParserSpec(
        name="Piggo",
        label="猪猪 Piggo（实验室 API）",
        schema="Piggo",
        auth_mode="apikey",
        domains=("piggo.me",),
        description="猪猪实验室长期存取令牌 API，可填入 API Key 或 Token",
    ),
    SpecializedParserSpec(
        name="Yema",
        label="野马 YemaPT（开放 API）",
        schema="Yema",
        auth_mode="apikey",
        domains=("yemapt.org",),
        description="YemaPT 开放 API，未填 API Key 时支持旧 Cookie 连接检测",
        extra_settings=(("legacy_cookie_test", True),),
    ),
    SpecializedParserSpec(
        name="StageAbove",
        label="戏台之上 StageAbove（API）",
        schema="StageAbove",
        auth_mode="token",
        domains=("stageabove.top",),
        description="戏台之上 Bearer Token API，可填入 API Key 或 Token",
    ),
    SpecializedParserSpec(
        name="FluxTorrent",
        label="FluxTorrent 兼容层（API）",
        schema="FluxTorrent",
        auth_mode="apikey",
        domains=(),
        description="支持 fxo_ 开放 API Token 的 FluxTorrent 兼容站点",
    ),
    SpecializedParserSpec(
        name="Milkie",
        label="Milkie（JSON API）",
        schema="NexusPhp",
        auth_mode="apikey",
        domains=("milkie.cc",),
        description="Milkie JSON API，请填写 API Key",
    ),
    SpecializedParserSpec(
        name="Haidan",
        label="海胆 HaiDan（API）",
        schema="NexusPhp",
        auth_mode="cookie",
        domains=("haidan.video",),
        description="海胆站点分组搜索适配器",
    ),
    SpecializedParserSpec(
        name="TorrentLeech",
        label="TorrentLeech（JSON）",
        schema="TorrentLeech",
        auth_mode="cookie",
        domains=("torrentleech.org", "torrentleech.cc", "torrentleech.me"),
        description="TorrentLeech JSON 浏览与搜索接口",
    ),
)

_PARSERS_BY_NAME: dict[str, SpecializedParserSpec] = {
    spec.name: spec for spec in SPECIALIZED_PARSER_SPECS
}
_PARSERS_BY_DOMAIN: dict[str, SpecializedParserSpec] = {
    domain: spec
    for spec in SPECIALIZED_PARSER_SPECS
    for domain in spec.domains
}
_PARSER_ALIASES: dict[str, str] = {
    "MTorrent": "mTorrent",
    "TNode": "TNodeSpider",
    "NexusPhp": "NexusPhpSpider",
}


def _extract_hosts(value: Optional[str]) -> tuple[str, str]:
    """
    提取完整主机名与注册主域名，统一小写。

    :param value: 站点 URL 或域名字符串
    :return: ``(hostname, registered_domain)`` 二元组
    """
    text = str(value or "").strip()
    if not text:
        return "", ""
    candidate = text if "://" in text else f"https://{text}"
    hostname = (urlsplit(candidate).hostname or "").strip().lower().rstrip(".")
    registered = site_rules.extract_domain(candidate).strip().lower().rstrip(".")
    return hostname, registered


def resolve_parser_spec(
    *,
    url: Optional[str] = None,
    domain: Optional[str] = None,
    note: Any = None,
    apikey: Optional[str] = None,
    token: Optional[str] = None,
) -> tuple[SpecializedParserSpec, bool]:
    """
    按显式配置、域名匹配与凭据特征解析站点搜索适配器。

    优先级：
    1. ``note["parser"]`` 中的显式适配器名称（非 ``auto``）
    2. URL 或 ``domain`` 匹配的已知专站域名
    3. ``fxo_`` 开头的 FluxTorrent 开放 API 令牌
    4. 默认回退到 ``NexusPhpSpider``

    :param url: 站点地址
    :param domain: 站点主域名键
    :param note: 站点备注（可为含 ``parser`` 的字典）
    :param apikey: 站点 API Key
    :param token: 站点 Token
    :return: ``(匹配的适配器规格, 是否来自显式覆写)``
    """
    if isinstance(note, dict):
        raw_override = str(note.get("parser") or "").strip()
        if raw_override and raw_override.lower() != "auto":
            canonical = _PARSER_ALIASES.get(raw_override, raw_override)
            if canonical in _PARSERS_BY_NAME:
                return _PARSERS_BY_NAME[canonical], True

    for candidate in (url, domain):
        hostname, registered = _extract_hosts(candidate)
        for key in (hostname, registered):
            if key and key in _PARSERS_BY_DOMAIN:
                return _PARSERS_BY_DOMAIN[key], False
        if hostname:
            for known_domain, spec in _PARSERS_BY_DOMAIN.items():
                if hostname.endswith(f".{known_domain}"):
                    return spec, False

    credential = str(apikey or "").strip() or str(token or "").strip()
    if credential.startswith("fxo_"):
        return _PARSERS_BY_NAME["FluxTorrent"], False

    return _PARSERS_BY_NAME["NexusPhpSpider"], False


def list_specialized_parsers() -> list[dict[str, Any]]:
    """
    返回所有内置站点搜索适配器清单，供前端站点表单展示与自动匹配提示。

    :return: 适配器元数据字典列表
    """
    return [
        {
            "name": spec.name,
            "label": spec.label,
            "schema": spec.schema,
            "auth_mode": spec.auth_mode,
            "domains": list(spec.domains),
            "description": spec.description,
        }
        for spec in SPECIALIZED_PARSER_SPECS
    ]


def _build_indexer(site: Any) -> dict[str, Any]:
    """
    将站点数据库记录转换为索引模块使用的完整配置字典。

    同时携带专站所需的 ``parser``、``schema``、``apikey``、``token`` 与可选 ``api_url``。

    :param site: ``Site`` ORM 实例或快照
    :return: 索引模块使用的站点配置字典
    """
    raw_url = (getattr(site, "url", None) or getattr(site, "domain", None) or "").strip()
    if raw_url and not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"
    if raw_url and not raw_url.endswith("/"):
        raw_url += "/"
    note = getattr(site, "note", None)
    apikey = str(getattr(site, "apikey", None) or "").strip()
    token = str(getattr(site, "token", None) or "").strip()
    spec, explicit_parser = resolve_parser_spec(
        url=raw_url,
        domain=getattr(site, "domain", None),
        note=note,
        apikey=apikey,
        token=token,
    )
    indexer: dict[str, Any] = {
        "id": site.id,
        "name": site.name or site.domain or raw_url,
        "domain": raw_url,
        "url": raw_url,
        "site_domain": getattr(site, "domain", None) or "",
        "pri": site.pri or 0,
        "rss": getattr(site, "rss", None) or "",
        "cookie": site.cookie or "",
        "ua": site.ua,
        "apikey": apikey,
        "token": token,
        "filter": getattr(site, "filter", None) or "",
        "proxy": bool(site.proxy),
        "timeout": site.timeout or 15,
        "result_num": 100,
        "parser": spec.name,
        "parser_explicit": explicit_parser,
        "schema": spec.schema,
        "language": "",
        "downloader": site.downloader or "",
        "limit_interval": site.limit_interval or 0,
        "limit_count": site.limit_count or 0,
        "limit_seconds": site.limit_seconds or 0,
        "public": bool(site.public),
        "is_active": bool(site.is_active),
        "render": bool(site.render),
    }
    for extra_key, extra_val in spec.extra_settings:
        indexer.setdefault(extra_key, extra_val)
    if isinstance(note, dict):
        api_url = str(note.get("api_url") or "").strip()
        if api_url:
            indexer["api_url"] = api_url
        api_domain = str(note.get("api_domain") or "").strip()
        if api_domain:
            indexer["api_domain"] = api_domain
    return indexer


def _match_site(indexer: dict[str, Any], domain: Optional[str]) -> bool:
    """
    比较索引配置与给定域名或地址，兼容主域名、子域名和完整 URL。

    :param indexer: 站点索引字典
    :param domain: 查询域名或地址
    :return: 匹配时返回 True
    """
    if not domain:
        return False
    target = str(domain).strip().lower().rstrip("/")
    target_host, target_registered = _extract_hosts(target)
    site_url = str(indexer.get("url") or indexer.get("domain") or "").strip().lower().rstrip("/")
    site_domain = str(indexer.get("site_domain") or "").strip().lower().rstrip("/")
    site_host, site_registered = _extract_hosts(site_url)
    candidates = {
        value
        for value in (site_url, site_domain, site_host, site_registered)
        if value
    }
    if target in candidates or (target_host and target_host in candidates):
        return True
    if target_registered and site_registered and target_registered == site_registered:
        return True
    return False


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
        """返回站点索引资源版本（本地模式包含内置专站适配）。"""
        return "local-specialized"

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
