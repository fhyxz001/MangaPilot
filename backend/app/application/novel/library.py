"""
轻小说目录扫描、系列归类与按章读取。
"""

import re
import zipfile
import zlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from html import unescape
from pathlib import Path, PurePosixPath
from typing import Any

from app.application.manga.doujin_scan import ScanReport
from app.application.manga.parser import _parse_cn_number
from app.application.manga.settings import load_manga_settings
from app.application.novel.epub import open_epub, read_image, render_epub
from app.application.novel.model import Metadata, Novel, NovelError
from app.application.novel.text import open_text, render_text

EXTENSIONS = frozenset({".epub", ".txt"})
_MAX_DEPTH = 8
_UNTITLED = frozenset({"unknown", "untitled", "未知", "无标题", "無標題", "未命名"})
_TRIM = " \t\u3000_-–—:：·.,，、~～[(（【《"
_LEADING = re.compile(r"^(?:\s*[\[【][^\]】]{1,40}[\]】])+\s*")
_TRAILING = re.compile(r"(?:\s*[\[【(（][^\]】)）]{1,40}[\]】)）])+\s*$")
_QUOTED = re.compile(r"《([^》]{1,120})》\s*(.*)$")
_AUTHOR = re.compile(r"作者\s*[:：]?\s*([^\s《》\[\]【】]{1,40})")
# 依次尝试，越靠前的写法越明确；“第二部”属于系列副标题，不当作卷号。
_VOLUMES = tuple(re.compile(pattern, re.I) for pattern in (
    r"第\s*(\d{1,3}(?:\.\d{1,2})?|[一二两三四五六七八九十]{1,3})\s*[卷巻册冊集]",
    r"(?:^|[\s_\-\[(（【.])vol(?:ume)?[.\s_]*(\d{1,3}(?:\.\d{1,2})?)(?!\d)",
    r"[卷巻]\s*(\d{1,3}(?:\.\d{1,2})?|[一二两三四五六七八九十]{1,3})(?=$|[\s_\-:：(（\[【])",
    r"[(（\[【]\s*(\d{1,3}(?:\.\d{1,2})?)\s*[)）\]】]",
    r"[\s_\-–—\]】)）]#?(\d{1,3}(?:\.\d{1,2})?)(?=$|[\s_\-–—:：(（\[【~～])",
    r"(?<=[\u3040-\u30ff\u3400-\u9fff！？!?])(\d{1,3}(?:\.\d{1,2})?)(?=$|[\s:：(（\[【])",
    r"[\s_\-(（\[【]([上中下])[卷巻册冊]?[)）\]】]?$",
))
_PARTS = {"上": 1.0, "中": 2.0, "下": 3.0}
_ONLY_NUMBER = re.compile(r"#?\d{1,3}(?:\.\d{1,2})?")
_LETTER = re.compile(r"[^\W\d_]")


@dataclass(frozen=True, slots=True)
class Identity:
    """
    书籍在书架中的归属。

    :param title: 单本标题
    :param author: 作者，多人以顿号分隔
    :param series: 系列名，单行本与标题相同
    :param volume: 卷号，无法识别时为 None
    """

    title: str
    author: str
    series: str
    volume: float | None


@dataclass(frozen=True, slots=True)
class ScannedBook:
    """
    单个文件的扫描结果。

    :param name: 相对书库根目录的路径
    :param size: 文件字节数
    :param stamp: 修改时间，纳秒
    :param identity: 书架归属；文件未变化时为 None
    :param novel: 解析后的结构；未变化或无法读取时为 None
    :param error: 无法读取的原因
    """

    name: str
    size: int
    stamp: int
    identity: Identity | None = None
    novel: Novel | None = None
    error: str = ""


def novel_root() -> Path | None:
    """
    返回已配置的轻小说目录。

    :return: 绝对路径；未配置时为 None
    """
    configured = load_manga_settings().novel_dir.strip()
    return Path(configured) if configured and Path(configured).is_absolute() else None


