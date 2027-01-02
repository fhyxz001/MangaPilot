"""
探索页多数据源适配器（kzz.moe、Bangumi 排行、AniList 热门）。

统一将不同数据源的榜单列表、作品详情和封面获取转换为前端探索页共享结构，
并对公共榜单查询增加短时内存缓存以降低上游限流压力。
"""

from __future__ import annotations

import re
import threading
import time
from html import unescape
from typing import Any, Literal, Optional
from urllib.parse import quote

from app.adapters.network.http import RequestUtils
from app.application.manga.bangumi import (
    BangumiClient,
    BangumiError,
    BangumiNotFound,
    SUBJECT_TYPE_LABELS,
    USER_AGENT,
    fetch_bangumi_relations,
    fetch_cover_image,
    get_bangumi_api_key,
    subject_to_candidate,
)
from app.application.manga.bangumi_archive import browse_archive_books, get_archive_relations
from app.application.manga.kzz import (
    KzzAuthError,
    KzzError,
    KzzNotFound,
    fetch_explore_detail as fetch_kzz_detail,
    fetch_explore_image,
    fetch_explore_list as fetch_kzz_list,
)
from app.application.manga.settings import load_manga_settings
from app.runtime.log import logger

ExploreSource = Literal["kzz", "bangumi", "anilist"]

_LIST_CACHE_TTL = 300.0
_DETAIL_CACHE_TTL = 600.0
_ANILIST_INTERVAL = 2.05
_ANILIST_URL = "https://graphql.anilist.co"
_PROXY_IMAGE_PATH = "/api/v1/manga/proxy-image"

_cache_lock = threading.Lock()
_list_cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_detail_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_anilist_lock = threading.Lock()
_anilist_next = 0.0

_ANILIST_SORTS: dict[str, str] = {
    "trending": "TRENDING_DESC",
    "popularity": "POPULARITY_DESC",
    "score": "SCORE_DESC",
    "favourites": "FAVOURITES_DESC",
    "newest": "START_DATE_DESC",
    # 兼容 3D 书店或旧排序参数
    "sortpoint": "TRENDING_DESC",
    "count_push": "POPULARITY_DESC",
    "count_rise": "TRENDING_DESC",
    "newadd": "START_DATE_DESC",
    "lastupdate": "UPDATED_AT_DESC",
}

_ANILIST_STATUS_LABELS: dict[str, str] = {
    "FINISHED": "已完结",
    "RELEASING": "连载中",
    "NOT_YET_RELEASED": "未发布",
    "CANCELLED": "已取消",
    "HIATUS": "休刊",
}

_ANILIST_COUNTRY_LABELS: dict[str, tuple[str, str]] = {
    "JP": ("日本", "日语"),
    "KR": ("韩国", "韩语"),
    "CN": ("中国大陆", "中文"),
    "TW": ("中国台湾", "繁体中文"),
}

_ANILIST_RELATION_LABELS: dict[str, str] = {
    "ADAPTATION": "改编",
    "PREQUEL": "前传",
    "SEQUEL": "续集",
    "PARENT": "主线",
    "SIDE_STORY": "番外篇",
    "CHARACTER": "角色出演",
    "SUMMARY": "总集篇",
    "ALTERNATIVE": "不同演绎",
    "SPIN_OFF": "衍生",
    "OTHER": "其他",
    "SOURCE": "原作",
    "COMPILATION": "合集",
    "CONTAINS": "收录",
}

_BANGUMI_BOOK_CAT_TAGS: dict[str, str] = {
    "1001": "漫画",
    "1002": "小说",
    "1003": "画集",
}

