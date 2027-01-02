"""
Bangumi 漫画元数据刮削客户端。

封装 Bangumi Open API（api.bgm.tv）：
- 书籍/漫画条目检索（v0 搜索，失败时回退旧版搜索接口）
- 条目详情与制作人员（persons）查询
- infobox / 标签 / 评分 / 册数 / 话数 / 连载状态归一化
- 标题相似度评分（供自动刮削筛选最佳候选）
- 封面下载并缓存到本地封面目录（避免依赖外链与防盗链）
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import httpx

from app.application.manga.settings import get_cover_cache_dir
from app.runtime.log import logger
from app.runtime.settings import get_runtime_setting

DEFAULT_API_BASE = "https://api.bgm.tv"
USER_AGENT = "MangaPilot/1.0 (https://github.com/fhyxz001/MangaPilot)"
_SUBJECT_TYPE_BOOK = 1
SUBJECT_TYPE_LABELS: dict[int, str] = {
    1: "书籍",
    2: "动画",
    3: "音乐",
    4: "游戏",
    6: "三次元",
}
_RELATION_CACHE_TTL = 600.0
_relation_cache_lock = threading.Lock()
_relation_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_DEFAULT_MIN_INTERVAL = 0.35
_PROXY_IMAGE_PATH = "/api/v1/manga/proxy-image"
_BANGUMI_IMAGE_HOSTS = frozenset({
    "lain.bgm.tv",
    "cover.bangumi.tv",
})
_ALLOWED_COVER_HOSTS = frozenset({
    "uploads.mangadex.org",
    "img.kitsu.app",
    "media.kitsu.io",
    "cdn.mangaupdates.com",
    "www.mangaupdates.com",
    "s4.anilist.co",
    "s.anilist.co",
    "lain.bgm.tv",
    "cover.bangumi.tv",
    "api.bgm.tv",
    "bgm.tv",
})
ALLOWED_COVER_HOSTS = _ALLOWED_COVER_HOSTS
_MAX_COVER_REDIRECTS = 3

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_VOLUME_SUFFIX_RE = re.compile(
    r"(?:\s*[\(（]\s*\d+\s*[\)）]|\s*第?\s*\d+\s*[卷册冊話话集]|\s+(?:vol\.?|volume)\s*\d+)\s*$",
    re.I,
)
_YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")

_ALIAS_KEYS = frozenset({"别名", "別名", "英文名", "罗马字", "罗马音", "其他名", "其他"})
_AUTHOR_KEYS = frozenset({"作者", "作画", "原作", "著者", "漫画家", "漫画", "绘者", "繪者", "插图", "插畫", "画师", "畫師"})
_CIRCLE_KEYS = frozenset({"社团", "社團", "制作", "同人", "出品"})
_STATUS_KEYS = frozenset({"连载状态", "連載狀態", "状态", "狀態"})
_PUBLISHER_KEYS = frozenset({"出版社"})
_MAGAZINE_KEYS = frozenset({"连载杂志", "連載雜誌"})
_VOLUME_COUNT_KEYS = frozenset({"册数", "冊數", "卷数", "巻数"})
_CHAPTER_COUNT_KEYS = frozenset({"话数", "話數", "章节数"})
_START_KEYS = frozenset({"开始", "開始", "连载开始", "发售日", "出版日"})
_END_KEYS = frozenset({"结束", "結束", "完结日", "完結日"})
_PERSON_AUTHOR_RELATIONS = ("作者", "作画", "原作", "著者", "漫画", "绘", "繪", "插画", "插畫")
_PERSON_IGNORE_RELATIONS = ("连载杂志", "連載雜誌", "出版社")

_rate_lock = threading.Lock()
_last_request_at = 0.0


class BangumiError(RuntimeError):
    """Bangumi 接口调用或数据解析失败。"""


class BangumiRateLimited(BangumiError):
    """服务限流时暂停请求，避免旧版搜索再次触发限流。"""


class BangumiNetworkError(BangumiError):
    """网络不可达或连接失败时抛出，避免继续回退同主机旧版接口。"""


class BangumiNotFound(BangumiError):
    """Bangumi 条目不存在。"""


class BangumiCoverHostError(BangumiError):
    """封面地址或重定向目标不在允许域名内。"""


_cooldown_until = 0.0


def bangumi_cooling_down() -> bool:
    """供批量任务在限流期间停止领取后续系列。"""
    return time.monotonic() < _cooldown_until


def _pause_requests(seconds: int) -> None:
    """手动检索和批量刮削共用服务端限流冷却时间。"""
    global _cooldown_until
    with _rate_lock:
        _cooldown_until = max(_cooldown_until, time.monotonic() + seconds)


def _throttle(min_interval: float) -> None:
    """全局限速，避免触发 Bangumi API 频率限制。"""
    global _last_request_at
    with _rate_lock:
        remaining = _cooldown_until - time.monotonic()
        if remaining > 0:
            raise BangumiRateLimited(f"Bangumi 限流中，请在 {int(remaining) + 1} 秒后重试")
        wait = min_interval - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()


def get_bangumi_api_key() -> str:
    """读取系统设置中的 Bangumi 开发者 API Key。"""
    try:
        return str(get_runtime_setting("BANGUMI_API_KEY", "") or "").strip()
    except Exception:
        return ""

def _resolve_proxy() -> Optional[str]:
    """读取系统级代理配置，未配置时返回 None（交由 httpx 读取环境变量）。"""
    try:
        proxy = str(get_runtime_setting("PROXY_HOST", "") or "").strip()
        return proxy or None
    except Exception:
        return None


def _normalize_base_url(raw: str) -> str:
    """规范化代理/API 基地址，缺少协议头时默认补全 https://。"""
    text = str(raw or "").strip().rstrip("/")
    if not text:
        return ""
    if not text.startswith(("http://", "https://")):
        text = f"https://{text}"
    return text


