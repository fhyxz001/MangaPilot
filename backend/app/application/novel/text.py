"""
TXT 轻小说解析：识别编码与章节标题，没有标题时按字数分节。
"""

import codecs
import re
from functools import lru_cache
from html import escape
from pathlib import Path

import chardet

from app.application.novel.model import Chapter, Metadata, Novel, NovelError, TocEntry

_MAX_BYTES = 40 * 1024 * 1024
_MAX_HEADING = 45
_SECTION_SIZE = 8000
_NUMERAL = "零〇一二三四五六七八九十百千两兩0-9０-９"
_VOLUME = re.compile(rf"^第\s*[{_NUMERAL}]{{1,9}}\s*[卷部篇]")
_CHAPTER = re.compile(
    rf"^(?:正文\s*)?第\s*[{_NUMERAL}]{{1,9}}\s*[章话話回节節幕集]"
    r"|^(?:序章|序幕|序言|序|楔子|引子|前言|终章|終章|最终章|最終章|尾声|尾聲|后记|後記|间章|間章|幕间|幕間|断章|斷章"
    rf"|番外篇?|外传|外傳|插图|插圖|彩页|彩頁)(?:$|[\s:：\-—·（(【{_NUMERAL}])"
    r"|^(?:prologue|epilogue|interlude|afterword|chapter\s*\d+)\b",
    re.I,
)
# 正文中以“第一章”开头的句子通常以标点收尾。
_SENTENCE_END = "，。,；;、…”』」"
_AUTHOR = re.compile(r"^\s*(?:作者|著者|原作)\s*[:：]\s*(\S.{0,40})$")


def _decode(data: bytes) -> str:
    """
    依次尝试 BOM、UTF-8、GB18030 和自动识别，避免短文本误判为西文编码。

    :param data: 文件内容
    :return: 解码后的文本
    :raises NovelError: 内容不是文本
    """
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace")
    if b"\0" in data[:4096]:
        raise NovelError("文件不是有效的文本")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    # 先识别日文与繁体编码，它们的字节通常也能被 GB18030 解开，但结果是乱码。
    guess = str(chardet.detect(data[:200_000]).get("encoding") or "").lower().replace("-", "_")
    candidates = ["gb18030"]
    if guess.startswith(("big5", "cp950", "shift_jis", "shiftjis", "cp932", "euc_jp", "euc_kr")):
        candidates.insert(0, guess)
    for name in candidates:
        try:
            return data.decode(name)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("gb18030", "replace")


@lru_cache(maxsize=4)
def _lines(path: str, stamp: int, size: int) -> tuple[str, ...]:
    """
    读取全部行并去除首尾空白，按文件指纹缓存，连续翻章不重复读取。

    :param path: 文件路径
    :param stamp: 修改时间
    :param size: 文件大小
    :return: 与原文行号一致的文本行
    :raises NovelError: 文件过大或不是文本
    """
    if size > _MAX_BYTES:
        raise NovelError("TXT 超过 40 MB，无法打开")
    return tuple(line.strip(" \t\u3000\ufeff\u00a0") for line in _decode(Path(path).read_bytes()).splitlines())


def _load(path: str) -> tuple[str, ...]:
    """
    按当前文件指纹读取文本行。

    :param path: 文件路径
    :return: 文本行
    """
    stat = Path(path).stat()
    return _lines(path, stat.st_mtime_ns, stat.st_size)


def _level(line: str) -> int | None:
    """
    判断一行是否为标题。

    :param line: 去除首尾空白的文本
    :return: 卷标题为零，章标题为一；普通正文为 None
    """
    if not line or len(line) > _MAX_HEADING or line[-1] in _SENTENCE_END:
        return None
    if _VOLUME.match(line):
        return 0
    return 1 if _CHAPTER.match(line) else None


def _headed(lines: tuple[str, ...], headings: list[tuple[int, int]]) -> tuple[list[Chapter], list[TocEntry]]:
    """
    按标题分章；只有标题没有正文的卷名并入下一章。

    :param lines: 文本行
    :param headings: 标题行号与层级
    :return: 章节和目录
    """
    chapters: list[Chapter] = []
    toc: list[TocEntry] = []
    waiting: list[tuple[int, int]] = []
    bounds = [*headings, (len(lines), 0)]
    opening = sum(map(len, lines[: headings[0][0]]))
    if opening:
        chapters.append(Chapter("卷首", opening, (0, headings[0][0])))
        toc.append(TocEntry("卷首", 1))
    for (start, level), (end, _) in zip(bounds, bounds[1:]):
        waiting.append((start, level))
        size = sum(map(len, lines[start + 1:end]))
        if not size and end != len(lines):
            continue
        # 文件开头的目录会形成一长串没有正文的标题，只保留紧邻的卷名和本章标题。
        waiting = [*[row for row in waiting[:-1] if row[1] == 0][-1:], waiting[-1]]
        number, first = len(chapters) + 1, waiting[0][0]
        chapters.append(Chapter(lines[start][:200], size + len(lines[start]), (first, end)))
        toc.extend(TocEntry(lines[row][:200], number, "" if row == first else f"nv-0-{row}", depth)
                   for row, depth in waiting)
        waiting = []
    return chapters, toc


def _sectioned(lines: tuple[str, ...]) -> tuple[list[Chapter], list[TocEntry]]:
    """
    没有可识别的标题时，在行边界按字数分节。

    :param lines: 文本行
    :return: 章节和目录
    """
    chapters: list[Chapter] = []
    start = size = 0
    for index, line in enumerate(lines, start=1):
        size += len(line)
        if size >= _SECTION_SIZE or (index == len(lines) and size):
            chapters.append(Chapter(f"第 {len(chapters) + 1} 节", size, (start, index)))
            start, size = index, 0
    return chapters, [TocEntry(chapter.title, number) for number, chapter in enumerate(chapters, start=1)]


def open_text(path: str) -> Novel:
    """
    读取 TXT 的章节与目录。

    :param path: 文件路径
    :return: 不含正文的结构；书名由文件名决定
    :raises NovelError: 文件为空、过大或不是文本
    """
    lines = _load(path)
    if not any(lines):
        raise NovelError("文件没有文字内容")
    headings = [(index, level) for index, line in enumerate(lines) if (level := _level(line)) is not None]
    chapters, toc = _headed(lines, headings) if len(headings) >= 2 else _sectioned(lines)
    if not any(entry.level == 0 for entry in toc if entry.title != "卷首"):
        toc = [TocEntry(entry.title, entry.chapter, entry.anchor) for entry in toc]
    author = next((found[1].strip() for line in lines[:30] if (found := _AUTHOR.match(line))), "")
    return Novel(Metadata(authors=(author,) if author else ()), tuple(chapters), tuple(toc))


def render_text(path: str, novel: Novel, number: int) -> str:
    """
    输出单章的 HTML，每个非空行为一段。

    :param path: 文件路径
    :param novel: 已解析的结构
    :param number: 从一开始的章节序号
    :return: 只含标题和段落的 HTML
    """
    start, end = (int(part) for part in novel.chapters[number - 1].parts)
    out = []
    for index, line in enumerate(_load(path)[start:end], start=start):
        if not line:
            continue
        if _level(line) is not None:
            out.append(f'<h2 id="nv-0-{index}">{escape(line, quote=False)}</h2>')
        else:
            out.append(f"<p>{escape(line, quote=False)}</p>")
    return "".join(out)