_ANILIST_LIST_QUERY = """
query(
  $page: Int!,
  $perPage: Int!,
  $sort: [MediaSort!],
  $genre: String,
  $country: CountryCode,
  $status: MediaStatus
) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { currentPage lastPage hasNextPage total }
    media(
      type: MANGA,
      format_not_in: [NOVEL],
      isAdult: false,
      sort: $sort,
      genre: $genre,
      countryOfOrigin: $country,
      status: $status
    ) {
      id
      title { native english romaji }
      status
      countryOfOrigin
      startDate { year month }
      volumes
      chapters
      averageScore
      popularity
      favourites
      trending
      genres
      coverImage { extraLarge large }
      staff(perPage: 6) {
        edges { role node { name { full native } } }
      }
      siteUrl
    }
  }
}
"""

_ANILIST_DETAIL_QUERY = """
query($id: Int!) {
  Media(id: $id, type: MANGA) {
    id
    title { native english romaji }
    synonyms
    status
    format
    countryOfOrigin
    startDate { year month day }
    endDate { year month day }
    volumes
    chapters
    description(asHtml: false)
    genres
    tags { name rank isMediaSpoiler }
    averageScore
    meanScore
    popularity
    favourites
    trending
    coverImage { extraLarge large }
    staff(perPage: 10) {
      edges { role node { name { full native } } }
    }
    stats {
      scoreDistribution { score amount }
      statusDistribution { status amount }
    }
    relations {
      edges {
        relationType(version: 2)
        node {
          id
          type
          format
          title { native english romaji }
          coverImage { large medium }
          siteUrl
        }
      }
    }
    siteUrl
  }
}
"""


class ExploreSourceError(RuntimeError):
    """
    探索数据源通用异常（非 kzz Cookie 失效）。
    """


class ExploreSourceNotFound(ExploreSourceError):
    """
    目标探索条目不存在。
    """


def _proxy_image(url: Optional[str]) -> str:
    """
    将允许域名下的远端封面转为受站内代理的图片地址。

    :param url: 原始 HTTPS 封面 URL
    :return: 站内代理路径或空字符串
    """
    if not url:
        return ""
    return f"{_PROXY_IMAGE_PATH}?url={quote(str(url).strip(), safe='')}"


def _cache_get(store: dict[Any, tuple[float, Any]], key: Any) -> Any:
    """
    读取未过期的内存缓存项。
    """
    now = time.monotonic()
    with _cache_lock:
        entry = store.get(key)
        if entry and entry[0] > now:
            return entry[1]
    return None


def _cache_set(store: dict[Any, tuple[float, Any]], key: Any, value: Any, ttl: float) -> None:
    """
    写入带 TTL 的内存缓存，并在超过容量上限时清理过期键。
    """
    now = time.monotonic()
    with _cache_lock:
        if len(store) >= 128:
            expired = [k for k, (exp, _) in store.items() if exp <= now]
            for k in expired:
                store.pop(k, None)
            if len(store) >= 128:
                oldest = min(store.items(), key=lambda pair: pair[1][0])[0]
                store.pop(oldest, None)
        store[key] = (now + ttl, value)