@lru_cache(maxsize=24)
def _open(path: str, stamp: int, size: int) -> Novel:
    """
    按文件指纹缓存结构，翻章时不重复解析整本书。

    :param path: 文件路径
    :param stamp: 修改时间，仅作为缓存键
    :param size: 文件大小，仅作为缓存键
    :return: 书目、章节与目录
    :raises NovelError: 文件损坏或格式不受支持
    """
    try:
        return open_epub(path) if path.lower().endswith(".epub") else open_text(path)
    except NovelError:
        raise
    except (OSError, ValueError, KeyError, RuntimeError, zlib.error, zipfile.BadZipFile) as exc:
        raise NovelError("读取失败，请检查文件是否损坏或下载不完整") from exc


def open_novel(path: Path) -> Novel:
    """
    读取一本轻小说的结构。

    :param path: 已核对归属的文件路径
    :return: 书目、章节与目录
    :raises NovelError: 文件不可读
    """
    try:
        stat = path.stat()
    except OSError as exc:
        raise NovelError("文件不存在或没有读取权限") from exc
    return _open(str(path), stat.st_mtime_ns, stat.st_size)


def render_chapter(path: Path, number: int, image_url: str = "") -> str:
    """
    输出单章的安全 HTML。

    :param path: 已核对归属的文件路径
    :param number: 从一开始的章节序号
    :param image_url: 图片地址模板，含 ``{index}``
    :return: 只含白名单标签的 HTML
    :raises NovelError: 章节不存在或无法读取
    """
    novel = open_novel(path)
    if not 1 <= number <= len(novel.chapters):
        raise NovelError("章节不存在，请返回目录重新选择")
    try:
        if path.suffix.lower() == ".epub":
            return render_epub(str(path), novel, number, image_url)
        return render_text(str(path), novel, number)
    except NovelError:
        raise
    except (OSError, ValueError, KeyError, RuntimeError, zlib.error, zipfile.BadZipFile) as exc:
        raise NovelError("章节读取失败，请检查文件是否损坏") from exc


def load_image(path: Path, index: int) -> bytes:
    """
    读取书内图片。

    :param path: 已核对归属的文件路径
    :param index: 归档序号
    :return: 原始图片字节
    :raises NovelError: 图片不存在或无法读取
    """
    try:
        return read_image(str(path), index)
    except NovelError:
        raise
    except (OSError, ValueError, KeyError, RuntimeError, zlib.error, zipfile.BadZipFile) as exc:
        raise NovelError("图片读取失败，请检查文件是否损坏") from exc


def search_text(path: Path, query: str, limit: int = 100) -> dict[str, Any]:
    """
    在全书正文中查找文字。

    :param path: 已核对归属的文件路径
    :param query: 不区分大小写的关键词
    :param limit: 返回条数上限
    :return: 命中列表和是否截断；``ordinal`` 为该命中在本章内的次序，供阅读器定位
    :raises NovelError: 文件不可读
    """
    needle = query.strip().lower()
    hits: list[dict[str, Any]] = []
    for number, chapter in enumerate(open_novel(path).chapters, start=1):
        text = unescape(re.sub(r"<[^>]+>", "", render_chapter(path, number)))
        lowered = text.lower()
        position, ordinal = lowered.find(needle), 0
        while position >= 0:
            if len(hits) >= limit:
                return {"items": hits, "truncated": True}
            hits.append({
                "chapter": number, "title": chapter.title, "ordinal": ordinal,
                "before": text[max(0, position - 24):position].strip(),
                "match": text[position:position + len(needle)],
                "after": text[position + len(needle):position + len(needle) + 40].strip(),
            })
            position, ordinal = lowered.find(needle, position + len(needle)), ordinal + 1
    return {"items": hits, "truncated": False}


def split_volume(title: str) -> tuple[str, float | None]:
    """
    把标题拆成系列名和卷号。

    :param title: 书名或文件名
    :return: 系列名与卷号；标题只有卷号时系列名为空，没有卷号时返回整理后的标题
    """
    text = " ".join(title.replace("_", " ").split())
    if _ONLY_NUMBER.fullmatch(text):
        return "", float(text.lstrip("#"))
    for pattern in _VOLUMES:
        # 书名本身可能含数字（例如“等级 1 的勇者 3”），卷号取最后一处。
        found = next(reversed(list(pattern.finditer(text))), None)
        if not found:
            continue
        raw = found[1]
        number = _PARTS.get(raw) or (float(raw) if raw[0].isdigit() else _parse_cn_number(raw))
        if number is not None:
            return text[:found.start()].strip(_TRIM), number
    return (_TRAILING.sub("", text) or text).strip(), None


