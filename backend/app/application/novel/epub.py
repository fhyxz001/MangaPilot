"""
EPUB 轻小说解析：读取书目、目录与阅读顺序，并把正文重建为白名单内的 HTML。

正文来自不受信任的文件，因此从不输出原始标记：只保留排版需要的标签和少量自行生成的属性，
脚本、样式、表单与外部资源一律丢弃。
"""

from __future__ import annotations

import codecs
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from html import escape, unescape
from typing import Any
from urllib.parse import unquote

from lxml import etree

from app.application.manga.ebook import _resolve
from app.application.manga.parser import IMAGE_EXTENSIONS
from app.application.novel.model import Chapter, Metadata, Novel, NovelError, TocEntry

_MAX_DOCUMENT = 8 * 1024 * 1024
_MAX_CHAPTER = 120_000
_MAX_DESCRIPTION = 4000
# 少于此字数且没有标题的文档多为插图页，不单独成章。
_MIN_SECTION = 50

_KEPT = frozenset(
    "p div h1 h2 h3 h4 h5 h6 blockquote ul ol li dl dt dd table thead tbody tr td th aside figure figcaption pre "
    "em i b strong u s del sub sup small ruby rt rp rb".split()
)
# 这些块级标签可能直接包含文字，换成普通块以免与前后文连成一行。
_BLOCKS = frozenset("section article header footer main address center nav".split())
_VOID = frozenset({"br", "hr"})
_DROPPED = frozenset(
    "script style head title desc iframe object embed audio video source canvas form input button select textarea "
    "template noscript link meta base".split()
)
_HEADINGS = frozenset({"h1", "h2", "h3"})
_XML_ENTITIES = frozenset({"amp", "lt", "gt", "quot", "apos"})
_ENTITY = re.compile(r"&([A-Za-z][A-Za-z0-9]{1,31});")
_DECLARATION = re.compile(r"<\?xml[^>]*\?>", re.I)
_DOCTYPE = re.compile(r"<!DOCTYPE[^>\[]*(?:\[.*?\]\s*)?>", re.I | re.S)
_ENCODING = re.compile(rb"<\?xml[^>]*encoding\s*=\s*[\"']([\w.-]+)[\"']", re.I)
_ALIGN = re.compile(r"text-align\s*:\s*(center|right)", re.I)
_NOTE_TEXT = re.compile(r"^[\[【(（〔]?\s*(?:注释?|註|译注|[*＊※†‡]{1,3}|\d{1,3}|[①-⑳])\s*\d{0,3}[\]】)）〕]?$")
_SPACES = " \t\r\n\u00a0\u3000"


@dataclass(slots=True)
class _Package:
    """
    EPUB 包文件中与阅读有关的内容。

    :param root: OPF 根元素
    :param name: OPF 成员名称
    :param manifest: 条目标识到成员名称、媒体类型和属性的映射
    :param spine: 按阅读顺序排列的正文成员名称
    """

    root: Any
    name: str
    manifest: dict[str, tuple[str, str, str]]
    spine: list[str]


@dataclass(slots=True)
class _Entry:
    """
    尚未对应到章节的目录条目。

    :param title: 展示标题
    :param document: 目标文档成员名称
    :param fragment: 文档内的元素标识
    :param level: 层级
    """

    title: str
    document: str
    fragment: str
    level: int


@dataclass(slots=True)
class _Context:
    """
    渲染单章时解析链接和图片所需的信息。

    :param image_url: 由成员序号生成图片地址的模板，含 ``{index}``
    :param documents: 正文成员名称到文档序号和章节序号的映射
    :param images: 图片成员名称到归档序号的映射
    :param name: 当前文档的成员名称
    :param out: 已生成的 HTML 片段
    """

    image_url: str
    documents: dict[str, tuple[int, int]]
    images: dict[str, int]
    name: str = ""
    out: list[str] = field(default_factory=list)


