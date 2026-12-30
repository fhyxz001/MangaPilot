"""115 阅读缓存：只接收服务端解析的存储条目，不接收用户指定的下载地址或路径。"""

import hashlib
import shutil
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from app.adapters.network.http import RequestUtils
from app.application.manga.reader import ReaderError, _image, read_book
from app.chain.storage import StorageChain
from app.schemas.file import FileItem

_cache: TemporaryDirectory | None = None
_lock = threading.RLock()
_LIMIT = 2 * 1024**3


def clear_cache() -> None:
    """断开授权时只清理本进程创建的私有临时目录。"""
    global _cache
    with _lock:
        if _cache is not None:
            _cache.cleanup()
            _cache = None


def _fetch(item: FileItem, target: Path, limit: int) -> None:
    """按块下载，不传递 API 凭据，核对文件大小后再发布。"""
    resolved = StorageChain().get_file_stream_url(item)
    if not resolved:
        raise ReaderError('115 未返回下载地址，请检查授权或稍后重试')
    url, headers = resolved
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username:
        raise ReaderError('115 下载地址无效')
    client = RequestUtils(headers={'User-Agent': headers['User-Agent'], 'Accept-Encoding': 'identity'}, verify=True, timeout=45)
    part = target.with_suffix('.part')
    try:
        with client.get_stream(url) as response:
            if response is None or response.status_code != 200:
                raise ReaderError('115 文件下载失败，请刷新目录后重试')
            with part.open('wb') as output:
                for chunk in response.iter_content(512 * 1024):
                    if output.tell() + len(chunk) > limit:
                        raise ReaderError('当前文件超过阅读缓存限制')
                    output.write(chunk)
                if not output.tell() or (item.size and output.tell() != item.size):
                    raise ReaderError('文件下载不完整，请重新打开')
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
        client.close()


def read_cloud(scope: str, item: FileItem, page: int | None, *, picture: bool = False) -> tuple[int, bytes, str]:
    """按卷缓存归档，图片文件夹按单图缓存；遵循最近使用顺序淘汰旧文件。"""
    global _cache
    limit = 48 * 1024**2 if picture else _LIMIT
    if not item.size or not 0 < item.size <= limit:
        raise ReaderError('单张图片需在 48 MiB 以内，单卷需在 2 GiB 以内，且文件不能为空')
    key = hashlib.sha256(f'{scope}:{item.fileid}:{item.modify_time}:{item.size}'.encode()).hexdigest()
    with _lock:
        if _cache is None:
            _cache = TemporaryDirectory(prefix='mangapilot-115-')
        root = Path(_cache.name)
        target = root / (key + Path(item.name or '').suffix.lower())
        if not target.exists():
            files = sorted(root.iterdir(), key=lambda path: path.stat().st_atime_ns)
            used = sum(path.stat().st_size for path in files)
            for old in files:
                if used + item.size <= _LIMIT and shutil.disk_usage(root).free >= item.size + 128 * 1024**2:
                    break
                used -= old.stat().st_size
                old.unlink()
            if shutil.disk_usage(root).free < item.size + 128 * 1024**2:
                raise ReaderError('服务器临时目录空间不足')
            _fetch(item, target, limit)
        if picture:
            data, mime = _image(target.read_bytes())
            return 1, data, mime
        return read_book(str(target), page)[:3]
