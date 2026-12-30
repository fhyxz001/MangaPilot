"""按需读取单页，只缓存目录，不把整卷解包到磁盘。"""

from __future__ import annotations

import io
import zlib
import shutil
import subprocess
import threading
import zipfile
from functools import lru_cache
from importlib import import_module
from pathlib import Path

from PIL import Image, ImageOps

from app.application.manga.archive import (
    _count_pdf_pages,
    _is_image_name,
    _run_rar_list,
    can_render_pdf,
    detect_format,
    list_folder_images,
)
from app.application.manga.parser import natural_sort_key

_MAX_BYTES = 48 * 1024 * 1024
_RENDER_LIMIT = threading.BoundedSemaphore(3)
_PDF_LOCK = threading.Lock()


class ReaderError(Exception):
    """可直接展示的阅读错误，不包含本地文件路径。"""


@lru_cache(maxsize=48)
def _catalog(path: Path, stamp: int, size: int) -> tuple[str, tuple[str | int, ...] | range]:
    """通过路径、修改时间和大小缓存自然排序的页索引。"""
    kind = detect_format(path)
    if kind == "folder":
        return kind, tuple(p.name for p in list_folder_images(path))
    if kind in ("zip", "cbz"):
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            pages = [i for i, info in enumerate(entries) if not info.is_dir() and _is_image_name(info.filename)]
            pages.sort(key=lambda i: natural_sort_key(entries[i].filename))
            return kind, tuple(pages)
    if kind in ("rar", "cbr"):
        names, error = _run_rar_list(path)
        if names is None or error:
            raise ReaderError("RAR 目录读取失败，请检查 unar 或 7z 及压缩包密码")
        return kind, tuple(sorted((n for n in names if _is_image_name(n)), key=natural_sort_key))
    if kind == "pdf":
        with _PDF_LOCK:
            if not can_render_pdf():
                raise ReaderError("PDF 阅读需要安装 Poppler 或 PyMuPDF")
            count, error = _count_pdf_pages(path)
        if error:
            raise ReaderError("PDF 目录读取失败，请检查文件是否加密或损坏")
        return kind, range(1, count + 1)
    raise ReaderError("暂不支持该漫画格式")


def _command(args: list[str]) -> bytes:
    """只接收指定页面的标准输出，限制解压体积及执行时间。"""
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(30, proc.kill)
        timer.start()
        try:
            assert proc.stdout is not None
            data = proc.stdout.read(_MAX_BYTES + 1)
            if len(data) > _MAX_BYTES:
                raise ReaderError("页面过大，请先优化图片")
            if proc.wait() or not data:
                raise ReaderError("页面解析失败，请检查解包工具或转换为 CBZ")
            return data
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def _rar(path: Path, member: str) -> bytes:
    """只将归档成员名称传给解包工具，不允许作为选项、通配符或外部列表。"""
    if (
        member.startswith(("-", "@", "/", "\\"))
        or any(c in member for c in "*?\r\n")
        or ".." in member.replace("\\", "/").split("/")
    ):
        raise ReaderError("压缩包内文件名异常，请转换为 CBZ")
    unar = shutil.which("unar")
    if unar:
        return _command([unar, "-q", "-o", "-", str(path), member])
    seven = shutil.which("7z") or shutil.which("7zz")
    if seven:
        return _command([seven, "x", "-so", "-spd", "--", str(path), member])
    raise ReaderError("RAR 阅读需要安装 unar 或 7z")


def _pdf(path: Path, page: int) -> bytes:
    """固定长边渲染 PDF，防止超大画布占满内存。"""
    tool = shutil.which("pdftoppm")
    if tool:
        return _command(
            [tool, "-jpeg", "-scale-to", "2400", "-singlefile", "-f", str(page), "-l", str(page), str(path)]
        )
    with _PDF_LOCK:
        fitz = import_module("fitz")
        with fitz.open(str(path)) as document:
            sheet = document[page - 1]
            scale = 2400 / max(1, sheet.rect.width, sheet.rect.height)
            return sheet.get_pixmap(matrix=fitz.Matrix(scale, scale)).tobytes("jpeg")


def _image(raw: bytes) -> tuple[bytes, str]:
    """核对真实图片类型，转换浏览器兼容性较差的 TIFF/BMP。"""
    if not raw or len(raw) > _MAX_BYTES:
        raise ReaderError("图片为空或超过 48 MB")
    with Image.open(io.BytesIO(raw)) as image:
        if image.width * image.height > 64000000:
            raise ReaderError("图片分辨率过高")
        if image.format in ("JPEG", "PNG", "GIF", "WEBP", "AVIF"):
            return raw, f"image/{image.format.lower()}"
        if image.format not in ("TIFF", "BMP"):
            raise ReaderError("不支持此页图片格式")
        output = io.BytesIO()
        ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=93)
        return output.getvalue(), "image/jpeg"


def read_book(filename: str, page: int | None = None) -> tuple[int, bytes, str, str]:
    """
    读取目录或单页，页号从 1 开始。仅接受库中已登记的路径。

    :param filename: 数据库条目路径。
    :param page: 为空时只返回目录信息。
    :return: 页数、页面内容、媒体类型、资源版本。
    """
    path = Path(filename).absolute()
    try:
        if path.is_symlink():
            raise ReaderError("请使用真实漫画文件路径")
        stat = path.stat()
        version = f"{stat.st_mtime_ns}-{stat.st_size}"
        with _RENDER_LIMIT:
            kind, entries = _catalog(path, stat.st_mtime_ns, stat.st_size)
            if not entries:
                raise ReaderError("此条目没有可阅读的图片")
            if page is None:
                return len(entries), b"", "", version
            if not 1 <= page <= len(entries):
                raise ReaderError("页码超出本卷范围")
            entry = entries[page - 1]
            if kind == "folder":
                child = path / str(entry)
                if child.is_symlink() or not child.is_file():
                    raise ReaderError("页面已移动，请刷新")
                with child.open("rb") as stream:
                    raw = stream.read(_MAX_BYTES + 1)
            elif kind in ("cbz", "zip"):
                with zipfile.ZipFile(path) as archive:
                    info = archive.infolist()[int(entry)]
                    if info.file_size > _MAX_BYTES:
                        raise ReaderError("单页超过 48 MB")
                    with archive.open(info) as stream:
                        raw = stream.read(_MAX_BYTES + 1)
            elif kind == "pdf":
                raw = _pdf(path, int(entry))
            else:
                raw = _rar(path, str(entry))
            data, mime = _image(raw)
            return len(entries), data, mime, version
    except (
        OSError,
        RuntimeError,
        ValueError,
        IndexError,
        zlib.error,
        zipfile.BadZipFile,
        subprocess.SubprocessError,
        Image.DecompressionBombError,
    ) as exc:
        raise ReaderError("读取失败，请检查文件是否存在、损坏或需要密码") from exc