def _local(node: Any) -> str:
    """
    返回小写的本地标签名，兼容未声明命名空间的前缀。

    :param node: XML 节点
    :return: 标签名；注释等非元素节点为空字符串
    """
    return re.split(r"[}:]", node.tag)[-1].lower() if isinstance(node.tag, str) else ""


def _attr(node: Any, name: str) -> str:
    """
    按本地名称读取属性，忽略命名空间。

    :param node: XML 元素
    :param name: 小写属性名
    :return: 去除首尾空白的取值；不存在时为空字符串
    """
    for key, value in node.attrib.items():
        if re.split(r"[}:]", str(key))[-1].lower() == name:
            return str(value).strip()
    return ""


def _find(node: Any, name: str) -> Iterator[Any]:
    """
    遍历指定标签名的后代元素。

    :param node: 起始元素
    :param name: 小写标签名
    :yields: 匹配的元素
    """
    return (child for child in node.iter() if _local(child) == name)


def _text(node: Any) -> str:
    """
    合并元素内的文字并压缩空白。

    :param node: XML 元素
    :return: 单行文本
    """
    return " ".join("".join(node.itertext()).split())


def _expand(match: re.Match[str]) -> str:
    """
    将 HTML 命名实体换成字符，移除文档类型声明后解析器不再认识它们。

    :param match: 命名实体
    :return: 已转义的字符；未知实体丢弃
    """
    if match[1] in _XML_ENTITIES:
        return match[0]
    value = unescape(match[0])
    return "" if value == match[0] else escape(value)


def _parse(data: bytes) -> Any:
    """
    宽松解析 XHTML、OPF 或 NCX，不加载外部实体和网络资源。

    :param data: 成员内容
    :return: 根元素；内容无法识别时为 None
    """
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        source = data.decode("utf-16", "replace")
    else:
        declared = _ENCODING.search(data[:300])
        name = declared[1].decode("ascii").lower() if declared else "utf-8"
        try:
            source = data.decode("utf-8-sig" if name in {"utf-8", "utf8"} else name, "replace")
        except LookupError:
            source = data.decode("utf-8-sig", "replace")
    # 声明与文档类型会改变编码判断，并可能携带实体定义。
    source = _DOCTYPE.sub("", _DECLARATION.sub("", source, count=1), count=1)
    parser = etree.XMLParser(recover=True, resolve_entities=False, no_network=True, remove_comments=True,
                             remove_pis=True)
    try:
        return etree.fromstring(_ENTITY.sub(_expand, source).strip().encode("utf-8"), parser)
    except (etree.XMLSyntaxError, ValueError):
        return None


def _read(archive: zipfile.ZipFile, name: str) -> Any:
    """
    读取并解析体积受限的成员。

    :param archive: 已打开的 EPUB
    :param name: 成员名称
    :return: 根元素；无法识别时为 None
    :raises NovelError: 单个文档过大
    """
    if archive.getinfo(name).file_size > _MAX_DOCUMENT:
        raise NovelError("单个章节文件过大，无法解析")
    return _parse(archive.read(name))


def _body(archive: zipfile.ZipFile, name: str) -> Any:
    """
    返回正文元素。

    :param archive: 已打开的 EPUB
    :param name: 正文成员名称
    :return: ``body`` 元素，缺失时为根元素；无法识别时为 None
    """
    root = _read(archive, name)
    return None if root is None else next(_find(root, "body"), root)


def _package(archive: zipfile.ZipFile, names: set[str]) -> _Package:
    """
    读取包文件、资源清单和阅读顺序。

    :param archive: 已打开的 EPUB
    :param names: 归档内全部成员名称
    :return: 解析后的包信息
    :raises NovelError: 缺少目录文件或没有正文
    """
    container = _read(archive, "META-INF/container.xml") if "META-INF/container.xml" in names else None
    rootfile = next(_find(container, "rootfile"), None) if container is not None else None
    name = unquote(_attr(rootfile, "full-path")) if rootfile is not None else ""
    if name not in names:
        name = next((item for item in sorted(names) if item.lower().endswith(".opf")), "")
    root = _read(archive, name) if name else None
    if root is None:
        raise NovelError("EPUB 缺少目录文件，可能下载不完整")
    manifest = {
        _attr(node, "id"): (_resolve(name, _attr(node, "href")), _attr(node, "media-type").lower(),
                            _attr(node, "properties").lower())
        for node in _find(root, "item")
    }
    spine = []
    for node in _find(root, "itemref"):
        target = manifest.get(_attr(node, "idref"))
        if target and target[0] in names and not target[1].startswith("image/") and target[0] not in spine:
            spine.append(target[0])
    if not spine:
        raise NovelError("EPUB 没有可阅读的正文")
    return _Package(root, name, manifest, spine)