def classify(name: str, metadata: Metadata) -> Identity:
    """
    确定书籍的标题、作者、系列和卷号。

    系列依次取自书内元数据、带卷号的书名或文件名、两层以上目录的上级目录，最后以书名单独成册。

    :param name: 相对书库根目录的路径
    :param metadata: 书内信息
    :return: 书架归属
    """
    relative = PurePosixPath(name)
    parents = relative.parts[:-1]
    stem = relative.stem
    hint = _AUTHOR.search(stem)
    quoted = _QUOTED.search(stem)
    if quoted:
        stem = f"{quoted[1]} {_AUTHOR.sub('', quoted[2])}".strip()
    elif hint:
        stem = _AUTHOR.sub("", stem).strip(_TRIM) or stem
    # 开头的方括号多为作者或来源；去掉后只剩卷号时，说明括号里就是书名。
    bare = _LEADING.sub("", stem)
    stem = bare if _LETTER.search(re.sub(r"第|卷|册|冊|vol", "", bare, flags=re.I)) else stem
    title = metadata.title if metadata.title.strip().lower() not in _UNTITLED else ""
    title = title or " ".join(stem.replace("_", " ").split())
    author = "、".join(metadata.authors) or (hint[1] if hint else "") or (parents[0] if len(parents) >= 2 else "")
    series, volume = metadata.series, metadata.volume
    for source in (title, stem):
        prefix, number = split_volume(source)
        if number is None:
            continue
        volume = number if volume is None else volume
        series = series or prefix
        if series:
            break
    if not series and parents and (volume is not None or len(parents) >= 2):
        series = _TRAILING.sub("", parents[-1]).strip() or parents[-1]
    return Identity(title[:300], author[:200], (series or split_volume(title)[0] or title)[:300], volume)


def safe_path(root: Path, name: str) -> Path | None:
    """
    按索引中的相对路径定位文件，逐层拒绝链接，防止扫描后目录被替换。

    :param root: 轻小说目录
    :param name: 索引保存的相对路径
    :return: 可读取的文件；越界、链接或已移除时为 None
    """
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() not in EXTENSIONS:
        return None
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink() or path.is_junction():
            return None
    return path if path.is_file() else None


def _files(folder: Path, report: ScanReport, depth: int = 0) -> Iterator[Path]:
    """
    递归列出轻小说文件。

    :param folder: 当前目录
    :param report: 收集跳过原因
    :param depth: 当前层级
    :yields: 支持的文件
    """
    for child in report.entries(folder):
        if child.is_dir():
            if depth >= _MAX_DEPTH:
                report.skip(child, "目录层级过深")
            else:
                yield from _files(child, report, depth + 1)
        elif child.suffix.lower() in EXTENSIONS:
            yield child
        elif child.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".opf", ".json", ".nfo"}:
            report.skip(child, "只支持 EPUB 和 TXT")


def scan_books(report: ScanReport, known: Mapping[str, Any]) -> Iterator[ScannedBook]:
    """
    扫描轻小说目录；指纹未变的文件不重新解析，上次无法读取的文件会重试。

    :param report: 指定书库根目录并收集跳过原因
    :param known: 现有索引，以相对路径为键
    :yields: 每个文件的结果
    :raises OSError: 目录不存在或无法读取
    """
    root = report.root
    if not root.is_dir():
        raise OSError("轻小说目录不存在")
    for path in _files(root, report):
        name = path.relative_to(root).as_posix()
        stat = path.stat()
        old = known.get(name)
        if old and not old["error"] and (old["size"], old["stamp"]) == (stat.st_size, stat.st_mtime_ns):
            yield ScannedBook(name, stat.st_size, stat.st_mtime_ns)
            continue
        try:
            novel = open_novel(path)
            yield ScannedBook(name, stat.st_size, stat.st_mtime_ns, classify(name, novel.metadata), novel)
        except NovelError as exc:
            yield ScannedBook(name, stat.st_size, stat.st_mtime_ns, classify(name, Metadata()), error=str(exc))
