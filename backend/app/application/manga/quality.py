"""逐页质量检查、去压缩格式内容指纹与独立 WebP 漫画副本。"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps

from app.application.manga.archive import detect_format
from app.application.manga.reader import ReaderError, read_book

CHECK = Callable[[str], None]
HIDDEN = '.mangapilot-quality'
_MIB = 1024 * 1024


def identity(path: Path) -> list[int]:
    """路径必须为真实路径，返回可在持久化快照中比较的身份。"""
    if not path.is_absolute() or path.resolve(strict=True) != path or path.is_symlink():
        raise ValueError('链接、无效路径或目录已改变')
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_nlink]


def destination(root: Path, bucket: str) -> Path:
    """仅在已验证的根目录下构造自有隐藏目录，拒绝目录链接。"""
    path = root / HIDDEN / bucket
    if not root.is_dir() or path.resolve() != path:
        raise ValueError('存储目录已变更')
    path.mkdir(parents=True, exist_ok=True)
    if path.resolve(strict=True) != path:
        raise ValueError('输出目录不是实际路径')
    return path


def digest(path: Path, report: CHECK, other: Path | None = None) -> str:
    """限内存流式哈希；回收前同时逐字节核对保留副本。"""
    size = path.stat().st_size
    if not size or size > 32 * 1024 * _MIB:
        raise ValueError('文件为空或超过单文件 32 GiB 限额')
    ref = other.open('rb') if other else None
    try:
        h = hashlib.sha256()
        with path.open('rb') as source:
            while block := source.read(_MIB):
                report(f'核验 {source.tell() * 100 // size}%')
                if ref and ref.read(len(block)) != block:
                    raise ValueError('两份文件内容不再完全相同')
                h.update(block)
                if source.tell() % (16 * _MIB) == 0:
                    time.sleep(0.01)
        if ref and ref.read(1):
            raise ValueError('保留文件长度已变化')
        return h.hexdigest()
    finally:
        if ref:
            ref.close()


def _page(data: bytes, output: zipfile.ZipFile | None, number: int, quality: int) -> tuple[int, int, bytes]:
    """完整解码并按行块计算像素指纹，限制单页内存；动画不做静态优化。"""
    with Image.open(io.BytesIO(data)) as raw:
        if raw.width * raw.height > 24_000_000:
            raise ValueError('超过 2400 万像素限制')
        if getattr(raw, 'is_animated', False):
            raise ValueError('动态图片需单独核验')
        raw.load()
        ImageOps.exif_transpose(raw, in_place=True)
        width, height = raw.size
        fp = hashlib.sha256(f'{width}x{height}:'.encode())
        for y in range(0, height, 128):
            with raw.crop((0, y, width, min(y + 128, height))) as strip:
                fp.update(strip.convert('RGBA').tobytes())
        if output:
            buf = io.BytesIO()
            raw.save(buf, 'WEBP', quality=quality, method=3, icc_profile=raw.info.get('icc_profile') or b'')
            with Image.open(buf) as check:
                check.load()
                if check.size != raw.size:
                    raise ValueError('优化页尺寸校验失败')
            output.writestr(f'{number:05}.webp', buf.getvalue())
        return width, height, fp.digest()


def inspect_book(path: Path, report: CHECK, threshold: int, *, output: zipfile.ZipFile | None = None,
                 quality: int = 85) -> dict:
    """以阅读顺序检查每页，坏页和不完整的卷不参与内容分组。"""
    total = read_book(str(path))[0]
    if total > 5000:
        raise ValueError('超过单卷 5000 页限额')
    data = {'pages': total, 'bad': 0, 'repeat': 0, 'low': 0, 'examples': []}
    seen: dict[bytes, int] = {}
    content = hashlib.sha256()
    widths, heights = [], []
    started = time.monotonic()
    for n in range(1, total + 1):
        report(f'第 {n} / {total} 页')
        if time.monotonic() - started > 1800:
            raise ValueError('单卷处理超过 30 分钟')
        try:
            data_bytes = read_book(str(path), n)[1]
            w, h, fp = _page(data_bytes, output, n, quality)
            del data_bytes
        except (ReaderError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            if output:
                raise ValueError(f'第 {n} 页处理失败：{exc}') from exc
            data['bad'] += 1
            if len(data['examples']) < 12:
                data['examples'].append(f'第 {n} 页未通过：{exc}')
            continue
        widths.append(w)
        heights.append(h)
        content.update(fp)
        if fp in seen:
            data['repeat'] += 1
            if len(data['examples']) < 12:
                data['examples'].append(f'第 {n} 页与第 {seen[fp]} 页相同')
        else:
            seen[fp] = n
        if min(w, h) < threshold:
            data['low'] += 1
        if output and output.fp.tell() > 8 * 1024 * _MIB:
            raise ValueError('单卷输出超过 8 GiB')
        time.sleep(0.012)
    if widths:
        data['resolution'] = f'{sum(widths) // len(widths)} × {sum(heights) // len(heights)}'
        data['minimum'] = min(map(min, zip(widths, heights)))
    if not data['bad']:
        data['content'] = content.hexdigest()
    return data


def optimize(path: Path, root: Path, item_id: int, quality: int, report: CHECK) -> dict:
    """写入排他的独立 CBZ，校验完成后才对外发布，保留原文件。"""
    stamp = identity(path)
    directory = destination(root, 'optimized')
    name = f'{path.stem[:48]}-{item_id}-q{quality}-{uuid4().hex[:12]}'
    target = directory / f'{name}.cbz'
    temp = directory / f'{name}.part'

    def tick(text: str) -> None:
        """每页检查剩余空间，至少预留 512 MiB。"""
        report(text)
        if shutil.disk_usage(directory).free < 512 * _MIB:
            raise ValueError('剩余空间低于 512 MiB，已停止写入')

    tick('准备优化')
    with temp.open('xb') as stream:
        try:
            with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
                result = inspect_book(path, tick, 0, output=archive, quality=quality)
                if detect_format(path) in ('cbz', 'zip'):
                    with zipfile.ZipFile(path) as original:
                        for entry in original.infolist():
                            if entry.filename.lower() == 'comicinfo.xml' and entry.file_size < _MIB:
                                archive.writestr('ComicInfo.xml', original.read(entry))
                                break
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if identity(path) != stamp or directory.resolve() != directory:
                raise ValueError('源文件或目录已变更')
            size = temp.stat().st_size
            tick('发布独立副本')
            os.link(temp, target)
            return {'output': str(target), 'after': size, 'pages': result['pages']}
        finally:
            stream.close()
            temp.unlink(missing_ok=True)