def _anilist_graphql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
    """
    向 AniList GraphQL 接口发送限速请求并返回 ``data`` 载荷。

    :param query: GraphQL 查询语句
    :param variables: 查询变量字典
    :return: 响应中的 ``data`` 对象
    :raises ExploreSourceError: 网络错误、限流或响应异常
    """
    global _anilist_next
    with _anilist_lock:
        delay = _anilist_next - time.monotonic()
        if delay > 2.5:
            raise ExploreSourceError(f"AniList 请求过于频繁，请在 {int(delay) + 1} 秒后重试")
        if delay > 0:
            time.sleep(delay)
        _anilist_next = time.monotonic() + _ANILIST_INTERVAL
        client = RequestUtils(
            ua=USER_AGENT,
            timeout=12,
            verify=True,
            accept_type="application/json",
            content_type="application/json",
        )
        response = client.request(
            "POST",
            _ANILIST_URL,
            json={"query": query, "variables": variables},
            allow_redirects=False,
        )
        if response is not None and response.status_code == 429:
            retry = response.headers.get("Retry-After", "").strip()
            seconds = int(retry) if retry.isdecimal() and len(retry) < 10 else 60
            _anilist_next = time.monotonic() + min(600, max(5, seconds))
            raise ExploreSourceError(f"AniList 请求限流，请在 {min(600, max(5, seconds))} 秒后重试")

    if response is None:
        raise ExploreSourceError("无法连接 AniList，请检查网络或代理设置")
    try:
        body = response.json()
    except ValueError as error:
        raise ExploreSourceError(f"AniList 返回了无法解析的响应（HTTP {response.status_code}）") from error
    if response.status_code == 404:
        raise ExploreSourceNotFound("AniList 漫画条目不存在")
    if response.status_code != 200 or not isinstance(body, dict) or body.get("errors") or body.get("data") is None:
        errors = body.get("errors") if isinstance(body, dict) else None
        if isinstance(errors, list) and any(
            isinstance(e, dict) and e.get("status") == 404 for e in errors
        ):
            raise ExploreSourceNotFound("AniList 漫画条目不存在")
        raise ExploreSourceError(f"AniList 服务返回异常（HTTP {response.status_code}）")
    return body["data"]


def _anilist_authors(row: dict[str, Any]) -> list[str]:
    """
    提取 AniList 漫画条目的主要作者与画师姓名。
    """
    authors: list[str] = []
    for edge in (row.get("staff") or {}).get("edges") or []:
        role = str(edge.get("role") or "").lower()
        if any(tag in role for tag in ("story", "art", "original creator", "author")):
            node_name = (edge.get("node") or {}).get("name") or {}
            text = str(node_name.get("native") or node_name.get("full") or "").strip()
            if text:
                authors.append(text)
    return list(dict.fromkeys(authors))


def _format_anilist_date(date_obj: Any) -> str:
    """
    将 AniList ``{year, month, day}`` 格式化为日期字符串。
    """
    if not isinstance(date_obj, dict) or not date_obj.get("year"):
        return ""
    year = int(date_obj["year"])
    month = date_obj.get("month")
    day = date_obj.get("day")
    if month and day:
        return f"{year:04d}-{int(month):02d}-{int(day):02d}"
    if month:
        return f"{year:04d}-{int(month):02d}"
    return f"{year:04d}"


