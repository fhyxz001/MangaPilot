"""AniList GraphQL 与 MangaDex REST 漫画元数据映射。"""

import re
import time
from collections.abc import Callable
from html import unescape
from threading import Lock
from typing import Any
from urllib.parse import quote
from uuid import UUID

from app.application.manga.bangumi import BangumiError, BangumiNotFound

SOURCES = ("bangumi", "anilist", "mangadex")
Transport = Callable[[str, str, dict[str, Any]], tuple[int, Any, str]]
_transport: Transport | None = None
_locks = {key: Lock() for key in SOURCES}
_next = dict.fromkeys(SOURCES, 0.0)

_FIELDS = """
  id title { native english romaji } synonyms status countryOfOrigin
  startDate { year } volumes chapters description(asHtml:false) genres averageScore
  coverImage { extraLarge large } staff(perPage:8) { edges { role node { name { full native } } } }
"""
_SEARCH = "query($q:String!,$limit:Int!){Page(page:1,perPage:$limit){media(type:MANGA,search:$q,format_not_in:[NOVEL]){" + _FIELDS + "}}}"
_DETAIL = "query($id:Int!){Media(id:$id,type:MANGA,format_not_in:[NOVEL]){" + _FIELDS + "}}"


def configure_transport(transport: Transport) -> None:
    """启动时注入宿主 HTTP 适配器。"""
    global _transport
    _transport = transport


def normalize_id(source: str, value: str) -> str:
    """在发出请求之前检查数字条目 ID 或 MangaDex UUID。"""
    if source == "mangadex":
        try:
            return str(UUID(value))
        except ValueError as error:
            raise BangumiError("MangaDex 条目 ID 应为 UUID") from error
    if source not in SOURCES or not re.fullmatch(r"[0-9]{1,10}", value) or not 0 < int(value) <= 2147483647:
        raise BangumiError("无效的数据源或条目 ID")
    return str(int(value))


def _request(source: str, sid: str, payload: dict) -> dict:
    """来源分别限速，单个来源冷却时快速返回并允许切换其他来源。"""
    if _transport is None:
        raise BangumiError("元数据网络服务尚未初始化")
    with _locks[source]:
        delay = _next[source] - time.monotonic()
        if delay > 2.1:
            raise BangumiError(f"请求限流，请在 {int(delay) + 1} 秒后重试")
        if delay > 0:
            time.sleep(delay)
        _next[source] = time.monotonic() + (2.05 if source == "anilist" else 0.3)
        status, body, retry = _transport(source, sid, payload)
        if status == 429:
            seconds = int(retry) if retry.isdecimal() and len(retry) < 12 else 60
            if seconds > 1000000000:
                seconds -= int(time.time())
            _next[source] = time.monotonic() + min(3600, max(3, seconds))
            raise BangumiError("请求限流，请稍后重试")
    if status == 404 and sid:
        raise BangumiNotFound("漫画条目不存在")
    if not status:
        raise BangumiError("网络连接失败或请求超时")
    if status != 200 or not isinstance(body, dict) or body.get("errors") or body.get("data") is None:
        raise BangumiError(f"元数据服务返回异常（HTTP {status}）")
    return body["data"]


def _unique(values: list) -> list[str]:
    """去空、去重并保持原顺序。"""
    return list(dict.fromkeys(v.strip() for v in values if isinstance(v, str) and v.strip()))


def _count(value: Any) -> int | None:
    """仅接受正整数，保留未知卷数语义。"""
    return int(value) if re.fullmatch(r"[1-9]\d{0,7}", str(value)) else None


