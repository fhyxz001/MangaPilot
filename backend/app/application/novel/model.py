"""
轻小说解析结果的只读模型，EPUB 与 TXT 共用。
"""

from dataclasses import dataclass


class NovelError(ValueError):
    """
    可直接展示的轻小说解析错误，不包含本地文件路径。
    """


@dataclass(frozen=True, slots=True)
class Metadata:
    """
    从文件内读取的书目信息，缺失的字段保持为空，由文件名和目录补齐。

    :param title: 书名
    :param authors: 作者
    :param series: 系列名
    :param volume: 系列内的卷号
    :param description: 去除标记后的简介
    :param publisher: 出版社或文库
    :param language: 语言代码
    :param tags: 主题标签
    """

    title: str = ""
    authors: tuple[str, ...] = ()
    series: str = ""
    volume: float | None = None
    description: str = ""
    publisher: str = ""
    language: str = ""
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Chapter:
    """
    阅读器一次加载的正文单位。

    :param title: 章节标题
    :param size: 正文字数，用于换算全书进度
    :param parts: EPUB 为文档成员名称，TXT 为起止行号
    """

    title: str
    size: int
    parts: tuple[str, ...] | tuple[int, int]


@dataclass(frozen=True, slots=True)
class TocEntry:
    """
    目录条目，同一章节内可以有多个小节。

    :param title: 展示标题
    :param chapter: 从一开始的章节序号
    :param anchor: 章节内的元素标识，为空时指向章首
    :param level: 从零开始的层级
    """

    title: str
    chapter: int
    anchor: str = ""
    level: int = 0


@dataclass(frozen=True, slots=True)
class Novel:
    """
    单个文件的完整结构，不含正文。

    :param metadata: 书目信息
    :param chapters: 按阅读顺序排列的章节
    :param toc: 目录
    :param cover: 封面在归档中的成员序号，没有封面时为 None
    """

    metadata: Metadata
    chapters: tuple[Chapter, ...]
    toc: tuple[TocEntry, ...]
    cover: int | None = None