def _resolve_api_base() -> str:
    """读取系统级 Bangumi 代理配置，未启用或未配置时使用官方地址。"""
    try:
        if bool(get_runtime_setting("BANGUMI_PROXY_ENABLE", False)):
            domain = _normalize_base_url(get_runtime_setting("BANGUMI_API_DOMAIN", ""))
            if domain:
                return domain
    except Exception:
        pass
    return DEFAULT_API_BASE


def _resolve_image_proxy_base() -> Optional[str]:
    """读取系统级 Bangumi 图片代理域名（启用 Bangumi 代理时生效）。"""
    try:
        if bool(get_runtime_setting("BANGUMI_PROXY_ENABLE", False)):
            domain = _normalize_base_url(get_runtime_setting("BANGUMI_IMAGE_DOMAIN", ""))
            if domain:
                return domain
    except Exception:
        pass
    return None


def _strip_html(text: Any) -> str:
    if not text:
        return ""
    return _HTML_TAG_RE.sub("", str(text)).strip()


def _stringify(value: Any) -> str:
    """把 infobox 中各种形态的值转为去空白字符串。"""
    if value is None:
        return ""
    if isinstance(value, dict):
        return _stringify(value.get("v") or value.get("value") or "")
    if isinstance(value, (list, tuple)):
        parts = [_stringify(v) for v in value]
        return "、".join(p for p in parts if p)
    return str(value).replace("\u3000", " ").strip()


def _to_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    match = re.search(r"\d+", str(value))
    if not match:
        return None
    number = int(match.group(0))
    return number if number > 0 else None


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v and str(v).strip()))


def _extract_infobox(
    infobox: Any,
) -> tuple[dict[str, list[str]], list[str]]:
    """
    将 Bangumi infobox 整理为 {key: [values]}，并提取各版本/别名名称。

    条目可能包含「版本:东立版」等嵌套对象列表，其中「版本名」会作为别名返回。
    """
    fields: dict[str, list[str]] = {}
    extra_aliases: list[str] = []
    if not isinstance(infobox, list):
        return fields, extra_aliases
    for box in infobox:
        if not isinstance(box, dict):
            continue
        key = str(box.get("key") or "").strip()
        if not key:
            continue
        value = box.get("value")
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    sub_key = str(item.get("k") or "").strip()
                    sub_val = _stringify(item.get("v"))
                    if not sub_val:
                        continue
                    if sub_key in {"版本名", "中文名"} or sub_key in _ALIAS_KEYS:
                        extra_aliases.append(sub_val)
                    elif sub_key in _AUTHOR_KEYS:
                        fields.setdefault("作者", []).append(sub_val)
                    elif sub_key in _PUBLISHER_KEYS or sub_key in _MAGAZINE_KEYS:
                        fields.setdefault(sub_key, []).append(sub_val)
                else:
                    text = _stringify(item)
                    if text:
                        fields.setdefault(key, []).append(text)
        else:
            text = _stringify(value)
            if text:
                fields.setdefault(key, []).append(text)
    return fields, extra_aliases


def _first_field(fields: dict[str, list[str]], keys: frozenset[str]) -> str:
    for key in keys:
        for value in fields.get(key, []):
            if value:
                return value
    return ""


def _all_fields(fields: dict[str, list[str]], keys: frozenset[str]) -> list[str]:
    values: list[str] = []
    for key in keys:
        values.extend(fields.get(key, []))
    return values