def _number(value: str) -> float | None:
    """
    解析系列序号。

    :param value: 原始文本
    :return: 非负数值；无法解析时为 None
    """
    try:
        number = float(value)
    except ValueError:
        return None
    return number if 0 <= number < 10000 else None


def _plain(value: str) -> str:
    """
    将可能带有标记的简介转为分行纯文本。

    :param value: 原始简介
    :return: 限长后的纯文本
    """
    text = re.sub(r"(?i)<\s*(?:br|/p|/div|/li)[^>]*>", "\n", unescape(value))
    lines = (" ".join(line.split()) for line in unescape(re.sub(r"<[^>]+>", "", text)).splitlines())
    return "\n".join(line for line in lines if line)[:_MAX_DESCRIPTION]


def _metadata(root: Any) -> Metadata:
    """
    读取书目信息，系列同时支持 Calibre 与 EPUB 3 的写法。

    :param root: OPF 根元素
    :return: 书目信息
    """
    named: dict[str, str] = {}
    refined: dict[tuple[str, str], str] = {}
    collections: list[tuple[str, str]] = []
    for node in _find(root, "meta"):
        prop, target = _attr(node, "property").lower(), _attr(node, "refines").lstrip("#")
        if name := _attr(node, "name").lower():
            named.setdefault(name, _attr(node, "content"))
        elif target:
            refined[(target, prop)] = _text(node)
        elif prop == "belongs-to-collection":
            collections.append((_attr(node, "id"), _text(node)))

    def values(name: str) -> list[Any]:
        """
        读取非空的 Dublin Core 元素。
        """
        return [node for node in _find(root, name) if _text(node)]

    authors = []
    for node in values("creator"):
        role = _attr(node, "role") or refined.get((_attr(node, "id"), "role"), "")
        if role in ("", "aut"):
            authors.append(_text(node))
    series, volume = named.get("calibre:series", ""), _number(named.get("calibre:series_index", ""))
    for key, title in collections:
        if not series and refined.get((key, "collection-type"), "series") == "series":
            series, volume = title, _number(refined.get((key, "group-position"), ""))
    titles, publishers, languages = values("title"), values("publisher"), values("language")
    descriptions = ["".join(node.itertext()) for node in values("description")]
    return Metadata(
        title=_text(titles[0])[:300] if titles else "",
        authors=tuple(dict.fromkeys(authors))[:5],
        series=" ".join(series.split())[:300],
        volume=volume if series else None,
        description=_plain(descriptions[0]) if descriptions else "",
        publisher=_text(publishers[0])[:120] if publishers else "",
        language=_text(languages[0])[:20] if languages else "",
        tags=tuple(dict.fromkeys(_text(node)[:40] for node in values("subject")))[:20],
    )


def _nav_entries(node: Any, base: str, level: int = 0) -> Iterator[_Entry]:
    """
    展开 EPUB 3 导航列表。

    :param node: ``nav`` 或 ``ol`` 元素
    :param base: 导航文档成员名称
    :param level: 当前层级
    :yields: 目录条目
    """
    for item in node:
        tag = _local(item)
        if tag == "ol":
            yield from _nav_entries(item, base, level)
        elif tag == "li":
            link = next((child for child in item.iter() if _local(child) == "a"), None)
            nested = next((child for child in item if _local(child) == "ol"), None)
            # 分组标题没有链接，此时取到的是下级条目的链接，不能当作本级目标。
            owned = link is not None and (nested is None or nested not in link.iterancestors())
            if link is not None and owned and _text(link):
                path, _, fragment = _attr(link, "href").partition("#")
                yield _Entry(_text(link)[:200], _resolve(base, path) if path else base, unquote(fragment), level)
            if nested is not None:
                yield from _nav_entries(nested, base, level + 1 if owned else level)