def _anilist_list(
    *,
    page: int = 1,
    sort: str = "trending",
    category: str = "",
    region: str = "all",
    status: str = "all",
) -> dict[str, Any]:
    """
    查询 AniList 热门/人气/高分漫画榜。
    """
    safe_page = max(1, int(page or 1))
    gql_sort = _ANILIST_SORTS.get(str(sort or "").strip().lower(), "TRENDING_DESC")
    genre = str(category or "").strip() or None
    country = str(region or "").strip().upper()
    if country not in {"JP", "KR", "CN", "TW"}:
        country = None
    media_status = str(status or "").strip().upper()
    if media_status not in {"RELEASING", "FINISHED", "HIATUS", "NOT_YET_RELEASED", "CANCELLED"}:
        media_status = None

    cache_key = ("anilist", safe_page, gql_sort, genre, country, media_status)
    cached = _cache_get(_list_cache, cache_key)
    if cached is not None:
        return cached

    variables: dict[str, Any] = {
        "page": safe_page,
        "perPage": 24,
        "sort": [gql_sort],
    }
    if genre:
        variables["genre"] = genre
    if country:
        variables["country"] = country
    if media_status:
        variables["status"] = media_status

    data = _anilist_graphql(_ANILIST_LIST_QUERY, variables)
    page_obj = data.get("Page") or {}
    page_info = page_obj.get("pageInfo") or {}
    media_rows = page_obj.get("media") or []

    items: list[dict[str, Any]] = []
    for idx, row in enumerate(media_rows):
        if not isinstance(row, dict) or not row.get("id"):
            continue
        titles = row.get("title") or {}
        title = str(titles.get("native") or titles.get("english") or titles.get("romaji") or "").strip()
        if not title:
            continue
        cover_obj = row.get("coverImage") or {}
        raw_cover = cover_obj.get("extraLarge") or cover_obj.get("large")
        country_code = str(row.get("countryOfOrigin") or "").upper()
        _, lang_label = _ANILIST_COUNTRY_LABELS.get(country_code, ("", ""))
        score_raw = row.get("averageScore")
        score = round(float(score_raw) / 10.0, 1) if score_raw else None
        rank_no = (safe_page - 1) * 24 + idx + 1
        items.append({
            "comic_id": str(row["id"]),
            "source": "anilist",
            "title": title,
            "authors": _anilist_authors(row),
            "cover_url": _proxy_image(raw_cover),
            "last_update": _format_anilist_date(row.get("startDate")),
            "score": score,
            "rank": rank_no,
            "status": _ANILIST_STATUS_LABELS.get(str(row.get("status") or ""), ""),
            "language": lang_label,
            "source_url": str(row.get("siteUrl") or f"https://anilist.co/manga/{row['id']}"),
        })

    last_page = int(page_info.get("lastPage") or (1 if items else 0))
    # AniList 返回的最大页数可能极大，限制展示上限以免分页器失真。
    total_pages = min(last_page, 200) if last_page else (safe_page + 1 if page_info.get("hasNextPage") else safe_page)
    result = {
        "source": "anilist",
        "items": items,
        "total_pages": max(total_pages, 1 if items else 0),
        "current_page": int(page_info.get("currentPage") or safe_page),
        "page": safe_page,
    }
    _cache_set(_list_cache, cache_key, result, _LIST_CACHE_TTL)
    return result