def _normalize_status(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return "unknown"
    if any(word in text for word in ("未完结", "未完結", "连载中", "連載中", "连载", "連載", "releasing", "ongoing", "serializing")):
        return "ongoing"
    if any(word in text for word in ("已完结", "已完結", "完结", "完結", "completed", "finished", "complete")):
        return "completed"
    if any(word in text for word in ("休刊", "休载", "休載", "暂停", "hiatus")):
        return "hiatus"
    if any(word in text for word in ("腰斩", "腰斬", "停刊", "cancelled", "canceled", "discontinued")):
        return "cancelled"
    return "unknown"


def _resolve_status(
    subject: dict[str, Any],
    fields: dict[str, list[str]],
    tags: list[str],
) -> str:
    raw_status = _all_fields(fields, _STATUS_KEYS)
    for raw in raw_status:
        normalized = _normalize_status(raw)
        if normalized != "unknown":
            return normalized

    # 结束日期非空通常代表已完结；只有开始日期且未结束则视为连载中
    ended = any(str(v).strip() for v in _all_fields(fields, _END_KEYS))
    started = any(str(v).strip() for v in _all_fields(fields, _START_KEYS))
    if ended:
        return "completed"

    for tag in tags:
        normalized = _normalize_status(tag)
        if normalized != "unknown":
            return normalized

    if started:
        return "ongoing"
    return "unknown"


def _extract_year(subject: dict[str, Any], fields: dict[str, list[str]]) -> Optional[int]:
    for candidate in (
        subject.get("date"),
        _first_field(fields, _START_KEYS),
        _first_field(fields, _END_KEYS),
    ):
        if not candidate:
            continue
        match = _YEAR_RE.search(str(candidate))
        if match:
            return int(match.group(1))
    return None


def _parse_rating(subject: dict[str, Any]) -> tuple[Optional[float], Optional[int], Optional[int]]:
    rating = subject.get("rating") if isinstance(subject.get("rating"), dict) else {}
    score = rating.get("score")
    rank = rating.get("rank")
    total = rating.get("total")
    try:
        score_val = float(score) if score not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        score_val = None
    try:
        rank_val = int(rank) if rank not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        rank_val = None
    try:
        total_val = int(total) if total not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        total_val = None
    return score_val, rank_val, total_val


def _normalize_cover(url: Any) -> Optional[str]:
    if not url:
        return None
    text = str(url).strip()
    if text.startswith("//"):
        text = "https:" + text
    elif text.startswith("http://"):
        text = "https://" + text[len("http://"):]
    if not text.startswith(("http://", "https://")):
        return None
    return text


def _proxy_cover_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    return f"{_PROXY_IMAGE_PATH}?url={quote(url, safe='')}"


def subject_to_candidate(
    subject: dict[str, Any],
    persons: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """将 Bangumi 条目详情（v0 subject 结构）归一化为内部候选结构。"""
    subject_id = subject.get("id")
    name_ja = str(subject.get("name") or "").strip()
    name_zh = str(subject.get("name_cn") or "").strip()
    fields, extra_aliases = _extract_infobox(subject.get("infobox"))
    if not name_zh:
        name_zh = _first_field(fields, frozenset({"中文名"}))

    alias_values = [
        *_all_fields(fields, _ALIAS_KEYS),
        *extra_aliases,
    ]

    authors = _all_fields(fields, _AUTHOR_KEYS)
    for person in persons or []:
        if not isinstance(person, dict):
            continue
        person_name = str(person.get("name") or "").strip()
        if not person_name:
            continue
        relation = str(person.get("relation") or "").strip()
        career = [str(c).lower() for c in (person.get("career") or [])]
        if any(ignore in relation for ignore in _PERSON_IGNORE_RELATIONS):
            continue
        if any(key in relation for key in _PERSON_AUTHOR_RELATIONS) or "mangaka" in career:
            authors.append(person_name)

    circles = _all_fields(fields, _CIRCLE_KEYS)
    publisher = _first_field(fields, _PUBLISHER_KEYS) or _first_field(fields, _MAGAZINE_KEYS)

    raw_tags = subject.get("tags") if isinstance(subject.get("tags"), list) else []
    sorted_tags = sorted(
        (t for t in raw_tags if isinstance(t, dict) and t.get("name")),
        key=lambda t: (-int(t.get("count") or 0), str(t.get("name"))),
    )
    tags = _dedupe([str(t["name"]).strip() for t in sorted_tags])[:20]

    title_en = _first_field(fields, frozenset({"英文名"}))
    if not title_en:
        # 从别名中挑出纯拉丁字符的英文名
        for value in [name_ja, *alias_values, name_zh]:
            if value and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\s'&:.,!?+\-]+", value):
                title_en = value
                break

    aliases = _dedupe([
        name_zh,
        name_ja,
        title_en or "",
        *alias_values,
    ])

    images = subject.get("images") if isinstance(subject.get("images"), dict) else {}
    raw_cover = _normalize_cover(
        images.get("large")
        or images.get("common")
        or images.get("medium")
        or images.get("small")
        or subject.get("image")
    )

    volumes = _to_int(subject.get("volumes")) or _to_int(_first_field(fields, _VOLUME_COUNT_KEYS))
    chapters = _to_int(subject.get("eps")) or _to_int(_first_field(fields, _CHAPTER_COUNT_KEYS))
    score, rank, total = _parse_rating(subject)
    status = _resolve_status(subject, fields, tags)
    summary = _strip_html(subject.get("summary")).replace("\r\n", "\n")

    return {
        "source": "bangumi",
        "id": str(subject_id) if subject_id is not None else "",
        "title": name_zh or name_ja or str(subject.get("name") or ""),
        "title_zh": name_zh or None,
        "title_ja": name_ja or None,
        "title_en": title_en or None,
        "aliases": aliases,
        "authors": _dedupe(authors),
        "circles": _dedupe(circles),
        "tags": tags,
        "status": status,
        "publisher": publisher or None,
        "year": _extract_year(subject, fields),
        "summary": summary,
        "rating": score,
        "rating_rank": rank,
        "rating_total": total,
        "volumes": volumes,
        "chapters": chapters,
        "cover_url": _proxy_cover_url(raw_cover),
        "remote_cover_url": raw_cover,
        "language": "ja",
        "url": f"https://bgm.tv/subject/{subject_id}" if subject_id is not None else None,
    }


def _normalize_title_for_match(value: Any) -> str:
    text = str(value or "").lower().strip()
    text = re.sub(r"[\s\u3000·・\-_—–:：!！?？,，。.、'\"“”‘’()（）\[\]【】《》<>]+", "", text)
    return text


def title_match_score(query: str, candidate: dict[str, Any]) -> float:
    """计算检索词与候选条目的标题匹配度（0~1），用于排序与自动刮削阈值判断。"""
    normalized_query = _normalize_title_for_match(query)
    if not normalized_query:
        return 0.0
    titles = [
        candidate.get("title"),
        candidate.get("title_zh"),
        candidate.get("title_ja"),
        candidate.get("title_en"),
        *(candidate.get("aliases") or []),
    ]
    best = 0.0
    for raw in titles:
        title = _normalize_title_for_match(raw)
        if not title:
            continue
        if title == normalized_query:
            score = 1.0
        elif len(normalized_query) >= 2 and (normalized_query in title or title in normalized_query):
            shorter = min(len(title), len(normalized_query))
            longer = max(len(title), len(normalized_query))
            score = 0.78 + 0.12 * (shorter / longer)
        else:
            score = SequenceMatcher(None, normalized_query, title).ratio() * 0.85
        if score > best:
            best = score

    # 单行本/单卷候选优先度低于系列条目
    for key in ("title_ja", "title"):
        if _VOLUME_SUFFIX_RE.search(str(candidate.get(key) or "")):
            best -= 0.12
            break
    return round(max(0.0, min(1.0, best)), 4)


class BangumiClient:
    """带限速与重试的 Bangumi API 同步客户端。"""

    def __init__(
        self,
        token: str = "",
        *,
        base_url: str = "",
        timeout: float = 8.0,
        min_interval: float = _DEFAULT_MIN_INTERVAL,
    ) -> None:
        self.token = str(token or "").strip() or get_bangumi_api_key()
        self.base_url = _normalize_base_url(base_url) or _resolve_api_base()
        self.timeout = timeout
        self.min_interval = min_interval
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        client_kwargs: dict[str, Any] = {
            "timeout": timeout,
            "headers": headers,
            "follow_redirects": True,
        }
        proxy = _resolve_proxy()
        if proxy:
            client_kwargs["proxy"] = proxy
        self._http = httpx.Client(**client_kwargs)

    def __enter__(self) -> "BangumiClient":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        try:
            self._http.close()
        except Exception:
            pass

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"
        # 可选的人员信息和旧版兜底接口不重复等待，主请求仅重试一次。
        optional = path.endswith('/persons') or path.startswith('/search/subject/')
        attempts = 1 if optional else 2
        kwargs.setdefault('timeout', min(self.timeout, 4.0) if optional else self.timeout)
        last_error: Optional[Exception] = None
        for attempt in range(attempts):
            _throttle(self.min_interval)
            try:
                response = self._http.request(method, url, **kwargs)
            except httpx.HTTPError as error:
                last_error = error
                is_connect_err = isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout))
                if attempt + 1 < attempts:
                    time.sleep(0.6 * (attempt + 1))
                    continue
                if is_connect_err:
                    raise BangumiNetworkError(f"无法连接 Bangumi：{error}") from error
                raise BangumiError(f"无法连接 Bangumi：{error}") from error

            status = response.status_code
            if status == 404:
                raise BangumiNotFound("Bangumi 条目不存在")
            if status == 429:
                retry = response.headers.get("Retry-After", "").strip()
                delay = int(retry) if retry.isdecimal() and len(retry) <= 6 else 3
                _pause_requests(max(1, delay))
                if attempt + 1 < attempts and delay <= 5:
                    time.sleep(max(1, delay))
                    continue
                raise BangumiRateLimited(f"Bangumi 请求过于频繁，请在 {delay} 秒后重试")
            if status == 408 or status >= 500:
                last_error = BangumiError(f"Bangumi 接口返回 HTTP {status}")
                if attempt + 1 < attempts:
                    retry_after = response.headers.get("Retry-After") or ""
                    delay = 0.8 * (attempt + 1)
                    try:
                        if retry_after.strip():
                            delay = min(max(float(retry_after.strip()), 0.2), 5.0)
                    except ValueError:
                        pass
                    time.sleep(delay)
                    continue
                raise last_error
            if status >= 400:
                detail = ""
                try:
                    body = response.json()
                    if isinstance(body, dict):
                        detail = str(body.get("description") or body.get("title") or body.get("message") or "")
                except Exception:
                    detail = response.text[:160]
                if status in (400, 401, 403):
                    raise BangumiError(f"Bangumi 请求被拒绝（HTTP {status}）{('：' + detail) if detail else ''}")
                raise BangumiError(f"Bangumi 接口返回 HTTP {status}{('：' + detail) if detail else ''}")

            # 收藏写入成功时没有响应体。
            if status in (202, 204):
                return None
            try:
                return response.json()
            except ValueError as error:
                if attempt + 1 < attempts:
                    time.sleep(0.6)
                    continue
                raise BangumiError("Bangumi 返回了无法解析的数据") from error
        raise BangumiError(str(last_error or "Bangumi 请求失败"))

    def search_subjects(self, keyword: str, *, limit: int = 10) -> list[dict[str, Any]]:
        """检索 Bangumi 书籍/漫画条目，优先 v0 接口，失败时回退旧版搜索。"""
        query = str(keyword or "").strip()
        if not query:
            return []
        page_size = max(1, min(int(limit), 20))
        payload = {
            "keyword": query,
            "sort": "match",
            "filter": {"type": [_SUBJECT_TYPE_BOOK]},
        }
        try:
            data = self._request(
                "POST",
                "/v0/search/subjects",
                json=payload,
                params={"limit": page_size},
            )
            items = data.get("data") if isinstance(data, dict) else None
            if not isinstance(items, list):
                raise BangumiError("Bangumi 搜索响应缺少结果列表")
            return [item for item in items if isinstance(item, dict) and item.get("id")]
        except (BangumiRateLimited, BangumiNetworkError):
            raise
        except BangumiError as error:
            logger.warning(f"Bangumi v0 检索失败，尝试旧版接口：{error}")
            try:
                return self._legacy_search(query, limit=page_size)
            except BangumiNotFound:
                return []

    def _legacy_search(self, keyword: str, *, limit: int) -> list[dict[str, Any]]:
        data = self._request(
            "GET",
            f"/search/subject/{quote(keyword, safe='')}",
            params={"type": _SUBJECT_TYPE_BOOK, "responseGroup": "small", "max_results": limit},
        )
        if not isinstance(data, dict) or data.get("error") or data.get("code", 200) not in (0, 200):
            raise BangumiError("Bangumi 旧版搜索响应异常，请稍后重试")
        raw_items = data.get("list")
        if not isinstance(raw_items, list):
            if data.get("results") == 0:
                return []
            raise BangumiError("Bangumi 旧版搜索缺少结果列表")
        results: list[dict[str, Any]] = []
        for item in raw_items or []:
            if not isinstance(item, dict):
                continue
            results.append({
                "id": item.get("id"),
                "name": item.get("name") or "",
                "name_cn": item.get("name_cn") or "",
                "summary": item.get("summary") or "",
                "date": item.get("air_date") or "",
                "images": item.get("images") or {},
                "image": item.get("image"),
            })
        return results

    def get_subject(self, subject_id: Any) -> dict[str, Any]:
        sid = str(subject_id).strip()
        if not sid.isdigit():
            raise BangumiError("Bangumi 条目 ID 必须为数字")
        data = self._request("GET", f"/v0/subjects/{sid}")
        if not isinstance(data, dict) or str(data.get("id")) != str(int(sid)) or not (data.get("name") or data.get("name_cn")):
            raise BangumiError("Bangumi 条目详情不完整或 ID 不匹配，请稍后重试")
        if str(data.get("type", _SUBJECT_TYPE_BOOK)) != str(_SUBJECT_TYPE_BOOK):
            raise BangumiError("该 Bangumi 条目不是书籍，请选择漫画条目")
        return data

    def get_me(self) -> dict[str, Any]:
        """
        读取令牌对应的账号。

        :return: 账号信息，包含 ``username``
        :raises BangumiError: 令牌无效或响应不完整
        """
        data = self._request("GET", "/v0/me")
        if not isinstance(data, dict) or not data.get("username"):
            raise BangumiError("Bangumi 令牌无效，请重新生成")
        return data

    def get_collection(self, username: str, subject_id: str) -> dict[str, Any]:
        """
        读取用户对条目的现有收藏。

        :param username: 令牌对应的用户名
        :param subject_id: 条目编号
        :return: 收藏信息；尚未收藏时为空字典
        """
        try:
            data = self._request("GET", f"/v0/users/{quote(username, safe='')}/collections/{int(subject_id)}")
        except BangumiNotFound:
            return {}
        return data if isinstance(data, dict) else {}

    def save_collection(self, subject_id: str, payload: dict[str, Any]) -> None:
        """
        新增或修改当前用户的书籍收藏，未传入的字段保持不变。

        :param subject_id: 条目编号
        :param payload: 收藏类型、评分与卷话进度
        :raises BangumiError: 令牌无效或字段被拒绝
        """
        self._request("POST", f"/v0/users/-/collections/{int(subject_id)}", json=payload)

    def get_persons(self, subject_id: Any) -> list[dict[str, Any]]:
        sid = str(subject_id).strip()
        if not sid.isdigit():
            return []
        try:
            data = self._request("GET", f"/v0/subjects/{sid}/persons")
            return [item for item in (data or []) if isinstance(item, dict)]
        except BangumiError as error:
            logger.debug(f"获取 Bangumi 条目 {sid} 制作人员失败（忽略）：{error}")
            return []

    def get_subject_relations(self, subject_id: Any) -> list[dict[str, Any]]:
        """
        读取 Bangumi 条目的关联作品列表（``GET /v0/subjects/{id}/subjects``）。

        :param subject_id: Bangumi 数字条目 ID
        :return: 归一化后的关联条目字典列表
        """
        sid = str(subject_id).strip()
        if not sid.isdigit():
            raise BangumiError("Bangumi 条目 ID 必须为数字")
        data = self._request("GET", f"/v0/subjects/{sid}/subjects")
        if not isinstance(data, list):
            return []
        results: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for raw in data:
            if not isinstance(raw, dict):
                continue
            rel_id = str(raw.get("id") or "").strip()
            if not rel_id.isdigit():
                continue
            relation = str(raw.get("relation") or "").strip() or "关联"
            dedupe_key = (rel_id, relation)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            raw_type = raw.get("type")
            try:
                subject_type = int(raw_type) if raw_type is not None else 0
            except (TypeError, ValueError):
                subject_type = 0
            name_ja = str(raw.get("name") or "").strip()
            name_cn = str(raw.get("name_cn") or "").strip()
            images = raw.get("images") if isinstance(raw.get("images"), dict) else {}
            raw_cover = _normalize_cover(
                images.get("common")
                or images.get("medium")
                or images.get("large")
                or images.get("small")
                or raw.get("image")
            )
            results.append({
                "id": rel_id,
                "type": subject_type,
                "type_label": SUBJECT_TYPE_LABELS.get(subject_type, "其他"),
                "relation": relation,
                "is_volume_edition": relation in {"单行本", "單行本"},
                "name": name_ja,
                "name_cn": name_cn,
                "title": name_cn or name_ja or f"条目 #{rel_id}",
                "cover_url": _proxy_cover_url(raw_cover),
                "remote_cover_url": raw_cover,
                "score": None,
                "date": "",
                "url": f"https://bgm.tv/subject/{rel_id}",
                "source": "api",
            })
        return results

    def browse_subjects(
        self,
        *,
        subject_type: int = _SUBJECT_TYPE_BOOK,
        cat: Optional[int] = 1001,
        series: Optional[bool] = True,
        sort: str = "rank",
        year: Optional[int] = None,
        month: Optional[int] = None,
        limit: int = 24,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        调用 Bangumi v0 浏览接口（``GET /v0/subjects``），获取按排名或日期排序的条目列表。

        :param subject_type: 条目类型（1 为书籍）
        :param cat: 书籍子分类（1001 漫画、1002 小说、1003 画集，None 不限）
        :param series: 是否仅返回系列条目（排除单行本）
        :param sort: 排序方式（``rank`` 或 ``date``）
        :param year: 可选出版年份
        :param month: 可选出版月份
        :param limit: 每页数量（1~50）
        :param offset: 偏移量
        :return: 含 ``data``、``total``、``limit``、``offset`` 的原始分页字典
        """
        params: dict[str, Any] = {
            "type": int(subject_type),
            "sort": "date" if sort == "date" else "rank",
            "limit": max(1, min(int(limit), 50)),
            "offset": max(0, int(offset)),
        }
        if cat is not None:
            params["cat"] = int(cat)
        if series is not None and int(subject_type) == _SUBJECT_TYPE_BOOK:
            params["series"] = "true" if series else "false"
        if year is not None and 1900 <= int(year) <= 2100:
            params["year"] = int(year)
        if month is not None and 1 <= int(month) <= 12:
            params["month"] = int(month)
        data = self._request("GET", "/v0/subjects", params=params)
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise BangumiError("Bangumi 排行接口响应格式异常")
        return data

    def search_subjects_filtered(
        self,
        *,
        keyword: str = "",
        sort: str = "rank",
        tags: Optional[list[str]] = None,
        meta_tags: Optional[list[str]] = None,
        year: Optional[int] = None,
        limit: int = 24,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        调用 Bangumi v0 条件检索接口（``POST /v0/search/subjects``），支持热度、评分和标签排行。

        :param keyword: 关键词，留空表示按条件浏览榜单
        :param sort: 排序方式（``rank``、``heat``、``score`` 或 ``match``）
        :param tags: 用户标签过滤
        :param meta_tags: 公共元数据标签过滤（如 ``["漫画"]``）
        :param year: 可选发售年份过滤
        :param limit: 每页数量（1~50）
        :param offset: 偏移量
        :return: 含 ``data``、``total`` 的分页字典
        """
        safe_sort = sort if sort in {"rank", "heat", "score", "match"} else "rank"
        filter_body: dict[str, Any] = {
            "type": [_SUBJECT_TYPE_BOOK],
            "nsfw": False,
        }
        clean_meta = [str(tag).strip() for tag in (meta_tags or []) if str(tag).strip()]
        if clean_meta:
            filter_body["meta_tags"] = clean_meta
        clean_tags = [str(tag).strip() for tag in (tags or []) if str(tag).strip()]
        if clean_tags:
            filter_body["tag"] = clean_tags
        if year is not None and 1900 <= int(year) <= 2100:
            filter_body["air_date"] = [f">={int(year)}-01-01", f"<={int(year)}-12-31"]
        payload = {
            "keyword": str(keyword or "").strip(),
            "sort": safe_sort,
            "filter": filter_body,
        }
        params = {
            "limit": max(1, min(int(limit), 50)),
            "offset": max(0, int(offset)),
        }
        data = self._request("POST", "/v0/search/subjects", json=payload, params=params)
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise BangumiError("Bangumi 榜单检索响应格式异常")
        return data


def fetch_bangumi_relations(
    subject_id: Any,
    *,
    token: str = "",
    force_refresh: bool = False,
) -> list[dict[str, Any]]:
    """
    获取指定 Bangumi 条目的在线关联作品列表，带短时内存缓存。

    :param subject_id: Bangumi 条目 ID
    :param token: 可选 Bangumi Token
    :param force_refresh: 为 True 时忽略缓存重新请求接口
    :return: 归一化后的关联作品列表
    """
    sid = str(subject_id).strip()
    if not sid.isdigit():
        raise BangumiError("Bangumi 条目 ID 必须为数字")
    cache_key = f"{_resolve_api_base()}:{sid}"
    now = time.monotonic()
    if not force_refresh:
        with _relation_cache_lock:
            cached = _relation_cache.get(cache_key)
            if cached and cached[0] > now:
                return [dict(item) for item in cached[1]]
    with BangumiClient(token=token) as client:
        rows = client.get_subject_relations(sid)
    with _relation_cache_lock:
        if len(_relation_cache) > 256:
            expired = [k for k, (exp, _) in _relation_cache.items() if exp <= now]
            for k in expired:
                _relation_cache.pop(k, None)
            if len(_relation_cache) > 256:
                _relation_cache.clear()
        _relation_cache[cache_key] = (now + _RELATION_CACHE_TTL, [dict(item) for item in rows])
    return rows


def search_bangumi_candidates(
    query: str,
    *,
    limit: int = 8,
    token: str = "",
) -> list[dict[str, Any]]:
    """检索 Bangumi 漫画候选并按标题匹配度排序。"""
    page_size = max(1, min(int(limit), 20))
    with BangumiClient(token=token) as client:
        hits = client.search_subjects(query, limit=page_size)
        candidates: list[dict[str, Any]] = []
        # 搜索只消费列表，绑定时再补全单个条目，避免候选数量放大网络延迟。
        seen: set[str] = set()
        for hit in hits:
            sid = str(hit.get("id") or "")
            if not sid.isdigit() or sid in seen or str(hit.get("type", 1)) != "1":
                continue
            try:
                candidate = subject_to_candidate(hit)
            except (TypeError, ValueError, OverflowError) as error:
                logger.debug(f"忽略异常 Bangumi 候选 {sid}：{error}")
                continue
            if candidate["title"]:
                seen.add(sid)
                candidates.append(candidate)
    candidates.sort(
        key=lambda c: (
            title_match_score(query, c),
            float(c.get("rating") or 0.0),
            int(c.get("rating_total") or 0),
        ),
        reverse=True,
    )
    return candidates[:limit]


def fetch_bangumi_candidate(subject_id: Any, *, token: str = "") -> dict[str, Any]:
    """按 Bangumi 条目 ID 拉取完整详情并转换为候选结构。"""
    with BangumiClient(token=token) as client:
        subject = client.get_subject(subject_id)
        persons = client.get_persons(subject_id)
    return subject_to_candidate(subject, persons)


def fetch_cover_image(
    cover_url: Optional[str],
    *,
    timeout: float = 15.0,
) -> tuple[bytes, str]:
    """
    下载允许列表中的封面图片，逐跳校验重定向域名并支持系统代理与 BANGUMI_IMAGE_DOMAIN。

    图片 CDN 请求不携带任何授权令牌。
    """
    url = _normalize_cover(cover_url)
    if not url:
        raise BangumiCoverHostError(f"不支持的封面地址：{cover_url}")
    parsed = httpx.URL(url)
    host = (parsed.host or "").lower()
    if parsed.scheme != "https" or host not in _ALLOWED_COVER_HOSTS:
        raise BangumiCoverHostError(f"不支持的封面域名：{url}")

    allowed_hosts = set(_ALLOWED_COVER_HOSTS)
    allowed_schemes = {"https"}
    image_proxy_base = _resolve_image_proxy_base() if host in _BANGUMI_IMAGE_HOSTS else None
    if image_proxy_base:
        proxy_parsed = httpx.URL(image_proxy_base)
        proxy_host = (proxy_parsed.host or "").lower()
        if proxy_parsed.scheme in {"http", "https"} and proxy_host:
            base_path = proxy_parsed.path.rstrip("/")
            target_path = f"{base_path}{parsed.path}" if base_path else parsed.path
            url = str(proxy_parsed.copy_with(path=target_path, query=parsed.query or None, fragment=None))
            allowed_hosts.add(proxy_host)
            allowed_schemes.add(proxy_parsed.scheme)

    proxy = _resolve_proxy()
    client_kwargs: dict[str, Any] = {
        "follow_redirects": False,
        "timeout": timeout,
    }
    if proxy:
        client_kwargs["proxy"] = proxy

    current_url = url
    with httpx.Client(**client_kwargs) as client:
        for _ in range(_MAX_COVER_REDIRECTS + 1):
            cur = httpx.URL(current_url)
            cur_host = (cur.host or "").lower()
            if cur.scheme not in allowed_schemes or cur_host not in allowed_hosts:
                raise BangumiCoverHostError("封面重定向目标不在允许域名内")
            headers = {
                "User-Agent": USER_AGENT,
                "Referer": f"{cur.scheme}://{cur_host}/",
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            }
            response = client.get(current_url, headers=headers)
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location", "").strip()
                if not location:
                    raise BangumiError("封面重定向缺少目标地址")
                current_url = str(cur.join(location))
                continue
            if response.status_code != 200:
                raise BangumiError(f"下载封面失败：HTTP {response.status_code}")
            content_type = (response.headers.get("content-type") or "image/jpeg").split(";", 1)[0].strip().lower()
            if not content_type.startswith("image/"):
                raise BangumiError("封面响应不是图片")
            content = response.content
            if not content:
                raise BangumiError("封面内容为空")
            return content, content_type
    raise BangumiError("封面重定向次数过多")


def download_cover_to_cache(
    series_id: int,
    cover_url: Optional[str],
    *,
    token: str = "",
    timeout: float = 20.0,
) -> Optional[str]:
    """
    下载允许列表中的多源封面，保留旧缓存文件名前缀以兼容清理逻辑。

    token 参数仅供旧调用兼容，图片请求不携带授权信息。
    """
    url = _normalize_cover(cover_url)
    if not url:
        return None
    content, content_type = fetch_cover_image(url, timeout=timeout)

    ext = {"image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}.get(content_type, ".jpg")
    digest = hashlib.sha1(url.encode("utf-8", errors="ignore")).hexdigest()[:8]
    filename = f"bangumi-{int(series_id)}-{digest}{ext}"
    target_dir = get_cover_cache_dir()
    target = target_dir / filename
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_bytes(content)
    temp.replace(target)
    return filename


def remove_cached_cover(filename: Optional[str]) -> None:
    """删除本地缓存的刮削封面（仅处理 bangumi- 前缀文件）。"""
    if not filename or not filename.startswith("bangumi-"):
        return
    try:
        path = get_cover_cache_dir() / Path(filename).name
        if path.is_file():
            path.unlink()
    except OSError:
        pass
