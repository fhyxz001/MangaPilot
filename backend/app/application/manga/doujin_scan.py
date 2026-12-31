"""同人志限定目录扫描。仅查看作者下的归档或单本目录中的直接图片。"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.application.manga.archive import _is_image_name
from app.application.manga.parser import MANGA_ARCHIVE_EXTENSIONS
from app.application.manga.reader import SEVEN_ZIP_EXTENSIONS, ReaderError, read_book

_EXTENSIONS = MANGA_ARCHIVE_EXTENSIONS | SEVEN_ZIP_EXTENSIONS
_IGNORED = {'@eadir', '#recycle', '__macosx'}
_REPORT_LIMIT = 200


@dataclass(slots=True)
class ScanReport:
    """
    记录完整跳过数与有限样本，避免大书库持续轮询巨型响应。

    :param root: 同人志挂载点，报告只暴露相对路径。
    :param skipped_count: 跳过的条目总数。
    :param skipped: 跳过路径及原因样本。
    """

    root: Path
    skipped_count: int = 0
    skipped: list[dict[str, str]] = field(default_factory=list)

    def skip(self, path: Path, reason: str) -> None:
        """
        记录未入库路径。

        :param path: 挂载点内的原始路径。
        :param reason: 可展示的跳过原因。
        """
        self.skipped_count += 1
        if len(self.skipped) < _REPORT_LIMIT:
            self.skipped.append({'path': path.relative_to(self.root).as_posix(), 'reason': reason})

    def entries(self, folder: Path) -> Iterator[Path]:
        """
        在进入每一层之前排除链接和系统目录。

        :param folder: 经检查的真实目录。
        :return: 安全的直接子项。
        """
        for child in folder.iterdir():
            if child.is_symlink() or child.is_junction():
                self.skip(child, '不跟随符号链接或目录联接')
            elif child.name.startswith('.') or child.name.lower() in _IGNORED:
                self.skip(child, '隐藏或系统条目')
            else:
                yield child


def _folder_info(path: Path, report: ScanReport) -> tuple[int, int]:
    """
    只合计直接图片，不能把嵌套的多本作品误拼进一本。

    :param path: 作品目录。
    :param report: 本次扫描报告。
    :return: 图片总大小和页数。
    """
    size = pages = 0
    for child in report.entries(path):
        if child.is_dir() or child.suffix.lower() in _EXTENSIONS:
            report.skip(child, '目录层级过深，请放到作者目录下')
        elif child.is_file() and _is_image_name(child.name):
            size += child.stat().st_size
            pages += 1
    return size, pages


def scan_works(report: ScanReport, known: Mapping[str, Any]) -> Iterator[tuple[str, int, int, int]]:
    """
    枚举两层书架；坏包保留在索引，目录无法读取时向上传递错误并停止发布。

    :param report: 指定挂载点并收集跳过原因。
    :param known: 现有索引的文件指纹。
    :return: 相对路径、字节数、纳秒时间戳及可读页数。
    """
    root = report.root
    if root.is_symlink() or root.is_junction() or not root.is_dir():
        raise OSError('同人志目录未挂载')
    for author in report.entries(root):
        if not author.is_dir():
            report.skip(author, '根目录散本，请放到作者目录下')
            continue
        for path in report.entries(author):
            name = path.relative_to(root).as_posix()
            stat = path.stat()
            if path.is_dir():
                size, pages = _folder_info(path, report)
                if not pages:
                    report.skip(path, '作品目录内没有直接可读的图片')
                    continue
            elif path.is_file() and path.suffix.lower() in _EXTENSIONS:
                size = stat.st_size
                old = known.get(name)
                if old and old['pages'] and (old['size'], old['stamp']) == (size, stat.st_mtime_ns):
                    pages = old['pages']
                else:
                    try:
                        pages = read_book(str(path))[0]
                    except ReaderError:
                        pages = 0
            else:
                report.skip(path, '不支持的文件格式，散图请放入作品目录')
                continue
            yield name, size, stat.st_mtime_ns, pages