def _anilist(row: dict) -> dict:
    """将 AniList 百分制评分及作品、人员字段转成漫画库格式。"""
    names = row["title"]
    native = names.get("native")
    country = row.get("countryOfOrigin")
    cover = row.get("coverImage") or {}
    authors = []
    for edge in (row.get("staff") or {}).get("edges") or []:
        if any(role in edge["role"].lower() for role in ("story", "art", "original creator", "author")):
            name = edge["node"]["name"]
            authors.append(name.get("native") or name.get("full"))
    return {
        "title": native or names.get("english") or names.get("romaji"),
        "title_ja": native if country == "JP" else None,
        "title_zh": native if country in ("CN", "TW") else None,
        "title_en": names.get("english"),
        "aliases": _unique([*names.values(), *(row.get("synonyms") or [])]),
        "status": {"FINISHED": "completed", "RELEASING": "ongoing", "HIATUS": "hiatus",
                   "CANCELLED": "cancelled"}.get(row.get("status"), "unknown"),
        "authors": _unique(authors), "tags": _unique(row.get("genres") or []),
        "year": _count((row.get("startDate") or {}).get("year")),
        "volumes": _count(row.get("volumes")), "chapters": _count(row.get("chapters")),
        "rating": row["averageScore"] / 10 if row.get("averageScore") else None,
        "summary": unescape(re.sub(r"<[^>]*>", "", row.get("description") or "")),
        "remote_cover_url": cover.get("extraLarge") or cover.get("large"),
        "url": f"https://anilist.co/manga/{row['id']}",
        "language": {"JP": "ja", "KR": "ko", "CN": "zh", "TW": "zh"}.get(country),
    }


def _mangadex(row: dict) -> dict:
    """提取 MangaDex 多语言标题、作者和封面关系。"""
    attrs = row["attributes"]
    names = dict(attrs["title"])
    aliases = list(names.values())
    for group in attrs.get("altTitles") or []:
        for lang, name in group.items():
            names.setdefault(lang, name)
            aliases.append(name)
    authors, cover = [], None
    for rel in row.get("relationships") or []:
        info = rel.get("attributes") or {}
        if rel["type"] in ("artist", "author"):
            authors.append(info.get("name"))
        elif rel["type"] == "cover_art" and info.get("fileName"):
            cover = f"https://uploads.mangadex.org/covers/{row['id']}/{quote(info['fileName'], safe='')}"
    desc = attrs.get("description") or {}
    zh = names.get("zh") or names.get("zh-hk")
    tags = [tag["attributes"]["name"].get("en") for tag in attrs.get("tags") or []]
    return {
        "title": zh or names.get("ja") or names.get("en") or next(iter(names.values()), None),
        "title_zh": zh, "title_ja": names.get("ja"), "title_en": names.get("en"),
        "aliases": _unique(aliases), "authors": _unique(authors), "tags": _unique(tags),
        "summary": desc.get("zh") or desc.get("zh-hk") or desc.get("en") or desc.get("ja") or "",
        "year": _count(attrs.get("year")), "volumes": _count(attrs.get("lastVolume")),
        "chapters": _count(attrs.get("lastChapter")), "language": attrs.get("originalLanguage"),
        "status": attrs["status"] if attrs.get("status") in ("ongoing", "completed", "hiatus", "cancelled") else "unknown",
        "remote_cover_url": cover, "url": f"https://mangadex.org/title/{row['id']}",
    }


def fetch_candidates(source: str, *, sid: str = "", keyword: str = "", limit: int = 8) -> list[dict]:
    """查询单源列表或详情；单条损坏不影响其他结果，全部损坏时禁止缓存空结果。"""
    try:
        if source == "anilist":
            payload = {"query": _DETAIL if sid else _SEARCH,
                       "variables": {"id": int(sid)} if sid else {"q": keyword, "limit": limit}}
            data = _request(source, sid, payload)
            rows = [data["Media"]] if sid else data["Page"]["media"]
        else:
            params = {"includes[]": ["author", "artist", "cover_art"]}
            if not sid:
                params.update({"title": keyword, "limit": limit, "order[relevance]": "desc"})
            data = _request(source, sid, params)
            rows = [data] if sid else data
    except (KeyError, TypeError, ValueError) as error:
        raise BangumiError("元数据响应格式错误") from error
    if not isinstance(rows, list):
        raise BangumiError("元数据响应缺少列表")
    results = {}
    for row in rows:
        try:
            identifier = normalize_id(source, str(row["id"]))
            item = _anilist(row) if source == "anilist" else _mangadex(row)
            if not item["title"] or (sid and identifier != sid):
                continue
            cover = item["remote_cover_url"]
            item.update(source=source, id=identifier, circles=[],
                        cover_url=f"/api/v1/manga/proxy-image?url={quote(cover, safe='')}" if cover else None)
            results[identifier] = item
        except (KeyError, TypeError, ValueError, AttributeError, BangumiError):
            continue
    if rows and not results:
        raise BangumiError("缺少有效漫画条目或条目 ID 不符")
    return list(results.values())[:limit]