def _ncx_entries(node: Any, base: str, level: int = 0) -> Iterator[_Entry]:
    """
    展开 EPUB 2 的 NCX 目录。

    :param node: ``navMap`` 或 ``navPoint`` 元素
    :param base: NCX 成员名称
    :param level: 当前层级
    :yields: 目录条目
    """
    for point in node:
        if _local(point) != "navpoint":
            continue
        label = next((child for child in point if _local(child) == "navlabel"), None)
        content = next((child for child in point if _local(child) == "content"), None)
        if label is not None and content is not None and _text(label):
            path, _, fragment = _attr(content, "src").partition("#")
            yield _Entry(_text(label)[:200], _resolve(base, path), unquote(fragment), level)
        yield from _ncx_entries(point, base, level + 1)


def _entries(archive: zipfile.ZipFile, names: set[str], package: _Package) -> list[_Entry]:
    """
    优先读取导航文档，缺失时使用 NCX；目录损坏不影响阅读。

    :param archive: 已打开的 EPUB
    :param names: 归档内全部成员名称
    :param package: 包信息
    :return: 目标位于正文中的目录条目
    """
    found: list[_Entry] = []
    for path, media, properties in package.manifest.values():
        if path not in names:
            continue
        if "nav" in properties.split():
            root = _read(archive, path)
            navs = list(_find(root, "nav")) if root is not None else []
            chosen = next((nav for nav in navs if _attr(nav, "type") == "toc"), navs[0] if navs else None)
            if chosen is not None:
                found = list(_nav_entries(chosen, path))
                break
        elif media == "application/x-dtbncx+xml" and not found:
            root = _read(archive, path)
            start = next(_find(root, "navmap"), None) if root is not None else None
            if start is not None:
                found = list(_ncx_entries(start, path))
    return [entry for entry in found if entry.document in package.spine]


def _chapters(archive: zipfile.ZipFile, spine: list[str], entries: list[_Entry]) -> list[Chapter]:
    """
    按目录把连续的正文文档合并为章节，没有目录时由标题和字数划分。

    :param archive: 已打开的 EPUB
    :param spine: 正文成员名称
    :param entries: 目录条目
    :return: 章节列表
    """
    titles: dict[str, str] = {}
    for entry in entries:
        titles.setdefault(entry.document, entry.title)
    groups: list[tuple[str, int, list[str]]] = []
    for name in spine:
        body = _body(archive, name)
        size = len("".join("".join(body.itertext()).split())) if body is not None else 0
        title = titles.get(name, "")
        starts = not groups or bool(title)
        if not titles and body is not None:
            heading = next((_text(node) for node in body.iter() if _local(node) in _HEADINGS and _text(node)), "")
            title = heading[:200]
            starts = not groups or bool(heading) or size >= _MIN_SECTION
        if not starts and groups[-1][1] + size > _MAX_CHAPTER:
            title, starts = f"{groups[-1][0].removesuffix('（续）')}（续）", True
        if starts:
            groups.append((title or ("卷首" if not groups else f"第 {len(groups) + 1} 节"), size, [name]))
        else:
            head, total, documents = groups[-1]
            groups[-1] = (head, total + size, [*documents, name])
    return [Chapter(title, size, tuple(documents)) for title, size, documents in groups]


def _anchor(document: int, fragment: str) -> str:
    """
    生成不会与页面其他元素冲突的标识。

    :param document: 文档序号，避免不同文档使用相同标识
    :param fragment: 原始元素标识
    :return: 只含安全字符的标识
    """
    return f"nv-{document}-{re.sub(r'[^0-9A-Za-z_-]', '_', fragment)[:80]}"