def _anilist_detail(comic_id: str) -> dict[str, Any]:
    """
    查询单个 AniList 漫画详情，包含评分分布与关联条目。
    """
    cid = str(comic_id or "").strip()
    if not cid.isdigit():
        raise ExploreSourceError("AniList 条目 ID 必须为数字")
    cache_key = ("anilist", cid)
    cached = _cache_get(_detail_cache, cache_key)
    if cached is not None:
        return cached

    data = _anilist_graphql(_ANILIST_DETAIL_QUERY, {"id": int(cid)})
    row = data.get("Media")
    if not isinstance(row, dict) or not row.get("id"):
        raise ExploreSourceNotFound("AniList 漫画条目不存在")

    titles = row.get("title") or {}
    title = str(titles.get("native") or titles.get("english") or titles.get("romaji") or "").strip()
    alt_titles = list(dict.fromkeys(
        str(t).strip()
        for t in (*titles.values(), *(row.get("synonyms") or []))
        if isinstance(t, str) and t.strip() and t.strip() != title
    ))
    cover_obj = row.get("coverImage") or {}
    raw_cover = cover_obj.get("extraLarge") or cover_obj.get("large")
    country_code = str(row.get("countryOfOrigin") or "").upper()
    region_label, lang_label = _ANILIST_COUNTRY_LABELS.get(country_code, ("", ""))

    # 将 10~100 分分布归并为 5 档星级条
    stats = row.get("stats") or {}
    star_counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
    rating_total = 0
    for bucket in stats.get("scoreDistribution") or []:
        try:
            sc = int(bucket.get("score") or 0)
            amt = int(bucket.get("amount") or 0)
        except (TypeError, ValueError):
            continue
        if amt <= 0:
            continue
        rating_total += amt
        star = 5 if sc >= 90 else 4 if sc >= 70 else 3 if sc >= 50 else 2 if sc >= 30 else 1
        star_counts[star] += amt
    rating_distribution = (
        [{"star": s, "percent": round(star_counts[s] * 100.0 / rating_total, 1)} for s in (5, 4, 3, 2, 1)]
        if rating_total > 0
        else []
    )

    status_map = {
        str(entry.get("status") or ""): int(entry.get("amount") or 0)
        for entry in (stats.get("statusDistribution") or [])
        if isinstance(entry, dict)
    }

    category_items: list[dict[str, Any]] = [
        {"name": str(g), "count": None} for g in (row.get("genres") or []) if str(g).strip()
    ]
    for tag in row.get("tags") or []:
        if not isinstance(tag, dict) or tag.get("isMediaSpoiler"):
            continue
        tag_name = str(tag.get("name") or "").strip()
        if tag_name and all(item["name"] != tag_name for item in category_items):
            category_items.append({"name": tag_name, "count": tag.get("rank")})
        if len(category_items) >= 18:
            break

    relations: list[dict[str, Any]] = []
    for edge in (row.get("relations") or {}).get("edges") or []:
        node = edge.get("node") or {}
        if not node.get("id"):
            continue
        ntitles = node.get("title") or {}
        ntitle = str(ntitles.get("native") or ntitles.get("english") or ntitles.get("romaji") or "").strip()
        ntype = str(node.get("type") or "")
        nformat = str(node.get("format") or "")
        ncover = (node.get("coverImage") or {}).get("large") or (node.get("coverImage") or {}).get("medium")
        relations.append({
            "id": str(node["id"]),
            "type": 1 if ntype == "MANGA" else 2 if ntype == "ANIME" else 0,
            "type_label": "轻小说" if nformat == "NOVEL" else ("漫画" if ntype == "MANGA" else ("动画" if ntype == "ANIME" else ntype or "关联")),
            "relation": _ANILIST_RELATION_LABELS.get(str(edge.get("relationType") or ""), str(edge.get("relationType") or "关联")),
            "title": ntitle or f"#{node['id']}",
            "cover_url": _proxy_image(ncover),
            "url": str(node.get("siteUrl") or ""),
            "explore_source": "anilist" if ntype == "MANGA" and nformat != "NOVEL" else None,
        })

    score_raw = row.get("averageScore") or row.get("meanScore")
    score = round(float(score_raw) / 10.0, 1) if score_raw else None
    badges = [b for b in (region_label, f"{row['volumes']} 卷" if row.get("volumes") else "", f"{row['chapters']} 话" if row.get("chapters") else "") if b]
    description = unescape(re.sub(r"<[^>]*>", "", str(row.get("description") or ""))).strip()

    detail = {
        "comic_id": cid,
        "source": "anilist",
        "book_id": cid,
        "title": title,
        "alt_titles": alt_titles,
        "badges": badges,
        "authors": _anilist_authors(row),
        "status": _ANILIST_STATUS_LABELS.get(str(row.get("status") or ""), ""),
        "region": region_label,
        "language": lang_label,
        "last_publish": _format_anilist_date(row.get("startDate")),
        "last_update": _format_anilist_date(row.get("endDate")),
        "publisher": "",
        "scanner": "",
        "maintainer": "",
        "subscribe_count": status_map.get("PLANNING"),
        "favorite_count": row.get("favourites"),
        "read_count": status_map.get("COMPLETED") or status_map.get("CURRENT"),
        "heat_score": row.get("popularity"),
        "categories": [item["name"] for item in category_items],
        "category_items": category_items,
        "score": score,
        "rating_count": rating_total or None,
        "rating_distribution": rating_distribution,
        "cover_url": _proxy_image(raw_cover),
        "remote_cover_url": raw_cover or "",
        "description": description,
        "volumes": [],
        "relations": relations,
        "source_url": str(row.get("siteUrl") or f"https://anilist.co/manga/{cid}"),
    }
    _cache_set(_detail_cache, cache_key, detail, _DETAIL_CACHE_TTL)
    return detail


def _bangumi_token() -> str:
    """
    读取系统或书库设置中的 Bangumi Token。
    """
    return get_bangumi_api_key() or load_manga_settings().bangumi_token


