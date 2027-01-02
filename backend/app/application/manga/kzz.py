"""
kzz.moe 探索模块客户端。

通过用户配置的浏览器 Cookie 访问 kzz.moe：
- 抓取分类浏览列表（海报墙数据）
- 抓取漫画详情（标题、作者、状态、地区、语言、评分、简介、封面、卷列表）
- 提供封面图片代理所需的 Cookie 与域名校验
"""

from __future__ import annotations

import html as html_lib
import json
import re
import unicodedata
from typing import Any, Optional
from urllib.parse import quote, urljoin, urlparse

import httpx
from pydantic import BaseModel, Field

from app.db.oper.systemconfig import SystemConfigOper
from app.runtime.log import logger
from app.schemas.types import SystemConfigKey

KZZ_SETTINGS_KEY = SystemConfigKey.KzzExploreSettings
KZZ_BASE_URL = "https://kzz.moe"

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS = {
    "User-Agent": DEFAULT_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,ja;q=0.8,en;q=0.7",
    "Upgrade-Insecure-Requests": "1",
}
ALLOWED_IMAGE_HOSTS = ("kzz.moe", "kxx.moe", "koz.moe", "moex.ink", "mxomo.com")
# 默认浏览排序：综合排序；空关键词表示浏览全部
BROWSE_FILTERS = ",all,all,sortpoint,all,all,BL,0,0"

# 站点筛选栏参数（与 kzz.moe /l/ 路径字段一一对应）
EXPLORE_CATEGORIES = (
    "幽默", "愛情", "競技", "熱血", "格鬥", "冒險", "恐怖", "生存", "懸疑",
    "偵探", "歷史", "戰爭", "生活", "勵志", "校園", "職場", "美食", "音樂",
    "機戰", "科幻", "魔幻", "魔法", "奇幻", "神鬼", "武俠", "仙俠", "治癒",
    "萌系", "宅系", "青年", "少年", "少女", "後宮", "百合", "偽娘", "性轉",
    "青戀", "耽美", "轉生", "穿越", "童話", "東方", "四格", "繪本", "藝術",
    "雜誌", "輕改", "連環畫",
)
EXPLORE_REGIONS = ("all", "日本", "歐美", "港臺", "大陸", "韓國")
EXPLORE_STATUSES = ("all", "完結", "連載")
EXPLORE_LANGS = ("all", "chn", "cht", "chs", "jpn", "eng", "oth")
EXPLORE_SIZES = ("all", "s", "m", "l")
EXPLORE_SORTS = (
    "sortpoint", "score", "count_push", "count_rise", "random", "newadd", "lastupdate",
)


def build_explore_filter(
    *,
    category: str = "",
    region: str = "all",
    status: str = "all",
    sort: str = "sortpoint",
    lang: str = "all",
    size: str = "all",
    color: bool = False,
    hd: bool = False,
) -> str:
    """按站点 /l/{cat},{region},{status},{sort},{lang},{size},{blen},{color},{hd} 规则拼装筛选段。"""
    cat = str(category or "").strip()
    cat_token = f"CAT*{cat}" if cat in EXPLORE_CATEGORIES else "all"
    region_token = region if region in EXPLORE_REGIONS else "all"
    status_token = status if status in EXPLORE_STATUSES else "all"
    sort_token = sort if sort in EXPLORE_SORTS else "sortpoint"
    lang_token = lang if lang in EXPLORE_LANGS else "all"
    size_token = size if size in EXPLORE_SIZES else "all"
    # 站点逻辑：耽美不启用 BL 过滤；其余情况默认过滤短篇耽美
    blen_token = "none" if cat_token == "CAT*耽美" else "BL"
    color_token = "1" if color else "0"
    hd_token = "1" if hd else "0"
    return (
        f"{cat_token},{region_token},{status_token},{sort_token},"
        f"{lang_token},{size_token},{blen_token},{color_token},{hd_token}"
    )


class KzzError(RuntimeError):
    """kzz.moe 请求或解析失败。"""


class KzzAuthError(KzzError):
    """Cookie 缺失、无效或已过期。"""


class KzzNotFound(KzzError):
    """漫画不存在。"""