def _images(archive: zipfile.ZipFile) -> dict[str, int]:
    """
    建立图片成员索引；SVG 可携带脚本，不作为图片提供。

    :param archive: 已打开的 EPUB
    :return: 成员名称到归档序号的映射
    """
    return {
        info.filename: index for index, info in enumerate(archive.infolist())
        if "." in info.filename and f".{info.filename.rsplit('.', 1)[-1].lower()}" in IMAGE_EXTENSIONS
    }


def _cover(archive: zipfile.ZipFile, package: _Package, images: dict[str, int]) -> int | None:
    """
    依次使用封面属性、封面声明和首个正文文档中的图片。

    :param archive: 已打开的 EPUB
    :param package: 包信息
    :param images: 图片成员索引
    :return: 图片的归档序号；没有封面时为 None
    """
    declared = next((_attr(node, "content") for node in _find(package.root, "meta")
                     if _attr(node, "name").lower() == "cover"), "")
    candidates = [path for path, _, properties in package.manifest.values() if "cover-image" in properties.split()]
    if declared in package.manifest:
        candidates.append(package.manifest[declared][0])
    for name in package.spine[:2]:
        body = _body(archive, name)
        if body is not None:
            candidates.extend(_resolve(name, _attr(node, "src") or _attr(node, "href")) for node in body.iter()
                              if _local(node) in ("img", "image"))
    return next((images[path] for path in candidates if path in images), None)


def open_epub(path: str) -> Novel:
    """
    读取 EPUB 的书目、章节与目录。

    :param path: 文件路径
    :return: 不含正文的结构
    :raises NovelError: 文件损坏、受 DRM 保护或没有正文
    """
    with zipfile.ZipFile(path) as archive:
        names = {info.filename for info in archive.infolist() if not info.is_dir()}
        if "META-INF/encryption.xml" in names and b"xmlenc#aes" in archive.read("META-INF/encryption.xml"):
            raise NovelError("此 EPUB 含 DRM 保护，无法读取")
        package = _package(archive, names)
        entries = _entries(archive, names, package)
        chapters = _chapters(archive, package.spine, entries)
        if not sum(chapter.size for chapter in chapters):
            raise NovelError("此 EPUB 没有文字内容，图片漫画请放入漫画书库")
        owner = {name: number for number, chapter in enumerate(chapters, start=1) for name in chapter.parts}
        order = {name: index for index, name in enumerate(package.spine)}
        toc = [TocEntry(entry.title, owner[entry.document],
                        _anchor(order[entry.document], entry.fragment) if entry.fragment else "", entry.level)
               for entry in entries]
        listed = {entry.chapter for entry in toc}
        toc.extend(TocEntry(chapter.title, number) for number, chapter in enumerate(chapters, start=1)
                   if number not in listed)
        # 补入的卷首和续章按阅读位置归位，原有条目之间的顺序不变。
        toc.sort(key=lambda entry: entry.chapter)
        return Novel(_metadata(package.root), tuple(chapters), tuple(toc),
                     _cover(archive, package, _images(archive)))


def _image_html(node: Any, context: _Context) -> str:
    """
    生成图片或内嵌注释的标记。

    :param node: ``img`` 或 SVG ``image`` 元素
    :param context: 渲染信息
    :return: HTML 片段；图片不在归档内时为空字符串
    """
    alt = _attr(node, "alt")
    # 部分中文电子书把注释全文放在小图标的替代文本中。
    if alt and "footnote" in _attr(node, "class").lower():
        return f'<a href="#" data-note="{escape(alt[:2000])}">[注]</a>'
    index = context.images.get(_resolve(context.name, _attr(node, "src") or _attr(node, "href")))
    if index is None:
        return ""
    return f'<img src="{escape(context.image_url.format(index=index))}" alt="{escape(alt[:200])}" loading="lazy">'


