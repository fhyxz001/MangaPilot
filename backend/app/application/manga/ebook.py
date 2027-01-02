"""
EPUB 与 MOBI/AZW3 漫画的页面目录。

只解析结构并给出按阅读顺序排列的图片位置，不解包整本文件；带 DRM 或以文字为主的电子书给出明确原因。
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from html import unescape
from itertools import pairwise
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from app.application.manga.parser import IMAGE_EXTENSIONS, natural_sort_key

_MAX_DOCUMENT = 4 * 1024 * 1024
_IMAGE_REF = re.compile(
    r"<(?:\w+:)?(?:img|image)\b[^>]*?\b(?:src|xlink:href|href)\s*=\s*[\"']([^\"']+)[\"']", re.I | re.S
)
_NO_INDEX = 0xFFFFFFFF
_EXTH_COVER = 201
_EXTH_THUMBNAIL = 202


class EbookError(ValueError):
    """
    可直接展示的电子书解析错误，不包含本地文件路径。
    """


def _is_page(name: str) -> bool:
    """
    判断归档成员是否为漫画图片，排除系统生成的隐藏文件。

    :param name: 归档成员名称
    :return: 扩展名受支持且不是 macOS 元数据时返回 True
    """
    path = posixpath.basename(name)
    return "__macosx" not in name.lower() and not path.startswith("._") and Path(path).suffix.lower() in IMAGE_EXTENSIONS


def _document(archive: zipfile.ZipFile, name: str) -> str:
    """
    读取体积受限的文本成员，避免异常归档占满内存。

    :param archive: 已打开的 EPUB
    :param name: 成员名称
    :return: 按 UTF-8 宽松解码的文本
    :raises EbookError: 结构文件超出体积限制
    """
    if archive.getinfo(name).file_size > _MAX_DOCUMENT:
        raise EbookError("EPUB 结构文件过大，无法解析")
    return archive.read(name).decode("utf-8-sig", errors="replace")


def _resolve(base: str, href: str) -> str:
    """
    将文档内的相对引用换算为归档成员名称。

    :param base: 引用所在文档的成员名称
    :param href: 原始引用，可能带有实体、转义和锚点
    :return: 归一化后的成员名称
    """
    target = unquote(unescape(href).split("#", 1)[0].split("?", 1)[0])
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), target)).lstrip("/")


def _spine(archive: zipfile.ZipFile, names: set[str]) -> list[tuple[str, str]]:
    """
    按出版物声明的阅读顺序列出正文文档。

    :param archive: 已打开的 EPUB
    :param names: 归档内全部成员名称
    :return: 成员名称与媒体类型；缺少有效目录时为空列表
    """
    if "META-INF/container.xml" not in names:
        return []
    found = re.search(r"full-path\s*=\s*[\"']([^\"']+)[\"']", _document(archive, "META-INF/container.xml"))
    package = unescape(found[1]) if found else ""
    if package not in names:
        return []
    source = _document(archive, package)
    # 标准库解析器不限制实体展开，出版物清单也不需要自定义实体。
    if "<!ENTITY" in source.upper():
        raise EbookError("EPUB 目录包含不受支持的实体声明")
    try:
        root = ET.fromstring(source)
    except ET.ParseError:
        return []
    manifest = {
        node.get("id"): (_resolve(package, node.get("href") or ""), node.get("media-type") or "")
        for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "item"
    }
    order = [node.get("idref") for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "itemref"]
    return [manifest[key] for key in order if key in manifest and manifest[key][0] in names]


def epub_pages(archive: zipfile.ZipFile) -> list[str]:
    """
    按阅读顺序列出 EPUB 漫画页面。

    目录缺失或只引用了少数图片（例如以样式背景展示）时，退回全部图片的自然排序。

    :param archive: 已打开的 EPUB
    :return: 去重后的图片成员名称
    :raises EbookError: 文件受 DRM 保护，或内容以文字为主
    """
    names = {info.filename for info in archive.infolist() if not info.is_dir()}
    if "META-INF/encryption.xml" in names and "xmlenc#aes" in _document(archive, "META-INF/encryption.xml"):
        raise EbookError("此 EPUB 含 DRM 保护，无法读取")
    images = sorted((name for name in names if _is_page(name)), key=natural_sort_key)
    documents = _spine(archive, names)
    if len(documents) >= 5 and len(images) * 2 < len(documents):
        raise EbookError("此 EPUB 以文字为主，仅支持图片漫画")
    ordered: dict[str, None] = {}
    for name, media in documents:
        if media.startswith("image/") and _is_page(name):
            ordered[name] = None
            continue
        for href in _IMAGE_REF.findall(_document(archive, name)):
            target = _resolve(name, href)
            if target in names and _is_page(target):
                ordered[target] = None
    return list(ordered) if len(ordered) * 2 >= len(images) else images


def _number(data: bytes, offset: int, size: int = 4) -> int:
    """
    读取大端无符号整数；越界时返回零，由调用方按缺失处理。

    :param data: 记录内容
    :param offset: 起始偏移
    :param size: 字节数
    :return: 解析后的整数
    """
    return int.from_bytes(data[offset:offset + size], "big")


def _is_image_data(head: bytes) -> bool:
    """
    按文件头识别 MOBI 记录中的图片。

    :param head: 记录的前若干字节
    :return: 是否为阅读器可处理的图片
    """
    return (
        head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF8", b"BM"))
        or (head.startswith(b"RIFF") and head[8:12] == b"WEBP")
    )


def _extended(record: bytes) -> dict[int, int]:
    """
    提取 EXTH 中以整数表示的封面与缩略图序号。

    :param record: 首条记录，包含 MOBI 与 EXTH 头
    :return: EXTH 类型到数值的映射
    """
    start = 16 + _number(record, 20)
    if record[start:start + 4] != b"EXTH":
        return {}
    values, cursor = {}, start + 12
    for _ in range(min(_number(record, start + 8), 1000)):
        kind, length = _number(record, cursor), _number(record, cursor + 4)
        if length < 8:
            break
        if kind in (_EXTH_COVER, _EXTH_THUMBNAIL) and length == 12:
            values[kind] = _number(record, cursor + 8)
        cursor += length
    return values


def _records(stream: BinaryIO, size: int) -> list[int]:
    """
    读取 PalmDB 记录表。

    :param stream: 已打开的电子书
    :param size: 文件总字节数
    :return: 各记录起点，末尾附文件大小
    :raises EbookError: 文件头或记录表损坏
    """
    head = stream.read(78)
    if head[60:68] != b"BOOKMOBI":
        raise EbookError("不是有效的 MOBI / AZW3 文件")
    count = _number(head, 76, 2)
    table = stream.read(count * 8)
    offsets = [_number(table, index * 8) for index in range(count)] + [size]
    if count < 2 or len(table) != count * 8 or any(left > right for left, right in pairwise(offsets)):
        raise EbookError("MOBI / AZW3 记录表损坏，文件可能下载不完整")
    return offsets


def mobi_pages(path: Path) -> tuple[tuple[int, int], ...]:
    """
    列出 MOBI、AZW 或 AZW3 中的图片位置。

    图片按制作工具写入的顺序排列，封面提前；同时包含新旧两种格式的文件共用前半部分的图片。

    :param path: 电子书路径
    :return: 每页在文件中的起点和字节数
    :raises EbookError: 文件损坏、受 DRM 保护或没有图片
    """
    size = path.stat().st_size
    with path.open("rb") as stream:
        offsets = _records(stream, size)
        stream.seek(offsets[0])
        record = stream.read(min(offsets[1] - offsets[0], _MAX_DOCUMENT))
        if record[16:20] != b"MOBI":
            raise EbookError("此电子书格式过旧，无法读取")
        if _number(record, 12, 2):
            raise EbookError("此电子书含 DRM 保护，无法读取")
        first = _number(record, 108)
        if first == _NO_INDEX or not 0 < first < len(offsets) - 1:
            raise EbookError("此电子书没有漫画图片")
        pages: dict[int, tuple[int, int]] = {}
        for index in range(first, len(offsets) - 1):
            stream.seek(offsets[index])
            head = stream.read(16)
            # 分界记录之后是另一套正文，引用的仍是前面的图片。
            if head.startswith((b"BOUNDARY", b"\xe9\x8e\r\n")):
                break
            if _is_image_data(head):
                pages[index - first] = (offsets[index], offsets[index + 1] - offsets[index])
    extra = _extended(record)
    cover, thumbnail = extra.get(_EXTH_COVER), extra.get(_EXTH_THUMBNAIL)
    if thumbnail is not None and thumbnail != cover and len(pages) > 1:
        pages.pop(thumbnail, None)
    if not pages:
        raise EbookError("此电子书没有漫画图片")
    if cover in pages:
        return pages.pop(cover), *pages.values()
    return tuple(pages.values())
