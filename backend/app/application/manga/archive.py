"""
漫画归档/文件夹检查：格式识别、坏包检测、页数统计、快速指纹、封面抽取与转 CBZ。
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Optional

from PIL import Image

from app.application.manga.comicinfo import COMICINFO_FILENAME, build_comicinfo_xml
from app.application.manga.parser import (
    IMAGE_EXTENSIONS,
    MANGA_ARCHIVE_EXTENSIONS,
    ZIP_EXTENSIONS,
    natural_sort_key,
)
from app.application.manga.settings import get_cover_cache_dir
from app.runtime.log import logger

_COVER_MAX_SIZE = (480, 720)
_HASH_CHUNK_SIZE = 65536
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page(?!s)\b")
_COVER_NAME_RE = re.compile(r"^(?:cover|folder|poster|000?0)\.[^.]+$", re.I)


@dataclass(slots=True)
class ArchiveInspection:
    """单个漫画文件或图片文件夹的检查结果。"""

    file_format: str  # cbz / zip / rar / cbr / 7z / cb7 / pdf / epub / mobi / azw / azw3 / folder
    page_count: int = 0
    is_corrupt: bool = False
    corrupt_reason: Optional[str] = None
    content_hash: Optional[str] = None
    cover_filename: Optional[str] = None
    resolution: Optional[str] = None


def detect_format(path: Path) -> Optional[str]:
    """根据路径类型和扩展名返回漫画格式，非漫画返回 None。"""
    if path.is_dir():
        return "folder"
    ext = path.suffix.lower()
    return ext[1:] if ext in MANGA_ARCHIVE_EXTENSIONS else None


def _is_image_name(name: str) -> bool:
    """判断文件名是否为受支持的漫画图片（排除 macOS 元数据）。"""
    lower = name.lower()
    if "__macosx" in lower or Path(name).name.startswith("._"):
        return False
    return Path(name).suffix.lower() in IMAGE_EXTENSIONS


def list_folder_images(folder: Path, *, recursive: bool = False) -> list[Path]:
    """列出文件夹内自然排序后的有效图片路径。"""
    entries = folder.rglob("*") if recursive else folder.iterdir()
    images = [p for p in entries if not p.is_symlink() and p.is_file() and _is_image_name(p.name)]
    images.sort(key=lambda p: natural_sort_key(p.relative_to(folder) if recursive else p.name))
    return images


def is_manga_image_folder(folder: Path, *, min_images: int = 1) -> bool:
    """判断目录本身是否为图片漫画文件夹（排除仅含单个 cover.jpg 的系列根目录）。"""
    images = list_folder_images(folder, recursive=False)
    if len(images) >= max(min_images, 2):
        return True
    if len(images) == 1 and min_images <= 1:
        # 若同级存在压缩包或子目录，单个 cover.jpg 视作系列封面而非单页漫画
        try:
            has_other_content = any(
                (p.is_dir() and not p.name.startswith("."))
                or (p.is_file() and p.suffix.lower() in MANGA_ARCHIVE_EXTENSIONS)
                for p in folder.iterdir()
            )
        except OSError:
            has_other_content = False
        if has_other_content and _COVER_NAME_RE.match(images[0].name):
            return False
        return True
    return False


def compute_fast_hash(path: Path) -> Optional[str]:
    """
    计算 NAS 友好的快速指纹（避免读取整本数百 MB 压缩包）。
    - 文件：sha256(size + 前 64KB + 中 64KB + 尾 64KB)
    - 文件夹：sha256(排序后的相对文件名与大小)
    """
    hasher = hashlib.sha256()
    try:
        if path.is_dir():
            images = list_folder_images(path, recursive=True)
            for img in images:
                rel = img.relative_to(path).as_posix()
                st = img.stat()
                hasher.update(f"{rel}:{st.st_size}\n".encode("utf-8", errors="ignore"))
            return hasher.hexdigest()[:32]
        size = path.stat().st_size
        hasher.update(f"size:{size}|".encode("ascii"))
        with path.open("rb") as fh:
            if size <= _HASH_CHUNK_SIZE * 3:
                hasher.update(fh.read())
            else:
                hasher.update(fh.read(_HASH_CHUNK_SIZE))
                fh.seek(size // 2 - _HASH_CHUNK_SIZE // 2)
                hasher.update(fh.read(_HASH_CHUNK_SIZE))
                fh.seek(max(0, size - _HASH_CHUNK_SIZE))
                hasher.update(fh.read(_HASH_CHUNK_SIZE))
        return hasher.hexdigest()[:32]
    except OSError:
        return None


def _pick_cover_entry(names: list[str]) -> Optional[str]:
    """优先挑选 cover.*，否则返回自然排序第一张图片。"""
    images = [n for n in names if _is_image_name(n)]
    if not images:
        return None
    for name in images:
        if _COVER_NAME_RE.match(Path(name).name):
            return name
    images.sort(key=natural_sort_key)
    return images[0]


_RAW_COVER_FALLBACK_EXTS = frozenset({".avif", ".heif", ".heic"})


def _save_cover_bytes(raw_bytes: bytes, source_key: str, *, ext: str = ".jpg") -> Optional[str]:
    """将图片字节缩放并保存为封面 JPEG 缩略图，返回缓存文件名；拒绝损坏的标准图片字节。"""
    filename = f"{hashlib.sha1(source_key.encode('utf-8', errors='ignore')).hexdigest()}.jpg"
    dest = get_cover_cache_dir() / filename
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            elif img.mode == "L":
                img = img.convert("RGB")
            img.thumbnail(_COVER_MAX_SIZE, Image.Resampling.LANCZOS)
            img.save(dest, format="JPEG", quality=85, optimize=True)
        return filename
    except Exception:
        # 仅在 Pillow 可能缺乏解码器的扩展名（如 AVIF/HEIF）上允许原字节兜底，避免把损坏字节落盘为伪 JPEG
        if raw_bytes and ext.lower() in _RAW_COVER_FALLBACK_EXTS:
            try:
                dest.write_bytes(raw_bytes)
                return filename
            except OSError:
                pass
    return None


def can_render_pdf() -> bool:
    """判断当前环境是否具备渲染 PDF 封面的能力（PyMuPDF 或 pdftoppm）。"""
    try:
        import_module("fitz")
        return True
    except ImportError:
        return _which_any("pdftoppm") is not None


def _which_any(*commands: str) -> Optional[str]:
    """按顺序查找第一个可用的系统 CLI 工具。"""
    for cmd in commands:
        found = shutil.which(cmd)
        if found:
            return found
    return None


def _run_rar_list(path: Path) -> tuple[Optional[list[str]], Optional[str]]:
    """调用系统 CLI 列出 rar/cbr 内容；无可用工具时返回 (None, None)。"""
    lsar = _which_any("lsar")
    if lsar:
        proc = subprocess.run([lsar, str(path)], capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            return [], (proc.stderr or proc.stdout or "lsar 解包检测失败").strip()[:300]
        lines = [ln.strip() for ln in proc.stdout.splitlines()[1:] if ln.strip()]
        return lines, None

    seven = _which_any("7z", "7zz")
    if seven:
        proc = subprocess.run([seven, "l", "-slt", str(path)], capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            return [], (proc.stderr or proc.stdout or "7z 检测失败").strip()[:300]
        paths = [
            ln.split("=", 1)[1].strip()
            for ln in proc.stdout.splitlines()
            if ln.startswith("Path = ")
        ]
        # 第一条 Path = 为归档自身路径
        return paths[1:] if len(paths) > 1 else [], None

    bsdtar = _which_any("bsdtar")
    if bsdtar:
        proc = subprocess.run([bsdtar, "-tf", str(path)], capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            return [], (proc.stderr or proc.stdout or "bsdtar 检测失败").strip()[:300]
        return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()], None

    return None, None


def _extract_archive_with_cli(archive: Path, dest_dir: Path) -> tuple[bool, str]:
    """使用 unar / 7z / bsdtar / unzip 解压归档到目标目录。"""
    ext = archive.suffix.lower()
    if ext in ZIP_EXTENSIONS:
        try:
            with zipfile.ZipFile(archive, "r") as zf:
                # 防止 Zip Slip 路径穿越
                dest_resolved = dest_dir.resolve()
                for member in zf.infolist():
                    target = (dest_dir / member.filename).resolve()
                    if not target.is_relative_to(dest_resolved):
                        continue
                    zf.extract(member, dest_dir)
            return True, "ok"
        except Exception as error:
            return False, f"解压 zip/cbz 失败：{error}"

    unar = _which_any("unar")
    if unar:
        proc = subprocess.run(
            [unar, "-force-overwrite", "-no-directory", "-output-directory", str(dest_dir), str(archive)],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if proc.returncode == 0:
            return True, "ok"
        return False, (proc.stderr or proc.stdout or "unar 解压失败").strip()[:300]

    seven = _which_any("7z", "7zz")
    if seven:
        proc = subprocess.run(
            [seven, "x", "-y", f"-o{dest_dir}", str(archive)],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if proc.returncode == 0:
            return True, "ok"
        return False, (proc.stderr or proc.stdout or "7z 解压失败").strip()[:300]

    bsdtar = _which_any("bsdtar")
    if bsdtar:
        proc = subprocess.run(
            [bsdtar, "-xf", str(archive), "-C", str(dest_dir)],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if proc.returncode == 0:
            return True, "ok"
        return False, (proc.stderr or proc.stdout or "bsdtar 解压失败").strip()[:300]

    return False, "系统未安装 unar / 7z / bsdtar，无法解压 rar/cbr/7z/cb7"


def _extract_pdf_cover(pdf_path: Path, source_key: str) -> Optional[str]:
    """尝试用 PyMuPDF(fitz) 或 pdftoppm 渲染 PDF 第一页作为封面。"""
    try:
        fitz = import_module("fitz")

        with fitz.open(str(pdf_path)) as doc:
            if len(doc) == 0:
                return None
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(1.2, 1.2))
            return _save_cover_bytes(pix.tobytes("jpeg"), source_key)
    except Exception:
        pass

    pdftoppm = _which_any("pdftoppm")
    if pdftoppm:
        with tempfile.TemporaryDirectory(prefix="mangapdf_") as tmp:
            prefix = str(Path(tmp) / "cover")
            try:
                proc = subprocess.run(
                    [pdftoppm, "-jpeg", "-f", "1", "-l", "1", "-singlefile", str(pdf_path), prefix],
                    capture_output=True,
                    timeout=30,
                )
                out = Path(f"{prefix}.jpg")
                if proc.returncode == 0 and out.is_file():
                    return _save_cover_bytes(out.read_bytes(), source_key)
            except Exception:
                pass
    # 兜底查找同目录同名封面
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        side = pdf_path.with_suffix(ext)
        if side.is_file():
            return _save_cover_bytes(side.read_bytes(), source_key)
    return None


def _count_pdf_pages(pdf_path: Path) -> tuple[int, Optional[str]]:
    """检查 PDF 头尾合法性并统计页数。"""
    try:
        size = pdf_path.stat().st_size
        if size < 32:
            return 0, "PDF 文件过小或为空"
        with pdf_path.open("rb") as fh:
            head = fh.read(16)
            if not head.startswith(b"%PDF-"):
                return 0, "缺少 %PDF- 文件头"
            fh.seek(max(0, size - 4096))
            tail = fh.read(4096)
            if b"%%EOF" not in tail:
                return 0, "缺少 %%EOF 结束标记（可能下载不完整）"
    except OSError as error:
        return 0, f"无法读取 PDF：{error}"

    try:
        fitz = import_module("fitz")

        with fitz.open(str(pdf_path)) as doc:
            return len(doc), None
    except Exception:
        pass

    pdfinfo = _which_any("pdfinfo")
    if pdfinfo:
        result = subprocess.run([pdfinfo, str(pdf_path)], capture_output=True, timeout=30)
        match = re.search(rb"^Pages:\s+(\d+)", result.stdout, flags=re.MULTILINE)
        if result.returncode or not match:
            return 0, "PDF 结构或页数校验失败"
        return int(match.group(1)), None
    # 轻量正则计数（限制读取上限，避免超大 PDF 拖慢扫描）
    try:
        if size <= 64 * 1024 * 1024:
            content = pdf_path.read_bytes()
            return len(_PDF_PAGE_RE.findall(content)), None
    except OSError:
        pass
    return 0, None


def _inspect_paged(
    path: Path,
    fmt: str,
    content_hash: str,
    source_key: str,
    *,
    extract_cover: bool,
    verify_crc: bool,
) -> ArchiveInspection:
    """
    通过阅读器检查 7z、EPUB 与 MOBI 系列格式，页数和首页与实际阅读保持一致。

    :param path: 漫画文件路径
    :param fmt: 已识别的格式
    :param content_hash: 快速内容指纹
    :param source_key: 封面缓存键
    :param extract_cover: 是否生成封面缩略图
    :param verify_crc: 是否对 EPUB 执行完整 CRC 校验
    :return: 检查结果；无法读取时标记为损坏并附原因
    """
    # 阅读器依赖本模块的格式识别，延迟导入避免循环。
    from app.application.manga.reader import ReaderError, read_book

    def corrupt(reason: str, pages: int = 0) -> ArchiveInspection:
        """
        构造带原因的损坏结果。
        """
        return ArchiveInspection(file_format=fmt, page_count=pages, is_corrupt=True,
                                 corrupt_reason=reason[:300], content_hash=content_hash)

    try:
        total = read_book(str(path))[0]
        _, first, mime, _ = read_book(str(path), 1)
    except ReaderError as error:
        reason = str(error)
        return corrupt("归档内未找到任何图片" if "没有可阅读的图片" in reason else reason)
    if verify_crc and fmt == "epub":
        with zipfile.ZipFile(path) as archive:
            if bad := archive.testzip():
                return corrupt(f"CRC 校验失败：{bad}", total)
    return ArchiveInspection(
        file_format=fmt,
        page_count=total,
        content_hash=content_hash,
        cover_filename=_save_cover_bytes(first, source_key, ext=f".{mime.rsplit('/', 1)[-1]}") if extract_cover else None,
        resolution=image_resolution(io.BytesIO(first)),
    )


def inspect_manga(
    path: Path,
    *,
    extract_cover: bool = True,
    verify_crc: bool = False,
) -> ArchiveInspection:
    """检查漫画归档或文件夹：坏包检测、页数统计、内容指纹与封面抽取。"""
    fmt = detect_format(path)
    if fmt is None:
        return ArchiveInspection(file_format="unknown", is_corrupt=True, corrupt_reason="不支持的格式")

    content_hash = compute_fast_hash(path)
    if not content_hash:
        raise OSError(f"无法读取文件指纹：{path}")
    source_key = f"{path.resolve()}:{content_hash}"

    if fmt in {"cbz", "zip"}:
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()
                images = [n for n in names if _is_image_name(n)]
                if not images:
                    return ArchiveInspection(
                        file_format=fmt,
                        page_count=0,
                        is_corrupt=True,
                        corrupt_reason="归档内未找到任何图片",
                        content_hash=content_hash,
                    )
                if verify_crc:
                    bad = zf.testzip()
                    if bad is not None:
                        return ArchiveInspection(
                            file_format=fmt,
                            page_count=len(images),
                            is_corrupt=True,
                            corrupt_reason=f"CRC 校验失败：{bad}",
                            content_hash=content_hash,
                        )
                cover_filename = None
                cover_entry = _pick_cover_entry(images)
                if cover_entry:
                    try:
                        first_bytes = zf.read(cover_entry)
                        if not first_bytes:
                            return ArchiveInspection(
                                file_format=fmt,
                                page_count=len(images),
                                is_corrupt=True,
                                corrupt_reason=f"封面条目为空：{cover_entry}",
                                content_hash=content_hash,
                            )
                        if extract_cover:
                            cover_filename = _save_cover_bytes(
                                first_bytes, source_key, ext=Path(cover_entry).suffix.lower()
                            )
                    except (zipfile.BadZipFile, RuntimeError) as error:
                        return ArchiveInspection(
                            file_format=fmt,
                            page_count=len(images),
                            is_corrupt=True,
                            corrupt_reason=f"读取图片条目失败：{error}",
                            content_hash=content_hash,
                        )
                return ArchiveInspection(
                    file_format=fmt,
                    page_count=len(images),
                    content_hash=content_hash,
                    resolution=image_resolution(io.BytesIO(first_bytes)),
                    cover_filename=cover_filename,
                )
        except (zipfile.BadZipFile, EOFError) as error:
            return ArchiveInspection(
                file_format=fmt,
                is_corrupt=True,
                corrupt_reason=f"Zip/CBZ 损坏：{error}",
                content_hash=content_hash,
            )

    if fmt in {"rar", "cbr"}:
        try:
            with path.open("rb") as fh:
                magic = fh.read(8)
            if not magic.startswith(b"Rar!"):
                return ArchiveInspection(
                    file_format=fmt,
                    is_corrupt=True,
                    corrupt_reason="缺少 Rar! 文件头（可能伪造扩展名或损坏）",
                    content_hash=content_hash,
                )
        except OSError as error:
            return ArchiveInspection(
                file_format=fmt,
                is_corrupt=True,
                corrupt_reason=f"无法读取 RAR：{error}",
                content_hash=content_hash,
            )

        names, err = _run_rar_list(path)
        if err:
            return ArchiveInspection(
                file_format=fmt,
                is_corrupt=True,
                corrupt_reason=f"RAR 损坏：{err}",
                content_hash=content_hash,
            )
        page_count = len([n for n in (names or []) if _is_image_name(n)])
        cover_filename = None
        if names is not None and page_count == 0:
            return ArchiveInspection(
                file_format=fmt,
                is_corrupt=True,
                corrupt_reason="RAR 归档内未找到任何图片",
                content_hash=content_hash,
            )
        if extract_cover:
            with tempfile.TemporaryDirectory(prefix="mangarar_") as tmp:
                ok, _ = _extract_archive_with_cli(path, Path(tmp))
                if ok:
                    imgs = list_folder_images(Path(tmp), recursive=True)
                    if imgs:
                        page_count = page_count or len(imgs)
                        cover_filename = _save_cover_bytes(
                            imgs[0].read_bytes(), source_key, ext=imgs[0].suffix.lower()
                        )
        return ArchiveInspection(
            file_format=fmt,
            page_count=page_count,
            content_hash=content_hash,
            cover_filename=cover_filename,
        )

    if fmt == "pdf":
        page_count, err = _count_pdf_pages(path)
        if err:
            return ArchiveInspection(
                file_format=fmt,
                page_count=page_count,
                is_corrupt=True,
                corrupt_reason=err,
                content_hash=content_hash,
            )
        cover_filename = _extract_pdf_cover(path, source_key) if extract_cover else None
        return ArchiveInspection(
            file_format=fmt,
            page_count=page_count,
            content_hash=content_hash,
            cover_filename=cover_filename,
        )

    if fmt != "folder":
        return _inspect_paged(path, fmt, content_hash, source_key, extract_cover=extract_cover, verify_crc=verify_crc)

    # folder
    images = list_folder_images(path, recursive=False)
    if not images:
        return ArchiveInspection(
            file_format="folder",
            page_count=0,
            is_corrupt=True,
            corrupt_reason="图片文件夹为空",
            content_hash=content_hash,
        )
    cover_filename = None
    if extract_cover:
        cover_entry = next((p for p in images if _COVER_NAME_RE.match(p.name)), images[0])
        try:
            cover_filename = _save_cover_bytes(
                cover_entry.read_bytes(), source_key, ext=cover_entry.suffix.lower()
            )
        except OSError:
            pass
    return ArchiveInspection(
        file_format="folder",
        resolution=image_resolution(images[0]),
        page_count=len(images),
        content_hash=content_hash,
        cover_filename=cover_filename,
    )


def image_resolution(source: Path | io.BytesIO) -> Optional[str]:
    """
    读取首张图片尺寸用于版本对比，不解码整本漫画。
    """
    try:
        with Image.open(source) as image:
            return f"{image.width}×{image.height}"
    except (OSError, ValueError):
        return None


def compute_full_hash(path: Path) -> str:
    """
    完整读取文件或目录内所有文件，目录摘要同时包含相对路径；读取失败不能视作相同。
    """
    if not path.is_dir():
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    digest = hashlib.sha256()
    for directory, dirs, files in path.walk(on_error=_raise_read_error):
        dirs.sort()
        for name in sorted(files):
            child = directory / name
            if child.is_symlink():
                raise OSError(f"跳过包含符号链接的目录：{child}")
            digest.update(child.relative_to(path).as_posix().encode() + b"\0")
            digest.update(bytes.fromhex(compute_full_hash(child)))
    return digest.hexdigest()


def _raise_read_error(error: OSError) -> None:
    """
    目录不完整时阻止生成伪指纹。
    """
    raise error


def _page_signature(path: Path) -> list[bytes]:
    """
    逐页比较解压后的完整内容和阅读顺序，不因修改压缩方式、文件名或 XML 产生副本。
    """
    with zipfile.ZipFile(path) as book:
        pages = sorted((entry for entry in book.infolist() if _is_image_name(entry.filename)),
                       key=lambda entry: natural_sort_key(entry.filename))
        result = []
        for entry in pages:
            with book.open(entry) as stream:
                result.append(hashlib.file_digest(stream, "sha256").digest())
        return result


def publish_cbz(tmp_path: Path, dest: Path, pages: int, *, create_copy: bool = False) -> tuple[Path, bool]:
    """
    校验临时包并原子排他发布；不支持安全发布的文件系统宁可报错也不覆盖。
    """
    with zipfile.ZipFile(tmp_path) as book:
        if book.testzip() is not None or sum(_is_image_name(n) for n in book.namelist()) != pages:
            raise ValueError("CBZ 校验失败：CRC 或页数不一致")
    signature = None
    for index in range(1, 10001):
        target = dest if index == 1 else dest.with_stem(f"{dest.stem} ({index})")
        try:
            if os.name == "nt":
                # Windows rename 在目标存在时必定失败，POSIX rename 则会覆盖。
                os.rename(tmp_path, target)
            else:
                os.link(tmp_path, target)
            return target, False
        except FileExistsError:
            if create_copy or not target.is_file() or target.is_symlink():
                continue
            signature = signature or _page_signature(tmp_path)
            try:
                if signature == _page_signature(target):
                    return target, True
            except (zipfile.BadZipFile, RuntimeError, EOFError):
                continue
    raise FileExistsError("同名文件过多，请更换目标文件名")


def convert_to_cbz(
    source: Path,
    dest_cbz: Path,
    *,
    comicinfo: Optional[dict] = None,
    published: Optional[list[Path]] = None,
    create_copy: bool = False,
) -> tuple[bool, str, int]:
    """
    将 zip / rar / cbr / 7z / cb7 / pdf / epub / mobi / 图片文件夹转换为标准扁平 CBZ（原子写入）。
    返回 (success, message, page_count)。
    """
    fmt = detect_format(source)
    if fmt is None:
        return False, f"不支持转换的格式：{source.name}", 0

    if source.is_dir() and dest_cbz.resolve().is_relative_to(source.resolve()):
        return False, "转换目标不能位于源图片目录内", 0
    dest_cbz.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tocbz_", suffix=".cbz", dir=str(dest_cbz.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        with tempfile.TemporaryDirectory(prefix="mangaconv_") as tmp_dir:
            work_dir = Path(tmp_dir)
            images: list[Path] = []
            existing_comicinfo: Optional[bytes] = None

            if fmt == "folder":
                images = list_folder_images(source, recursive=True)
                ci_file = source / COMICINFO_FILENAME
                if ci_file.is_file():
                    existing_comicinfo = ci_file.read_bytes()
            elif fmt in {"cbz", "zip", "rar", "cbr", "7z", "cb7"}:
                ok, msg = _extract_archive_with_cli(source, work_dir)
                if not ok:
                    tmp_path.unlink(missing_ok=True)
                    return False, msg, 0
                images = list_folder_images(work_dir, recursive=True)
                for p in work_dir.rglob("*"):
                    if p.is_file() and p.name.lower() == COMICINFO_FILENAME.lower():
                        existing_comicinfo = p.read_bytes()
                        break
            elif fmt == "pdf":
                rendered = False
                try:
                    fitz = import_module("fitz")

                    with fitz.open(str(source)) as doc:
                        for idx, page in enumerate(doc, start=1):
                            pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0))
                            out = work_dir / f"{idx:04d}.jpg"
                            out.write_bytes(pix.tobytes("jpeg"))
                    rendered = True
                except Exception:
                    pass
                if not rendered:
                    pdftoppm = _which_any("pdftoppm")
                    if not pdftoppm:
                        tmp_path.unlink(missing_ok=True)
                        return False, "系统未安装 PyMuPDF 或 poppler-utils(pdftoppm)，无法将 PDF 转为 CBZ", 0
                    # 前一渲染器可能已部分写出，回退输出单独隔离，避免混入重复页面。
                    work_dir = work_dir / "poppler"
                    work_dir.mkdir()
                    proc = subprocess.run(
                        [pdftoppm, "-jpeg", "-r", "150", str(source), str(work_dir / "page")],
                        capture_output=True,
                        text=True,
                        timeout=600,
                    )
                    if proc.returncode != 0:
                        tmp_path.unlink(missing_ok=True)
                        return False, f"pdftoppm 转换 PDF 失败：{(proc.stderr or '')[:200]}", 0
                images = list_folder_images(work_dir, recursive=False)
                expected, error = _count_pdf_pages(source)
                if error or (expected and expected != len(images)):
                    raise ValueError(error or "PDF 转换前后页数不一致")
            else:
                # 电子书的图片顺序由目录决定，按阅读顺序逐页导出。
                from app.application.manga.reader import read_book

                for number in range(1, read_book(str(source))[0] + 1):
                    _, data, mime, _ = read_book(str(source), number)
                    (work_dir / f"{number:05d}.{mime.rsplit('/', 1)[-1]}").write_bytes(data)
                images = list_folder_images(work_dir, recursive=False)

            if not images:
                tmp_path.unlink(missing_ok=True)
                return False, "源内未发现可打包的漫画图片", 0

            if fmt in {"zip", "cbz"}:
                with zipfile.ZipFile(source) as original:
                    if sum(_is_image_name(n) for n in original.namelist()) != len(images):
                        raise ValueError("解压前后图片数量不一致")
            for image in images:
                with Image.open(image) as page:
                    page.verify()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_STORED) as zf:
                for idx, img in enumerate(images, start=1):
                    ext = img.suffix.lower() or ".jpg"
                    zf.write(img, arcname=f"{idx:04d}{ext}")
                if comicinfo is not None:
                    zi = zipfile.ZipInfo(COMICINFO_FILENAME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zf.writestr(zi, build_comicinfo_xml(comicinfo, original=existing_comicinfo))
                elif existing_comicinfo is not None:
                    zi = zipfile.ZipInfo(COMICINFO_FILENAME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zf.writestr(zi, existing_comicinfo)

        target, skipped = publish_cbz(tmp_path, dest_cbz, len(images), create_copy=create_copy)
        if published is not None:
            published.append(target)
        action = "内容相同，已跳过" if skipped else "已转换为 CBZ"
        return True, f"{action}：{target.name}（{len(images)} 页）", len(images)
    except Exception as error:
        logger.error(f"转换 CBZ 失败 {source}: {error}")
        tmp_path.unlink(missing_ok=True)
        return False, f"转换 CBZ 失败：{error}", 0
    finally:
        tmp_path.unlink(missing_ok=True)