def _link_html(node: Any, context: _Context) -> str:
    """
    生成链接起始标记：站内引用换成章节位置，外部只保留网页地址。

    :param node: ``a`` 元素
    :param context: 渲染信息
    :return: 起始标记；无法使用的链接为空字符串
    """
    href = _attr(node, "href")
    if re.match(r"https?://", href, re.I):
        return f'<a href="{escape(href)}" target="_blank" rel="noopener noreferrer">'
    path, _, fragment = href.partition("#")
    target = context.documents.get(_resolve(context.name, path) if path else context.name)
    if not href or target is None:
        return ""
    document, chapter = target
    label = _text(node)
    is_note = bool(fragment) and (
        "noteref" in _attr(node, "type") or "footnote" in _attr(node, "class").lower()
        or bool(_NOTE_TEXT.match(label)) or (not label and next(_find(node, "img"), None) is not None))
    # 没有锚点时指向文档起点，同一章可能由多个文档组成。
    anchor = _anchor(document, unquote(fragment))
    return f'<a href="#" data-chapter="{chapter}" data-anchor="{anchor}"{" data-ref" if is_note else ""}>'


def _render(node: Any, context: _Context) -> None:
    """
    递归输出白名单标签；其余标签只保留其中的文字。解析器限制嵌套深度，不会耗尽调用栈。

    :param node: 当前元素
    :param context: 渲染信息，结果追加到 ``out``
    """
    tag, out = _local(node), context.out
    if not tag or tag in _DROPPED:
        return
    if tag in ("img", "image"):
        out.append(_image_html(node, context))
        return
    if tag in _VOID:
        out.append(f"<{tag}>")
        return
    identity = _attr(node, "id")
    mark = f' id="{_anchor(context.documents[context.name][0], identity)}"' if identity else ""
    opening, closing = "", ""
    if tag == "a":
        opening = _link_html(node, context)
        closing = "</a>" if opening else ""
    elif tag in _KEPT or tag in _BLOCKS:
        style = _ALIGN.search(_attr(node, "style"))
        align = style[1].lower() if style else _attr(node, "align").lower()
        if align not in ("center", "right"):
            align = "center" if tag == "center" or "center" in _attr(node, "class").lower() else ""
        name = "div" if tag in _BLOCKS else tag
        opening = f"<{name}{mark}" + (f' data-align="{align}">' if align else ">")
        closing = f"</{name}>"
        mark = ""
    if mark:
        out.append(f"<span{mark}></span>")
    out.append(opening)
    if node.text:
        # 段首缩进由阅读器设置，去掉原文用空格排出的缩进。
        out.append(escape(node.text.lstrip(_SPACES) if tag in ("p", "div") else node.text, quote=False))
    for child in node:
        _render(child, context)
        if child.tail:
            out.append(escape(child.tail, quote=False))
    out.append(closing)


def render_epub(path: str, novel: Novel, number: int, image_url: str) -> str:
    """
    输出单章的安全 HTML。

    :param path: 文件路径
    :param novel: 已解析的结构
    :param number: 从一开始的章节序号
    :param image_url: 图片地址模板，含 ``{index}``
    :return: 只含白名单标签的 HTML
    """
    documents: dict[str, tuple[int, int]] = {}
    for index, chapter in enumerate(novel.chapters, start=1):
        for name in chapter.parts:
            documents[str(name)] = (len(documents), index)
    with zipfile.ZipFile(path) as archive:
        context = _Context(image_url, documents, _images(archive))
        for name in novel.chapters[number - 1].parts:
            body = _body(archive, str(name))
            if body is None:
                continue
            context.name = str(name)
            context.out.append(f'<div id="{_anchor(documents[str(name)][0], "")}">')
            _render(body, context)
            context.out.append("</div>")
        return "".join(context.out)


def read_image(path: str, index: int) -> bytes:
    """
    读取归档内的图片成员。

    :param path: 文件路径
    :param index: 归档序号
    :return: 原始图片字节
    :raises NovelError: 序号不是图片或图片过大
    """
    with zipfile.ZipFile(path) as archive:
        if index not in _images(archive).values():
            raise NovelError("图片不存在")
        info = archive.infolist()[index]
        if info.file_size > 48 * 1024 * 1024:
            raise NovelError("单张图片超过 48 MB")
        return archive.read(info)