def _bangumi_rating_distribution(subject: dict[str, Any]) -> list[dict[str, Any]]:
    """
    将 Bangumi 1~10 分评分计数归并为 5 档星级分布百分比。
    """
    rating = subject.get("rating") if isinstance(subject.get("rating"), dict) else {}
    counts = rating.get("count") if isinstance(rating.get("count"), dict) else {}
    if not counts:
        return []
    star_counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
    total = 0
    for key, val in counts.items():
        try:
            point = int(key)
            amt = int(val or 0)
        except (TypeError, ValueError):
            continue
        if amt <= 0:
            continue
        total += amt
        star = 5 if point >= 9 else 4 if point >= 7 else 3 if point >= 5 else 2 if point >= 3 else 1
        star_counts[star] += amt
    if total <= 0:
        return []
    return [{"star": s, "percent": round(star_counts[s] * 100.0 / total, 1)} for s in (5, 4, 3, 2, 1)]


def _bangumi_list(
    *,
    page: int = 1,
    sort: str = "rank",
    category: str = "",
    book_cat: str = "1001",
    year: str = "",
) -> dict[str, Any]:
    """
    查询 Bangumi 书籍/漫画排行榜，限流或网络异常时自动回退本地 Bangumi Archive。
    """
    safe_page = max(1, int(page or 1))
    safe_sort = {
        "rank": "rank",
        "score": "score",
        "heat": "heat",
        "date": "date",
        "sortpoint": "rank",
        "count_push": "heat",
        "count_rise": "heat",
        "newadd": "date",
        "lastupdate": "date",
    }.get(str(sort or "").strip().lower(), "rank")
    clean_cat = str(category or "").strip()
    clean_book_cat = str(book_cat or "1001").strip()
    if clean_book_cat not in {"1001", "1002", "1003", "all"}:
        clean_book_cat = "1001"
    year_int = int(year) if re.fullmatch(r"(19|20)\d{2}", str(year or "").strip()) else None

    cache_key = ("bangumi", safe_page, safe_sort, clean_cat, clean_book_cat, year_int)
    cached = _cache_get(_list_cache, cache_key)
    if cached is not None:
        return cached

    per_page = 24
    offset = (safe_page - 1) * per_page
    token = _bangumi_token()
    try:
        with BangumiClient(token=token) as client:
            if safe_sort in {"rank", "date"} and not clean_cat:
                cat_param = int(clean_book_cat) if clean_book_cat.isdigit() else None
                raw = client.browse_subjects(
                    cat=cat_param,
                    series=True,
                    sort=safe_sort,
                    year=year_int,
                    limit=per_page,
                    offset=offset,
                )
            else:
                meta_tags: list[str] = []
                if clean_book_cat in _BANGUMI_BOOK_CAT_TAGS:
                    meta_tags.append(_BANGUMI_BOOK_CAT_TAGS[clean_book_cat])
                if clean_cat:
                    meta_tags.append(clean_cat)
                raw = client.search_subjects_filtered(
                    keyword="",
                    sort="rank" if safe_sort == "date" else safe_sort,
                    meta_tags=meta_tags,
                    year=year_int,
                    limit=per_page,
                    offset=offset,
                )
    except BangumiError as error:
        fallback = browse_archive_books(
            sort=safe_sort,
            page=safe_page,
            limit=per_page,
            category=clean_cat,
            book_cat=clean_book_cat,
            year=str(year_int or ""),
        )
        if fallback is not None:
            logger.info(f"Bangumi 排行在线请求失败，已回退本地 Archive：{error}")
            return fallback
        raise ExploreSourceError(str(error)) from error

    rows = raw.get("data") or []
    total = int(raw.get("total") or 0)
    items: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        candidate = subject_to_candidate(row)
        if not candidate["title"]:
            continue
        status_label = {
            "ongoing": "连载中",
            "completed": "已完结",
            "hiatus": "休刊",
            "cancelled": "停刊",
        }.get(str(candidate.get("status") or ""), "")
        items.append({
            "comic_id": str(candidate["id"]),
            "source": "bangumi",
            "title": candidate["title"],
            "authors": candidate.get("authors") or [],
            "cover_url": candidate.get("cover_url") or "",
            "last_update": str(row.get("date") or ""),
            "score": round(float(candidate["rating"]), 1) if candidate.get("rating") else None,
            "rank": candidate.get("rating_rank"),
            "status": status_label,
            "language": "日语",
            "source_url": candidate.get("url") or f"https://bgm.tv/subject/{candidate['id']}",
        })
    total_pages = min(200, max(1, (total + per_page - 1) // per_page)) if total else (1 if items else 0)
    result = {
        "source": "bangumi",
        "items": items,
        "total_pages": total_pages,
        "current_page": safe_page,
        "page": safe_page,
    }
    _cache_set(_list_cache, cache_key, result, _LIST_CACHE_TTL)
    return result


def _bangumi_detail(comic_id: str) -> dict[str, Any]:
    """
    查询单个 Bangumi 书籍详情、评分分布与关联条目。
    """
    cid = str(comic_id or "").strip()
    if not cid.isdigit():
        raise ExploreSourceError("Bangumi 条目 ID 必须为数字")
    cache_key = ("bangumi", cid)
    cached = _cache_get(_detail_cache, cache_key)
    if cached is not None:
        return cached

    token = _bangumi_token()
    try:
        with BangumiClient(token=token) as client:
            subject = client.get_subject(cid)
            persons = client.get_persons(cid)
    except BangumiNotFound as error:
        raise ExploreSourceNotFound("Bangumi 条目不存在") from error
    except BangumiError as error:
        raise ExploreSourceError(str(error)) from error

    candidate = subject_to_candidate(subject, persons)
    raw_tags = subject.get("tags") if isinstance(subject.get("tags"), list) else []
    category_items = [
        {"name": str(t["name"]).strip(), "count": int(t.get("count") or 0) or None}
        for t in sorted(
            (item for item in raw_tags if isinstance(item, dict) and item.get("name")),
            key=lambda item: (-int(item.get("count") or 0), str(item.get("name"))),
        )[:20]
    ]
    collection = subject.get("collection") if isinstance(subject.get("collection"), dict) else {}

    # 优先复用本地 Bangumi Archive 的条目关联，缺失时在线补查
    relations = get_archive_relations(int(cid))
    if relations is None:
        try:
            relations = fetch_bangumi_relations(cid, token=token)
        except BangumiError:
            relations = []
    compact_relations = [
        {
            **rel,
            "explore_source": "bangumi" if rel.get("type") == 1 else None,
        }
        for rel in (relations or [])
        if not rel.get("is_volume_edition")
    ][:24]

    status_label = {
        "ongoing": "连载中",
        "completed": "已完结",
        "hiatus": "休刊",
        "cancelled": "停刊",
    }.get(str(candidate.get("status") or ""), "")
    badges = [
        b
        for b in (
            f"排名 #{candidate['rating_rank']}" if candidate.get("rating_rank") else "",
            f"{candidate['volumes']} 卷" if candidate.get("volumes") else "",
            f"{candidate['chapters']} 话" if candidate.get("chapters") else "",
        )
        if b
    ]
    alt_titles = [t for t in (candidate.get("aliases") or []) if t != candidate["title"]]
    detail = {
        "comic_id": cid,
        "source": "bangumi",
        "book_id": cid,
        "title": candidate["title"],
        "alt_titles": alt_titles,
        "badges": badges,
        "authors": candidate.get("authors") or [],
        "status": status_label,
        "region": "日本",
        "language": "日语",
        "last_publish": str(subject.get("date") or (candidate.get("year") or "")),
        "last_update": "",
        "publisher": candidate.get("publisher") or "",
        "scanner": "",
        "maintainer": "",
        "subscribe_count": collection.get("wish"),
        "favorite_count": collection.get("collect"),
        "read_count": collection.get("doing"),
        "heat_score": candidate.get("rating_total"),
        "categories": [item["name"] for item in category_items],
        "category_items": category_items,
        "score": round(float(candidate["rating"]), 1) if candidate.get("rating") else None,
        "rating_count": candidate.get("rating_total"),
        "rating_distribution": _bangumi_rating_distribution(subject),
        "cover_url": candidate.get("cover_url") or "",
        "remote_cover_url": candidate.get("remote_cover_url") or "",
        "description": candidate.get("summary") or "",
        "volumes": [],
        "relations": compact_relations,
        "source_url": candidate.get("url") or f"https://bgm.tv/subject/{cid}",
    }
    _cache_set(_detail_cache, cache_key, detail, _DETAIL_CACHE_TTL)
    return detail


def fetch_multi_explore_list(
    source: ExploreSource = "kzz",
    *,
    page: int = 1,
    category: str = "",
    region: str = "all",
    status: str = "all",
    sort: str = "",
    lang: str = "all",
    size: str = "all",
    color: bool = False,
    hd: bool = False,
    year: str = "",
    book_cat: str = "1001",
) -> dict[str, Any]:
    """
    按数据源分派探索列表查询。

    :param source: 探索来源（``kzz``、``bangumi``、``anilist``）
    :param page: 从 1 开始的页码
    :param category: 题材或标签
    :param region: 地区过滤
    :param status: 连载状态过滤
    :param sort: 排序方式
    :param lang: kzz 语言过滤
    :param size: kzz 篇幅过滤
    :param color: kzz 彩色过滤
    :param hd: kzz 高清过滤
    :param year: Bangumi 年份过滤
    :param book_cat: Bangumi 书籍子类（1001/1002/1003/all）
    :return: 统一格式的探索列表字典
    """
    if source == "anilist":
        return _anilist_list(
            page=page,
            sort=sort or "trending",
            category=category,
            region=region,
            status=status,
        )
    if source == "bangumi":
        return _bangumi_list(
            page=page,
            sort=sort or "rank",
            category=category,
            book_cat=book_cat,
            year=year,
        )
    data = fetch_kzz_list(
        page,
        category=category,
        region=region,
        status=status,
        sort=sort or "sortpoint",
        lang=lang,
        size=size,
        color=color,
        hd=hd,
    )
    data["source"] = "kzz"
    return data


def fetch_multi_explore_detail(source: ExploreSource, comic_id: str) -> dict[str, Any]:
    """
    按数据源分派探索详情查询。

    :param source: 探索来源
    :param comic_id: 对应来源的条目编号
    :return: 统一格式的探索详情字典
    """
    if source == "anilist":
        return _anilist_detail(comic_id)
    if source == "bangumi":
        return _bangumi_detail(comic_id)
    data = fetch_kzz_detail(comic_id)
    data["source"] = "kzz"
    return data


def fetch_multi_explore_cover_bytes(source: ExploreSource, detail: dict[str, Any]) -> bytes:
    """
    按来源下载探索条目封面原始字节，供加入本地书库追更时缓存使用。

    :param source: 探索来源
    :param detail: ``fetch_multi_explore_detail`` 返回的详情字典
    :return: 图片原始字节
    """
    if source == "kzz":
        cover = str(detail.get("cover_url") or "")
        return fetch_explore_image(cover)[0]
    remote = str(detail.get("remote_cover_url") or "")
    return fetch_cover_image(remote)[0]


__all__ = [
    "ExploreSource",
    "ExploreSourceError",
    "ExploreSourceNotFound",
    "SUBJECT_TYPE_LABELS",
    "KzzAuthError",
    "KzzError",
    "KzzNotFound",
    "fetch_multi_explore_list",
    "fetch_multi_explore_detail",
    "fetch_multi_explore_cover_bytes",
]
