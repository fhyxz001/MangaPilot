"""
漫画文件名与目录结构解析：识别系列、卷、话、作者/社团、年份与安全命名。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# 图片与压缩包扩展名定义
IMAGE_EXTENSIONS = frozenset({
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif", ".tif", ".tiff",
})
ZIP_EXTENSIONS = frozenset({".cbz", ".zip"})
RAR_EXTENSIONS = frozenset({".cbr", ".rar"})
PDF_EXTENSIONS = frozenset({".pdf"})
SEVEN_ZIP_EXTENSIONS = frozenset({".7z", ".cb7"})
# 图片漫画电子书，只读取其中的图片页，不支持文字书籍。
EPUB_EXTENSIONS = frozenset({".epub"})
MOBI_EXTENSIONS = frozenset({".mobi", ".azw", ".azw3"})
MANGA_ARCHIVE_EXTENSIONS = (
    ZIP_EXTENSIONS | RAR_EXTENSIONS | PDF_EXTENSIONS | SEVEN_ZIP_EXTENSIONS | EPUB_EXTENSIONS | MOBI_EXTENSIONS
)

_RELEASE_NOISE_PATTERNS = [
    r"(?i)\b(?:digital|raw|web-?dl|dl版|dl|kepub|epub|mobi|azw3?|cbz|cbr|cb7|zip|rar|pdf|hq|hd|uhd|4k|1080p|720p|2160p|x264|x265|hevc|av1)\b",
    r"(?i)\b(?:rip|scan|scans|c[0-9]{2,3}|m[0-9]{2,3}|compressed|upscaled|ocr)\b",
    r"(?i)(?:汉化组|汉化|掃圖|扫图|自购|自扫|电子版|单行本|無修正|无修正|修正|同人誌|同人志|机翻|个人汉化|整合|合集|完結|完结|連載|连载|全[0-9一二三四五六七八九十]+[卷册话回話冊]?)",
]

_CN_NUM_MAP = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

_VOLUME_PATTERNS = [
    # 第01卷 / 第1.5册 / 第12集
    re.compile(r"(?:^|[\s._\-\[\(（【])第\s*(\d+(?:\.\d+)?)\s*[卷册冊集](?:$|[\s._\-\]\)）】]|[^0-9])", re.I),
    # Vol.01 / Volume 01 / v01 / v1.5
    re.compile(r"(?:^|[\s._\-\[\(（【])(?:vol(?:ume)?\.?\s*|v)(\d+(?:\.\d+)?)(?:$|[\s._\-\]\)）】]|[^a-z0-9])", re.I),
    # 中文数字卷：第一卷 / 第十二卷
    re.compile(r"第\s*([一二两三四五六七八九十]{1,3})\s*[卷册冊]"),
    # 卷01 / 卷 12（kzz.moe 等站点的单卷文件名）
    re.compile(r"(?:^|[\s._\-\]\)）】])[卷册冊]\s*(\d+(?:\.\d+)?)(?:$|[\s._\-\[\(（【])"),
]

_CHAPTER_PATTERNS = [
    # 第005话 / 第12.5回 / 第3章 / 第01話
    re.compile(r"(?:^|[\s._\-\[\(（【])第\s*(\d+(?:\.\d+)?)\s*[话話回章](?:$|[\s._\-\]\)）】]|[^0-9])", re.I),
    # Ch.005 / Chapter 12 / c005 / ep05 / #012
    re.compile(r"(?:^|[\s._\-\[\(（【])(?:ch(?:apter)?\.?\s*|ep\.?\s*|c|#)(\d+(?:\.\d+)?)(?:$|[\s._\-\]\)）】]|[^a-z0-9])", re.I),
    # 话001 / 话001-010，合并发布的连载按首话编号
    re.compile(r"(?:^|[\s._\-\]\)）】])[话話回]\s*(\d+(?:\.\d+)?)(?:\s*[-~]\s*\d+)?(?:$|[\s._\[\(（【])"),
]

# [站点][书名]卷01：首个括号是下载站点而非作者。
_SITE_FILE_RE = re.compile(
    r"^\[(?:(?:kmoe|kox|koz|kzz|mox)(?:\.\w{2,5})?|vol\.moe)\]\s*\[([^\[\]]{1,120})\]\s*(.*)$", re.I
)
_BRACKET_RE = re.compile(r"\[([^\[\]]{1,80})\]|\(([^()]{1,80})\)|【([^【】]{1,80})】|（([^（）]{1,80})）")
_CIRCLE_AUTHOR = re.compile(r"^([^()]+?)\s*\(([^()]+)\)$")
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_LEADING_NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)(?:\s*[\-_.·]\s*|\s*$|\s+)")
_PURE_NUM_RE = re.compile(r"^(\d+(?:\.\d+)?)$")
_INVALID_PATH_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MULTISPACE_RE = re.compile(r"\s+")
_NATURAL_SPLIT_RE = re.compile(r"(\d+)")

# 判断括号内容更像发布标签而非作者/社团
_TAG_HINT_RE = re.compile(
    r"(?i)(?:digital|raw|web|dl版|dl|pdf|cbz|cbr|zip|rar|scan|hq|1080|720|2160|"
    r"汉化|漢化|翻译|翻譯|扫图|掃圖|自购|自購|单行|單行|合集|完结|完結|"
    r"中文|简体|繁體|繁体|eng|english|jpn|raws?|x264|x265|hevc|无修|無修|修正|"
    r"c\d{2,3}|m\d{2,3}|comic|manga|book)"
)


@dataclass(slots=True)
class ParsedMangaInfo:
    """从文件路径和名称解析出的漫画结构化信息。"""

    series_title: str
    item_title: str
    kind: str = "volume"  # volume / chapter / oneshot / unknown
    volume_no: Optional[float] = None
    chapter_no: Optional[float] = None
    number_label: str = ""
    author_hint: Optional[str] = None
    circle_hint: Optional[str] = None
    year_hint: Optional[int] = None
    tags_hint: list[str] = field(default_factory=list)


def natural_sort_key(value: str | Path) -> list[tuple[int, int | str]]:
    """自然排序键，确保 page_2.jpg 排在 page_10.jpg 前面。"""
    text = str(value).lower()
    parts: list[tuple[int, int | str]] = []
    for chunk in _NATURAL_SPLIT_RE.split(text):
        if not chunk:
            continue
        if chunk.isdigit():
            parts.append((0, int(chunk)))
        else:
            parts.append((1, chunk))
    return parts


def sanitize_filename(name: str, *, fallback: str = "untitled", max_length: int = 160) -> str:
    """清理跨平台（Windows/Linux/NAS SMB）非法文件名字符。"""
    cleaned = _INVALID_PATH_CHARS.sub(" ", str(name or "")).strip()
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip(" .")
    if not cleaned:
        return fallback
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    return cleaned or fallback


def format_number_label(
    kind: str,
    volume_no: Optional[float],
    chapter_no: Optional[float],
) -> str:
    """生成规范化的卷/话标签，如 Vol.01 / Ch.012 / Vol.01 Ch.005。"""
    def _fmt(num: float, width: int) -> str:
        if float(num).is_integer():
            return str(int(num)).zfill(width)
        whole, frac = str(num).split(".", 1)
        return f"{whole.zfill(width)}.{frac.rstrip('0')}"

    parts: list[str] = []
    if volume_no is not None:
        parts.append(f"Vol.{_fmt(volume_no, 2)}")
    if chapter_no is not None:
        parts.append(f"Ch.{_fmt(chapter_no, 3)}")
    if parts:
        return " ".join(parts)
    if kind == "oneshot":
        return "Oneshot"
    return ""


def _parse_cn_number(text: str) -> Optional[float]:
    """将简单中文数字（一~九十九）转换为浮点数。"""
    if not text:
        return None
    if text == "十":
        return 10.0
    if "十" in text:
        left, right = text.split("十", 1)
        tens = _CN_NUM_MAP.get(left, 1) if left else 1
        ones = _CN_NUM_MAP.get(right, 0) if right else 0
        return float(tens * 10 + ones)
    if len(text) == 1 and text in _CN_NUM_MAP:
        return float(_CN_NUM_MAP[text])
    return None


def _extract_number(text: str) -> tuple[Optional[float], Optional[float], str]:
    """提取卷号与话号，并返回匹配后去除编号的干净文本。"""
    volume_no: Optional[float] = None
    chapter_no: Optional[float] = None
    cleaned = text

    for pattern in _VOLUME_PATTERNS:
        match = pattern.search(cleaned)
        if not match:
            continue
        raw = match.group(1)
        num = _parse_cn_number(raw) if not raw[0].isdigit() else float(raw)
        if num is not None:
            volume_no = num
            cleaned = cleaned[: match.start()] + " " + cleaned[match.end():]
            break

    for pattern in _CHAPTER_PATTERNS:
        match = pattern.search(cleaned)
        if not match:
            continue
        raw = match.group(1)
        try:
            chapter_no = float(raw)
        except ValueError:
            continue
        cleaned = cleaned[: match.start()] + " " + cleaned[match.end():]
        break

    # 上/中/下 卷兜底
    if volume_no is None and chapter_no is None:
        if re.search(r"[\s._\-(\[（【](?:上卷|上册|上)[)\]\s._\-）】]?$", text):
            volume_no = 1.0
        elif re.search(r"[\s._\-(\[（【](?:中卷|中册|中)[)\]\s._\-）】]?$", text):
            volume_no = 2.0
        elif re.search(r"[\s._\-(\[（【](?:下卷|下册|下)[)\]\s._\-）】]?$", text):
            volume_no = 3.0

    # 纯数字文件名兜底（如 01.cbz / 001.zip / 12 - title.cbz；排除四位年份）
    if volume_no is None and chapter_no is None:
        pure = _PURE_NUM_RE.match(cleaned.strip())
        if pure and not _YEAR_RE.fullmatch(pure.group(1)):
            val = float(pure.group(1))
            if len(pure.group(1).split(".")[0]) >= 3:
                chapter_no = val
            else:
                volume_no = val
            cleaned = ""
        else:
            lead = _LEADING_NUM_RE.match(cleaned.strip())
            if lead and not _YEAR_RE.fullmatch(lead.group(1)):
                val = float(lead.group(1))
                if val < 1900:
                    if len(lead.group(1).split(".")[0]) >= 3:
                        chapter_no = val
                    else:
                        volume_no = val
                    cleaned = cleaned.strip()[lead.end():]

    return volume_no, chapter_no, _MULTISPACE_RE.sub(" ", cleaned).strip(" -_.")


def _extract_brackets(text: str) -> tuple[str, Optional[str], Optional[str], Optional[int], list[str]]:
    """提取括号中的社团/作者、年份与标签，并返回剥离后的主标题。"""
    author_hint: Optional[str] = None
    circle_hint: Optional[str] = None
    year_hint: Optional[int] = None
    tags_hint: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        nonlocal author_hint, circle_hint, year_hint
        content = next((g for g in match.groups() if g is not None), "").strip()
        if not content:
            return " "
        year_m = _YEAR_RE.fullmatch(content)
        if year_m:
            year_hint = int(year_m.group(1))
            return " "
        if _TAG_HINT_RE.search(content):
            tags_hint.append(content)
            return " "
        # 同人常见格式：[Circle (Author)]
        inner_author = _CIRCLE_AUTHOR.match(content)
        if inner_author and not circle_hint:
            circle_hint = inner_author.group(1).strip()
            author_hint = inner_author.group(2).strip()
            return " "
        # 位于开头附近的方括号优先作为作者/社团提示
        if match.start() <= 2 and not author_hint:
            author_hint = content
            return " "
        tags_hint.append(content)
        return " "

    stripped = _BRACKET_RE.sub(_replace, text)
    for pat in _RELEASE_NOISE_PATTERNS:
        stripped = re.sub(pat, " ", stripped)
    stripped = _MULTISPACE_RE.sub(" ", stripped).strip(" -_.,~")
    return stripped, author_hint, circle_hint, year_hint, tags_hint


def parse_doujin_name(name: str) -> tuple[str, list[tuple[str, str]]]:
    """
    按同人志发布顺序拆分活动、署名、原作及语言；保留标题中的卷号和其他数字。

    :param name: 相对路径，可能是压缩包或图片文件夹。
    :return: 标题和命名空间标签，未识别的后缀归入其他。
    """
    path = Path(name)
    raw = path.stem if path.suffix.lower() in MANGA_ARCHIVE_EXTENSIONS else path.name
    text = raw.translate(str.maketrans('（）【】［］', '()[][]')).strip()
    tags = []
    if event := re.match(r'^\(([^()]+)\)\s*(?=\[)', text):
        tags.append(('event', event[1].strip()))
        text = text[event.end():]
    if credit := re.match(r'^\[([^\[\]]+)\]\s*(?=\S)', text):
        content = credit[1].strip()
        if pair := _CIRCLE_AUTHOR.match(content):
            tags.extend([('group', pair[1].strip()), ('artist', pair[2].strip())])
        else:
            tags.append(('artist', content))
        text = text[credit.end():]
    languages = {
        'chinese': r'汉化|漢化|中文|简体|繁体|繁體|簡體|chinese|^ch[ns]$|^zh(?:-cn|-tw)?$',
        'english': r'english|英文|^eng?$', 'japanese': r'日本語|日文|japanese|^jpn?$|^ja$',
        'korean': r'韓文|韩文|korean|^ko$',
    }
    while suffix := re.search(r'\[([^\[\]]+)\]$', text):
        label = suffix[1].strip()
        language = next((key for key, pattern in languages.items() if re.search(pattern, label, re.I)), None)
        tags.append(('language', language) if language else ('other', label))
        text = text[:suffix.start()].rstrip()
    if parody := re.search(r'\(([^()]+)\)$', text):
        tags.append(('parody', parody[1].strip()))
        text = text[:parody.start()].rstrip()
    return text or raw, [(namespace, value) for namespace, value in tags if value]


def _clean_series_name(name: str) -> str:
    """清理目录名或标题作为系列名。"""
    cleaned, *_ = _extract_brackets(name)
    cleaned = re.sub(r"[_\.]+", " ", cleaned)
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip(" -_.")
    return cleaned or name.strip()


def parse_manga_path(path: Path, root: Optional[Path] = None) -> ParsedMangaInfo:
    """
    结合文件路径与相对书架根目录的层级结构识别系列、卷、话、作者/社团。

    常见结构示例：
    - `Manga/海贼王/海贼王 Vol.01.cbz` -> series=`海贼王`, volume=1
    - `Manga/海贼王/001.zip` -> series=`海贼王`, chapter=1
    - `Manga/[尾田荣一郎] 海贼王 第12卷.cbz` -> series=`海贼王`, author=`尾田荣一郎`, volume=12
    - `Manga/作者名/作品名/Vol.02/` -> series=`作品名`, author=`作者名`, volume=2
    """
    is_dir = path.is_dir() if path.exists() else (path.suffix.lower() not in MANGA_ARCHIVE_EXTENSIONS)
    raw_name = path.name if is_dir else re.sub(r"\.kepub$", "", path.stem, flags=re.I)
    if site := _SITE_FILE_RE.match(raw_name):
        raw_name = f"{site[1]} {site[2]}".strip()

    stripped, author_hint, circle_hint, year_hint, tags_hint = _extract_brackets(raw_name)
    volume_no, chapter_no, title_after_num = _extract_number(stripped)
    if year_hint is None:
        ym = _YEAR_RE.search(raw_name)
        if ym:
            year_hint = int(ym.group(1))

    # 相对路径父目录推断系列名（以及更上层的作者提示）
    parent_series: Optional[str] = None
    parent_author: Optional[str] = None
    if root is not None:
        try:
            rel_parts = path.resolve().relative_to(root.resolve()).parts
            parent_parts = rel_parts[:-1]
            # 忽略常见中间目录名（如 Volumes / Chapters / 卷 / 话）
            filtered_parents = [
                p for p in parent_parts
                if p.lower() not in {"volumes", "volume", "chapters", "chapter", "vol", "ch", "scans", "raw", "raws", "extra", "extras"}
                and p not in {"卷", "话", "話", "单行本", "单行", "连载", "連載", "番外", "特典"}
            ]
            if filtered_parents:
                parent_series = _clean_series_name(filtered_parents[-1])
                if len(filtered_parents) >= 2 and not author_hint:
                    parent_author = _clean_series_name(filtered_parents[-2])
        except ValueError:
            pass
    elif path.parent and path.parent.name and path.parent.name.lower() not in {"manga", "comics", "books", "downloads"}:
        parent_series = _clean_series_name(path.parent.name)

    # 决策系列名：父目录存在且文件名只是编号/副标题/纯年份时，优先用父目录
    if parent_series and (not title_after_num or _YEAR_RE.fullmatch(title_after_num)):
        series_title = parent_series
    else:
        # 明确的短标题或带卷号的不同作品不能被同一合集目录吞并。
        series_title = title_after_num or parent_series or _clean_series_name(raw_name)

    series_title = sanitize_filename(series_title, fallback=raw_name or "Unknown Series")

    if chapter_no is not None:
        kind = "chapter"
    elif volume_no is not None:
        kind = "volume"
    elif re.search(r"(?i)(?:oneshot|one[\s\-]shot|全一[卷册话]|短篇|单篇)", raw_name):
        kind = "oneshot"
    else:
        kind = "unknown"

    number_label = format_number_label(kind, volume_no, chapter_no)
    item_title = f"{series_title} {number_label}".strip() if number_label else (title_after_num or series_title)

    return ParsedMangaInfo(
        series_title=series_title,
        item_title=item_title,
        kind=kind,
        volume_no=volume_no,
        chapter_no=chapter_no,
        number_label=number_label,
        author_hint=author_hint or parent_author,
        circle_hint=circle_hint,
        year_hint=year_hint,
        tags_hint=tags_hint,
    )


def render_template(template: str, variables: dict[str, str], *, fallback: str = "manga") -> str:
    """安全渲染目录/文件名模板，自动清理多余空格与非法字符。"""
    result = template
    for key, val in variables.items():
        result = result.replace("{" + key + "}", str(val or ""))
    # 移除未替换的占位符
    result = re.sub(r"\{[a-zA-Z0-9_]+\}", "", result)
    result = _MULTISPACE_RE.sub(" ", result).strip(" -_.")
    return sanitize_filename(result, fallback=fallback)