class KzzSettings(BaseModel):
    """探索模块配置。"""

    cookie: str = Field(default="", description="kzz.moe 浏览器 Cookie（含登录态）")


def load_kzz_settings() -> KzzSettings:
    try:
        raw = SystemConfigOper().get(KZZ_SETTINGS_KEY)
        if isinstance(raw, dict):
            return KzzSettings.model_validate(raw)
    except Exception:
        pass
    return KzzSettings()


def sanitize_cookie(cookie: str) -> str:
    text = str(cookie or "").strip()
    if text.lower().startswith("cookie:"):
        text = text[7:].strip()
    text = re.sub(r"[\r\n\t]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def save_kzz_settings(cookie: str) -> KzzSettings:
    settings = KzzSettings(cookie=sanitize_cookie(cookie))
    SystemConfigOper().set(KZZ_SETTINGS_KEY, settings.model_dump())
    return settings


def is_allowed_image_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"}:
            return False
        return any(host == allowed or host.endswith("." + allowed) for allowed in ALLOWED_IMAGE_HOSTS)
    except Exception:
        return False


def _normalize_cover_url(raw: Any) -> str:
    text = html_lib.unescape(str(raw or "")).strip()
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    elif text.startswith("/"):
        text = urljoin(KZZ_BASE_URL, text)
    return text


def _headers(cookie: str) -> dict[str, str]:
    headers = dict(DEFAULT_HEADERS)
    headers["Referer"] = KZZ_BASE_URL + "/"
    cleaned = sanitize_cookie(cookie)
    if cleaned:
        headers["Cookie"] = cleaned
    return headers


def _looks_like_login(html: str) -> bool:
    """判断是否被重定向到登录页。

    正常页面里也会出现 ``authlogin_do.php`` 等链接，因此先确认页面是否包含
    真实内容标记，再根据登录表单/跳转特征判断。
    """
    lowered = html.lower()
    if "disp_divinfo(" in lowered or "var bookid" in lowered or "book_score" in lowered:
        return False
    return (
        "login_do.php" in lowered
        or "do_login" in lowered
        or "login.php" in lowered
        or "登入" in html and "input" in lowered and "password" in lowered
    )


def _fetch_html(path: str, *, allow_not_found: bool = False) -> str:
    cookie = load_kzz_settings().cookie
    if not sanitize_cookie(cookie):
        raise KzzAuthError("尚未配置 kzz.moe Cookie，请先点击「Cookie 设置」填写浏览器 Cookie")
    try:
        with httpx.Client(
            base_url=KZZ_BASE_URL,
            headers=_headers(cookie),
            follow_redirects=False,
            timeout=20.0,
        ) as client:
            response = client.get(path)
    except httpx.HTTPError as error:
        raise KzzError(f"访问 kzz.moe 失败：{error}") from error

    if response.status_code in {301, 302, 303, 307, 308}:
        location = (response.headers.get("location") or "").lower()
        if "login" in location or "google" in location:
            raise KzzAuthError("kzz.moe Cookie 无效或已过期，请重新配置")
        raise KzzError(f"kzz.moe 返回重定向：{response.headers.get('location') or ''}")
    if response.status_code == 404:
        if allow_not_found:
            raise KzzNotFound("漫画不存在或已下架")
        raise KzzError("kzz.moe 页面不存在（404）")
    if response.status_code >= 400:
        raise KzzError(f"kzz.moe 请求失败：HTTP {response.status_code}")
    html = response.text
    if _looks_like_login(html):
        raise KzzAuthError("kzz.moe Cookie 无效或已过期，请重新配置")
    return html


_DISP_PATTERN = re.compile(
    r"disp_divinfo\s*\(\s*"
    r'"div_info_"\s*\+\s*"\d+"\s*,\s*'
    r'"([^"]*)"\s*,\s*'  # url
    r'"([^"]*)"\s*,\s*'  # cover
    r'"[^"]*"\s*,\s*'  # border
    r'"([^"]*)"\s*,\s*'  # tag_jp
    r'"([^"]*)"\s*,\s*'  # tag_en
    r'"([^"]*)"\s*,\s*'  # tag_end
    r'"([^"]*)"\s*,\s*'  # tag_brk
    r'"([^"]*)"\s*,\s*'  # score
    r'"([^"]*)"\s*,\s*'  # title
    r'"([^"]*)"\s*,\s*'  # author
    r'"([^"]*)"\s*,\s*'  # latest
    r'"([^"]*)"\s*\)'  # update date
)


def _strip_tags(text: str) -> str:
    return html_lib.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _tag_value(raw: Any) -> str:
    text = str(raw or "").strip()
    return "" if text.lower() in {"", "none", "null"} else text


def _derive_status(tag_end: str, tag_brk: str, latest: str) -> str:
    latest_text = latest.strip()
    if latest_text.startswith("話") or "話" in latest_text:
        return "連載"
    if tag_end and not tag_brk:
        return "完結"
    if tag_brk:
        return "連載"
    if latest_text.startswith(("卷", "冊", "全")):
        return "完結"
    return ""


def _parse_list_html(html: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for match in _DISP_PATTERN.finditer(html):
        (
            url,
            cover,
            tag_jp,
            tag_en,
            tag_end,
            tag_brk,
            score_str,
            title,
            author,
            latest,
            update_date,
        ) = match.groups()

        score: Optional[float] = None
        try:
            if str(score_str).strip():
                score = float(score_str)
        except (TypeError, ValueError):
            score = None

        tag_jp = _tag_value(tag_jp)
        tag_en = _tag_value(tag_en)
        tag_end = _tag_value(tag_end)
        tag_brk = _tag_value(tag_brk)
        latest_text = _strip_tags(latest)
        status = _derive_status(tag_end, tag_brk, latest_text)

        if tag_jp:
            language = "日語"
        elif tag_en:
            language = "英文"
        else:
            language = ""

        id_match = re.search(r"/c/([^/]+)\.htm", url or "")
        comic_id = id_match.group(1) if id_match else ""
        if not comic_id:
            continue

        cover_url = _normalize_cover_url(cover)
        update_text = _strip_tags(update_date)
        last_update = f"{latest_text} ({update_text})" if update_text else latest_text
        author_text = _strip_tags(author)

        items.append(
            {
                "comic_id": comic_id,
                "title": _strip_tags(title),
                "authors": [author_text] if author_text else [],
                "cover_url": cover_url,
                "last_update": last_update,
                "score": score,
                "status": status,
                "language": language,
            }
        )

    current_page = 1
    total_pages = 1 if items else 0
    page_match = re.search(r'disp_divpage\s*\(\s*"[^"]*"\s*,\s*"[^"]*"\s*,\s*"?(\d+)"?', html)
    if page_match:
        total_pages = int(page_match.group(1))
    page_now_match = re.search(r'var\s+page_now\s*=\s*"(\d+)"', html)
    if page_now_match:
        current_page = int(page_now_match.group(1))

    return {
        "items": items,
        "total_pages": max(total_pages, 1 if items else 0),
        "current_page": current_page,
    }


def fetch_explore_list(page: int = 1, **filters: Any) -> dict[str, Any]:
    safe_page = max(1, int(page or 1))
    if filters:
        filter_segment = build_explore_filter(**filters)
    else:
        filter_segment = BROWSE_FILTERS
    path = f"/l/{filter_segment}/{safe_page}.htm"
    html = _fetch_html(path)
    result = _parse_list_html(html)
    result["page"] = safe_page
    return result


def _extract_js_variables(html: str) -> dict[str, str]:
    variables: dict[str, str] = {}
    patterns = [
        r'var\s+(\w+)\s*=\s*["\']([^"\']*)["\']',
        r'var\s+(\w+)\s*=\s*parseInt\s*\(\s*["\']([^"\']*)["\']',
        r"var\s+(\w+)\s*=\s*(\d+(?:\.\d+)?)\s*;",
    ]
    targets = {
        "bookid",
        "uin",
        "ulevel",
        "is_vip",
        "quota_now",
        "bookstatus",
        "is_jpn",
        "is_eng",
        "is_hd",
        "is_color",
        "is_r18",
        "is_blocked",
        "is_internal",
        "is_watermark",
    }
    for pattern in patterns:
        for match in re.finditer(pattern, html):
            name = match.group(1)
            if name in targets:
                variables[name] = match.group(2)
    return variables


def _extract_title_and_author(html: str) -> tuple[str, list[str]]:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    title_text = html_lib.unescape(title_match.group(1)).strip() if title_match else ""
    if not title_text:
        return "", []
    title_text = re.sub(r"\s*\[.*$", "", title_text).strip()
    if " : " in title_text:
        title, author = title_text.split(" : ", 1)
        return title.strip(), [author.strip()] if author.strip() else []
    if "：" in title_text and " : " not in title_text:
        pass
    return title_text, []


def _extract_description(html: str) -> str:
    patterns = [
        r'getElementById\s*\(\s*["\']div_desc_content["\']\s*\)\s*\.innerHTML\s*=\s*"(.*?)"\s*;',
        r'getElementById\s*\(\s*["\']div_desc_content["\']\s*\)\s*\.innerHTML\s*=\s*\'(.*?)\'\s*;',
    ]
    raw = ""
    for pattern in patterns:
        match = re.search(pattern, html, re.S)
        if match:
            raw = match.group(1)
            break
    if not raw:
        return ""
    try:
        raw = json.loads(f'"{raw}"')
    except Exception:
        raw = raw.replace('\\"', '"').replace("\\n", "\n").replace("\\/", "/")
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    raw = re.sub(r"<[^>]+>", "", raw)
    return html_lib.unescape(raw).strip()


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _extract_volumes(html: str) -> list[dict[str, Any]]:
    """获取卷列表。

    新版详情页不再内嵌 book_data.php 地址，而是由前端调用
    ``Kmoe.book(dispBook, "<hash>")`` 请求 ``/data_book.php?h=<hash>``。
    """
    hash_match = re.search(r'Kmoe\.book\s*\(\s*[^,]+,\s*["\']([^"\']+)["\']', html)
    if not hash_match:
        return []
    book_hash = html_lib.unescape(hash_match.group(1))
    cookie = load_kzz_settings().cookie
    try:
        with httpx.Client(
            base_url=KZZ_BASE_URL,
            headers=_headers(cookie),
            follow_redirects=True,
            timeout=20.0,
        ) as client:
            response = client.get(f"/data_book.php?h={quote(book_hash)}")
            if response.status_code >= 400:
                return []
            payload = response.json()
    except Exception as error:
        logger.warning(f"获取 kzz.moe 卷列表失败：{error}")
        return []

    rows = payload.get("voldata") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []

    volumes: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 12:
            continue
        vol_id = str(row[0] or "").strip()
        if not vol_id:
            continue
        pages = _to_int(row[7], 0) or _to_int(row[6], 0)
        volumes.append(
            {
                "vol_id": vol_id,
                "title": _strip_tags(str(row[5] or "")),
                "file_count": pages,
                "size_mobi_mb": _to_float(row[9]),
                "size_epub_mb": _to_float(row[11]),
            }
        )
    return volumes


_KNOWN_FIELD_LABELS = (
    "狀態", "状态", "地區", "地区", "語言", "语言",
    "最後出版", "最后出版", "出版年份", "最後發行", "最后发行",
    "最近更新", "最後更新", "最后更新", "更新",
    "版本", "出版社", "掃者", "扫者", "圖源", "图源",
    "維護者", "维护者", "上傳者", "上传者",
    "訂閱", "订阅", "收藏", "讀過", "读过", "已讀", "已读",
    "熱度", "热度", "人氣", "人气", "分類", "分类", "作者",
    "標籤", "标签", "投票", "簡介", "简介",
)
_SITE_BADGE_SET = {
    "R15", "R18", "HD",
    "點左翻頁", "点左翻页", "點右翻頁", "点右翻页",
    "全彩", "彩頁", "彩页", "單話", "单话", "短篇",
}
_CATEGORY_NAV_NOISE = {
    "全部", "首頁", "首页", "排行", "更新", "連載", "连载",
    "完結", "完结", "分類", "分类", "書庫", "书库", "更多", "投票",
}


_LABEL_STOP_RE = r"(?=\s*(?:" + "|".join(re.escape(label) for label in _KNOWN_FIELD_LABELS) + r")\s*[：:]|$)"


def _extract_labeled_value(text: str, labels: tuple[str, ...]) -> str:
    joined = "|".join(re.escape(label) for label in labels)
    match = re.search(rf"(?:{joined})\s*[：:]\s*([^\s|/；;，,]+)", text)
    if not match:
        return ""
    value = match.group(1).strip()
    if not value or value.endswith((":", "：")):
        return ""
    prefix = re.split(r"[:：]", value, maxsplit=1)[0].strip()
    if value in _KNOWN_FIELD_LABELS or prefix in _KNOWN_FIELD_LABELS:
        return ""
    return value


def _extract_labeled_span(text: str, labels: tuple[str, ...]) -> str:
    """读取允许含斜杠或多个空格分隔值的字段，例如版本「東立/講談社」与维护者「sammi 异步」。"""
    joined = "|".join(re.escape(label) for label in labels)
    match = re.search(rf"(?:{joined})\s*[：:]\s*(.{{0,160}}?){_LABEL_STOP_RE}", text, re.S)
    if not match:
        return ""
    value = re.sub(r"\s+", " ", match.group(1)).strip(" |｜；;，,")
    if not value or value.endswith((":", "：")) or value in _KNOWN_FIELD_LABELS:
        return ""
    return value


def _extract_int_stat(text: str, labels: tuple[str, ...]) -> Optional[int]:
    joined = "|".join(re.escape(label) for label in labels)
    match = re.search(rf"(?:{joined})\s*[：:]\s*([\d,]+(?:\.\d+)?)\s*([kKwW萬万]?)", text)
    if not match:
        return None
    raw_num = match.group(1).replace(",", "")
    unit = match.group(2).lower()
    try:
        value = float(raw_num)
    except ValueError:
        return None
    if unit == "k":
        value *= 1000
    elif unit in {"w", "萬", "万"}:
        value *= 10000
    return int(round(value))


def _extract_badges(js_vars: dict[str, str], region: str, info_html: str) -> list[str]:
    """按 kzz.moe 详情页 JS 开关还原可见徽章（R15/R18/HD/全彩/點左翻頁等）。"""
    badges: list[str] = []
    r18 = _to_int(js_vars.get("is_r18"), 0)
    if r18 >= 2:
        badges.append("R18")
    elif r18 == 1:
        badges.append("R15")
    if _to_int(js_vars.get("is_jpn"), 0) >= 1:
        badges.append("日語")
    if _to_int(js_vars.get("is_eng"), 0) >= 1:
        badges.append("英文")
    if _to_int(js_vars.get("is_hd"), 0) >= 1:
        badges.append("HD")
    color = _to_int(js_vars.get("is_color"), 0)
    if color >= 2:
        badges.append("全彩")
    elif color == 1:
        badges.append("彩頁")
    if region in {"日本", "港臺", "港台"}:
        badges.append("點左翻頁")
    if _to_int(js_vars.get("is_watermark"), 0) >= 1:
        badges.append("水印")
    if _to_int(js_vars.get("is_internal"), 0) >= 1:
        badges.append("里區")
    if not badges and info_html:
        for inner in re.findall(
            r"<(?:span|font|b|strong|a|div)[^>]*>([^<]{1,12})</(?:span|font|b|strong|a|div)>",
            info_html,
            re.I,
        ):
            token = html_lib.unescape(inner).strip()
            if token in _SITE_BADGE_SET and token not in badges:
                badges.append(token)
    return badges


def _extract_info_block(clean_html: str) -> str:
    """精确截取详情头部 `<td class="author">...</td>`，避开导航栏、简介和投票表单。"""
    marker = clean_html.find("<!-- IMG / HEAD / SCORE -->")
    search_zone = clean_html[:marker] if marker > 0 else clean_html
    match = re.search(
        r'<td[^>]*class=["\'][^"\']*\bauthor\b[^"\']*["\'][^>]*>(.*?)</td>',
        search_zone,
        re.S | re.I,
    )
    if match:
        return match.group(1)
    return search_zone[:12000]


def _extract_authors(info_html: str, initial_authors: list[str]) -> list[str]:
    authors = [name for name in initial_authors if name]
    block_match = re.search(r"作者\s*[：:](.*?)<br\s*/?>", info_html, re.S | re.I)
    if not block_match:
        return authors
    author_html = block_match.group(1)
    for font_attrs, inner in re.findall(r"<font([^>]*)>(.*?)</font>", author_html, re.S | re.I):
        if re.search(r"display\s*:\s*none", font_attrs, re.I):
            continue
        for name in re.findall(r"<a[^>]*>(.*?)</a>", inner, re.S | re.I):
            cleaned = _strip_tags(name)
            if cleaned and cleaned not in authors:
                authors.append(cleaned)
    if len(authors) == len(initial_authors):
        for name in re.findall(r"<a[^>]*>(.*?)</a>", author_html, re.S | re.I):
            cleaned = _strip_tags(name)
            if cleaned and cleaned not in authors:
                authors.append(cleaned)
    return authors


def _extract_alt_titles(info_html: str, main_title: str) -> list[str]:
    """从 `<td class="author">` 中提取紧接主标题之后、作者行之前的原名/别名行。"""
    candidates: list[str] = []
    main_lower = main_title.strip().lower()

    def _push(raw: str) -> None:
        cleaned = _strip_tags(raw)
        if not cleaned or len(cleaned) > 160:
            return
        if cleaned in _SITE_BADGE_SET or cleaned in _KNOWN_FIELD_LABELS:
            return
        if any(cleaned.startswith(f"{label}:") or cleaned.startswith(f"{label}：") for label in _KNOWN_FIELD_LABELS):
            return
        if cleaned.lower() == main_lower:
            return
        if cleaned not in candidates:
            candidates.append(cleaned)

    # kzz.moe 真实结构：<font class="text_bglight_big">主标题</font>...<br /><font class="text_bglight">别名...</font><br />
    after_title = re.search(
        r'class=["\'][^"\']*text_bglight_big[^"\']*["\'][^>]*>.*?</font>.*?<br\s*/?>\s*<font[^>]*class=["\'][^"\']*text_bglight[^"\']*["\'][^>]*>(.*?)</font>',
        info_html,
        re.S | re.I,
    )
    if after_title:
        raw_alt = after_title.group(1)
        if not re.search(r"作者\s*[：:]", raw_alt):
            for part in re.split(r"<br\s*/?>|\u3000{1,}|\s{2,}", raw_alt, flags=re.I):
                _push(part)

    if not candidates:
        for block in re.findall(
            r'<(?:div|p|span|td)[^>]+(?:id|class)=["\'][^"\']*(?:sub_?title|other_?name|alias|orig_?name|title_?sub)[^"\']*["\'][^>]*>(.*?)</(?:div|p|span|td)>',
            info_html,
            re.S | re.I,
        ):
            for part in re.split(r"<br\s*/?>|\u3000{1,}|\s{2,}", block, flags=re.I):
                _push(part)

    return candidates[:4]


def _extract_categories(info_html: str, full_html: str) -> list[dict[str, Any]]:
    """解析 `<font class="text_bglight">分類：<font ...>幽默<font class="filesize"> (20)</font></font>...</font>`。"""
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(name: str, count: Optional[int] = None) -> None:
        cleaned = _strip_tags(name).lstrip("\u3000 ").strip()
        if not cleaned or cleaned in seen or cleaned in _CATEGORY_NAV_NOISE or len(cleaned) > 16:
            return
        seen.add(cleaned)
        items.append({"name": cleaned, "count": count})

    section_match = re.search(
        r"(?:分類|分类)\s*[：:](.{0,2200}?)(?:<a[^>]*id=[\"']bt_voteya|<div[^>]*id=[\"']div_tag_cate|<div class=[\"']hr_|<form|訂閱|订阅|$)",
        info_html,
        re.S | re.I,
    )
    if section_match:
        section_html = section_match.group(1)
        # 真实 kzz.moe 结构：无 <a> 标签，外层 <font> 带 display 样式，内层 <font class="filesize"> (20)</font>
        for font_attrs, name, count_str in re.findall(
            r'<font([^>]*)>([^<]+)<font[^>]*class=["\'][^"\']*filesize[^"\']*["\'][^>]*>\s*[（(]\s*(\d+)\s*[)）]\s*</font>\s*</font>',
            section_html,
            re.S | re.I,
        ):
            if re.search(r"display\s*:\s*none", font_attrs, re.I):
                continue
            _add(name, _to_int(count_str))
        if not items:
            for name, count_str in re.findall(
                r"<a[^>]*>(.*?)</a>\s*(?:<[^>]+>\s*)*[（(]\s*(\d+)\s*[)）]",
                section_html,
                re.S | re.I,
            ):
                _add(name, _to_int(count_str))
        if not items:
            plain = _strip_tags(section_html)
            for name, count_str in re.findall(r"([^\s()（）,，/]+)\s*[（(]\s*(\d+)\s*[)）]", plain):
                _add(name, _to_int(count_str))

    if not items:
        for name in re.findall(r'<a[^>]+href=["\'][^"\']*/l/[^"\']*["\'][^>]*>(.*?)</a>', full_html, re.S | re.I):
            _add(name)

    return items[:16]


def _extract_rating_info(html: str, body_text: str) -> tuple[Optional[float], Optional[int], list[dict[str, Any]]]:
    score_block_match = re.search(
        r'<table[^>]*class=["\'][^"\']*book_score[^"\']*["\'][^>]*>.*?</table>',
        html,
        re.S | re.I,
    )
    score_html = score_block_match.group(0) if score_block_match else ""
    score_text = unicodedata.normalize("NFKC", _strip_tags(score_html) if score_html else body_text)
    norm_body = unicodedata.normalize("NFKC", body_text)

    score: Optional[float] = None
    if score_html:
        font_match = re.search(r"<font[^>]*>(.*?)</font>", score_html, re.S | re.I)
        if font_match:
            try:
                score = float(_strip_tags(font_match.group(1)))
            except (TypeError, ValueError):
                score = None
    if score is None:
        fallback_score = re.search(r"(\d+(?:\.\d+)?)\s*分", score_text)
        if fallback_score:
            try:
                candidate = float(fallback_score.group(1))
                if 0 < candidate <= 10:
                    score = candidate
            except ValueError:
                score = None

    rating_count: Optional[int] = None
    count_match = re.search(r"([\d,]+)\s*(?:人評價|人评价|人評分|人评分|次評價)", score_text)
    if not count_match:
        count_match = re.search(r"([\d,]+)\s*(?:人評價|人评价|人評分|人评分|次評價)", norm_body)
    if count_match:
        try:
            rating_count = int(count_match.group(1).replace(",", ""))
        except ValueError:
            rating_count = None

    # 真实 HTML 使用全角数字「５星」「４星」…，NFKC 归一化后统一匹配
    distribution: list[dict[str, Any]] = []
    source_for_dist = score_text if "星" in score_text else norm_body
    found_any = False
    for star in (5, 4, 3, 2, 1):
        star_match = re.search(rf"{star}\s*星[^\d%]{{0,60}}(\d+(?:\.\d+)?)\s*%", source_for_dist)
        pct = _to_float(star_match.group(1), -1.0) if star_match else -1.0
        if pct >= 0:
            found_any = True
            distribution.append({"star": star, "percent": round(pct, 1)})
        else:
            distribution.append({"star": star, "percent": 0.0})

    return score, rating_count, (distribution if found_any else [])


def fetch_explore_detail(comic_id: str) -> dict[str, Any]:
    cid = str(comic_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", cid):
        raise KzzError("非法的漫画 ID")
    html = _fetch_html(f"/c/{cid}.htm", allow_not_found=True)

    js_vars = _extract_js_variables(html)
    title, initial_authors = _extract_title_and_author(html)

    clean_html = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S | re.I)
    clean_html = re.sub(r"<!--(?!\s*IMG / HEAD / SCORE\s*-->).*?-->", "", clean_html, flags=re.S)
    info_html = _extract_info_block(clean_html)
    info_text = _strip_tags(info_html)
    body_text = _strip_tags(clean_html)

    authors = _extract_authors(info_html, initial_authors)
    score, rating_count, rating_distribution = _extract_rating_info(clean_html, body_text)

    meta_source = info_text if info_text else body_text
    visible_status = _extract_labeled_value(meta_source, ("狀態", "状态"))
    raw_status = js_vars.get("bookstatus", "").strip()
    status = visible_status or ("" if raw_status.isdigit() else raw_status)
    region = _extract_labeled_value(meta_source, ("地區", "地区"))
    language = _extract_labeled_value(meta_source, ("語言", "语言"))
    last_publish = _extract_labeled_value(meta_source, ("最後出版", "最后出版", "出版年份", "最後發行", "最后发行"))
    last_update = _extract_labeled_value(meta_source, ("最近更新", "最後更新", "最后更新", "更新"))
    publisher = _extract_labeled_span(meta_source, ("版本", "出版社"))
    scanner = _extract_labeled_span(meta_source, ("掃者", "扫者", "圖源", "图源"))
    maintainer = _extract_labeled_span(meta_source, ("維護者", "维护者", "上傳者", "上传者"))

    subscribe_count = _extract_int_stat(meta_source, ("訂閱", "订阅"))
    favorite_count = _extract_int_stat(meta_source, ("收藏",))
    read_count = _extract_int_stat(meta_source, ("讀過", "读过", "已讀", "已读"))
    heat_score = _extract_int_stat(meta_source, ("熱度", "热度", "人氣", "人气"))

    cover_match = re.search(r'<img[^>]+class=["\'][^"\']*img_book[^"\']*["\'][^>]+src=["\']([^"\']+)["\']', clean_html, re.I)
    if not cover_match:
        cover_match = re.search(r'<img[^>]+src=["\']([^"\']*cover[^"\']*)["\']', clean_html, re.I)
    cover_url = _normalize_cover_url(cover_match.group(1)) if cover_match else ""

    category_items = _extract_categories(info_html, clean_html)
    categories = [item["name"] for item in category_items]

    return {
        "comic_id": cid,
        "book_id": js_vars.get("bookid", ""),
        "title": title,
        "alt_titles": _extract_alt_titles(info_html, title),
        "badges": _extract_badges(js_vars, region, info_html),
        "authors": authors,
        "status": status,
        "region": region,
        "language": language,
        "last_publish": last_publish,
        "last_update": last_update,
        "publisher": publisher,
        "scanner": scanner,
        "maintainer": maintainer,
        "subscribe_count": subscribe_count,
        "favorite_count": favorite_count,
        "read_count": read_count,
        "heat_score": heat_score,
        "categories": categories,
        "category_items": category_items,
        "score": score,
        "rating_count": rating_count,
        "rating_distribution": rating_distribution,
        "cover_url": cover_url,
        "description": _extract_description(html),
        "volumes": _extract_volumes(html),
        "source_url": f"{KZZ_BASE_URL}/c/{quote(cid)}.htm",
    }


def fetch_explore_image(url: str) -> tuple[bytes, str]:
    if not is_allowed_image_url(url):
        raise KzzError("不支持的图片地址")
    cookie = load_kzz_settings().cookie
    headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Referer": KZZ_BASE_URL + "/",
    }
    cleaned = sanitize_cookie(cookie)
    if cleaned:
        headers["Cookie"] = cleaned
    try:
        with httpx.Client(headers=headers, follow_redirects=True, timeout=20.0) as client:
            response = client.get(url)
            response.raise_for_status()
    except httpx.HTTPError as error:
        raise KzzError(f"拉取 kzz.moe 图片失败：{error}") from error
    final_url = str(response.url)
    if not is_allowed_image_url(final_url):
        raise KzzError("图片重定向目标不在允许域名内")
    content_type = (response.headers.get("content-type") or "image/jpeg").split(";", 1)[0].strip().lower()
    if not content_type.startswith("image/"):
        raise KzzError("目标响应不是图片")
    if not response.content:
        raise KzzError("图片内容为空")
    return response.content, content_type
