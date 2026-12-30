"""漫画上传归档后移除本地源文件；从 115 取回时仅复制，保留云端原件。"""

from __future__ import annotations

import hashlib
import re
import shutil
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select

from app.adapters.network.http import RequestUtils
from app.application.manga.parser import IMAGE_EXTENSIONS
from app.application.manga.progress import checkpoint
from app.application.manga.scanner import index_paths, run_shelf_scan
from app.application.manga.settings import MangaSettings, load_manga_settings
from app.application.storage import StorageHelper
from app.chain.storage import StorageChain
from app.db.adapters.manga import duplicate_keys, recompute_duplicates
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.runtime.log import logger
from app.schemas.exception import StorageOperationUncertainError
from app.schemas.file import FileItem

ARCHIVED_AVAILABILITY = "archived_115"
DEFAULT_ARCHIVE_DIR = "/漫画归档"


def _cloud_id(value: str) -> int:
    """与云书架接口保持一致的 52 位文件标识。"""
    return int(hashlib.sha256(value.encode()).hexdigest()[:13], 16) or 1


def _safe_name(value: str | None, fallback: str) -> str:
    """清理远端与本地共用的目录/文件名，避免路径穿越和非法字符。"""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", str(value or "").strip()).strip(" .")
    name = name[:180].rstrip(" .")
    return name or fallback


def _u115_reference() -> str:
    """取得已授权的 115 存储实例引用。"""
    storage = StorageHelper().get_storage("u115")
    if not storage or storage.type != "u115" or not (storage.config or {}).get("refresh_token"):
        raise ValueError("请先授权 115 网盘")
    return storage.id or "u115"


def _library_roots(settings: MangaSettings) -> list[Path]:
    """返回已配置且存在的本地书架根目录。"""
    return [Path(raw).expanduser().resolve() for raw in settings.library_dirs if str(raw).strip()]


def _root_for(path: Path, settings: MangaSettings) -> Path:
    """找到路径所属的书架根目录，供增量索引使用。"""
    resolved = path.expanduser().resolve()
    for root in _library_roots(settings):
        if resolved == root or resolved.is_relative_to(root):
            return root
    raise ValueError("路径不在已配置的本地漫画书架目录内")


def _assert_inside_library(path: Path, settings: MangaSettings) -> Path:
    """拒绝移动或删除书架目录之外的文件。"""
    resolved = path.expanduser().resolve()
    if not any(resolved == root or resolved.is_relative_to(root) for root in _library_roots(settings)):
        raise ValueError("漫画文件不在已配置的书架目录内")
    return resolved


def _restore_root(settings: MangaSettings, target_dir: str | None) -> Path:
    """解析 115 取回本地目录，必须落在已配置的书架目录内。"""
    raw = (
        target_dir
        or settings.u115_restore_dir
        or settings.ingest_library_dir
        or (settings.library_dirs[0] if settings.library_dirs else "")
    ).strip()
    if not raw:
        raise ValueError("请先配置本地漫画书架目录")
    root = Path(raw).expanduser().resolve()
    roots = _library_roots(settings)
    if roots and not any(root == item or root.is_relative_to(item) for item in roots):
        raise ValueError("115 取回目录必须位于本地漫画书架目录内")
    root.mkdir(parents=True, exist_ok=True)
    return root


def _archive_root(chain: StorageChain, reference: str, settings: MangaSettings, target_dir: str | None) -> FileItem:
    """解析或创建 115 归档根目录。"""
    raw = (target_dir or settings.u115_archive_dir or DEFAULT_ARCHIVE_DIR).strip()
    if not raw:
        raw = DEFAULT_ARCHIVE_DIR
    if not raw.startswith("/"):
        raw = "/" + raw
    path = Path(raw)
    if ".." in path.parts:
        raise ValueError("115 归档目录无效")
    folder = chain.get_folder(reference, path)
    if not folder or not folder.fileid:
        raise ValueError("无法访问或创建 115 归档目录")
    return folder


def _ensure_remote_dir(chain: StorageChain, reference: str, parent: FileItem, name: str) -> FileItem:
    """在 115 目录下查找或创建子目录。"""
    safe = _safe_name(name, "未命名")
    if not parent.path:
        raise ValueError("115 父目录缺少路径")
    existing = chain.get_file_item_strict(reference, Path(parent.path) / safe)
    if existing:
        if existing.type != "dir":
            raise ValueError(f"115 目标已存在同名文件：{safe}")
        return existing
    created = chain.create_folder(parent, safe)
    if not created or not created.fileid:
        raise ValueError(f"无法创建 115 目录：{safe}")
    return created


def _upload_file(chain: StorageChain, reference: str, target_dir: FileItem, local_path: Path) -> FileItem:
    """上传单个本地文件，并核对目标身份和大小。"""
    if not target_dir.path:
        raise ValueError("115 目标目录缺少路径")
    size = local_path.stat().st_size
    safe_name = _safe_name(local_path.name, "未命名")
    target_path = Path(target_dir.path) / safe_name
    existing = chain.get_file_item_strict(reference, target_path)
    if existing:
        if existing.type == "file" and existing.size == size:
            return existing
        raise ValueError(f"115 目标已存在同名文件：{safe_name}")
    try:
        uploaded = chain.upload_file(target_dir, local_path, safe_name)
    except StorageOperationUncertainError as exc:
        raise ValueError(f"{local_path.name} 上传结果无法确认，已保留本地文件：{exc}") from exc
    if not uploaded:
        raise ValueError(f"{local_path.name} 上传失败")
    if uploaded.size is not None and uploaded.size != size:
        raise ValueError(f"{local_path.name} 上传后大小不一致")
    return uploaded


def _upload_path(chain: StorageChain, reference: str, target_dir: FileItem, source: Path) -> None:
    """递归上传文件或图片目录，保持目录结构。"""
    if source.is_file():
        _upload_file(chain, reference, target_dir, source)
        return
    folder = _ensure_remote_dir(chain, reference, target_dir, source.name)
    for child in sorted(source.iterdir(), key=lambda item: item.name.lower()):
        if child.is_dir():
            _upload_path(chain, reference, folder, child)
        elif child.is_file():
            _upload_file(chain, reference, folder, child)


def _remove_local(path: Path) -> None:
    """在远端上传确认完成后删除本地源。"""
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def _cleanup_empty_parents(path: Path, roots: list[Path]) -> None:
    """向上清理因迁移产生的空目录，止于书架根目录。"""
    root = next((item for item in roots if path == item or path.is_relative_to(item)), None)
    if root is None:
        return
    parent = path.parent
    while parent != root and parent.is_relative_to(root):
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def _mark_archived(item_id: int) -> None:
    """将成功迁移的本地条目标记为已归档，保留系列元数据。"""
    with SessionFactory() as db:
        item = db.get(MangaItem, item_id)
        if not item:
            return
        changed = {duplicate_keys(item)}
        item.missing = True
        item.availability = ARCHIVED_AVAILABILITY
        item.missing_scans = 2
        item.removed_at = None
        item.review_reason = "已归档到 115"
        item.updated_at = time.time()
        if item.series_id:
            series = db.get(MangaSeries, item.series_id)
            if series:
                series.updated_at = time.time()
        db.flush()
        recompute_duplicates(db, changed)
        db.commit()


def _upload_items(payload: dict[str, Any], settings: MangaSettings) -> dict[str, Any]:
    """执行本地漫画到 115 归档目录的迁移。"""
    series_id = payload.get("series_id")
    item_ids = [int(value) for value in (payload.get("item_ids") or [])]
    with SessionFactory() as db:
        if item_ids:
            rows = list(db.scalars(select(MangaItem).where(MangaItem.id.in_(item_ids), MangaItem.removed_at.is_(None))))
        elif series_id is not None:
            rows = list(
                db.scalars(
                    select(MangaItem).where(
                        MangaItem.series_id == int(series_id),
                        MangaItem.removed_at.is_(None),
                        MangaItem.missing.is_(False),
                    )
                )
            )
        else:
            raise ValueError("请选择要归档的漫画")
        rows = [row for row in rows if not row.missing and not row.is_corrupt and row.availability == "available"]
        if not rows:
            raise ValueError("没有可归档的本地漫画文件")
        titles: dict[int | None, str] = {}
        for current_series_id in {row.series_id for row in rows}:
            series = db.get(MangaSeries, current_series_id) if current_series_id else None
            raw_title = (series.title_zh or series.title) if series else f"series-{current_series_id or 0}"
            titles[current_series_id] = _safe_name(raw_title, f"series-{current_series_id or 0}")

    reference = _u115_reference()
    chain = StorageChain()
    archive_root = _archive_root(chain, reference, settings, payload.get("target_dir"))
    failures: list[dict[str, str]] = []
    processed = 0
    for index, row in enumerate(rows):
        checkpoint(stage="uploading", processed=index, total=len(rows), current_title=row.file_name)
        source = Path(row.file_path)
        try:
            _assert_inside_library(source, settings)
            if not source.exists():
                raise ValueError("本地文件不存在")
            series_folder = _ensure_remote_dir(chain, reference, archive_root, titles.get(row.series_id, "未分类"))
            _upload_path(chain, reference, series_folder, source)
            _remove_local(source)
            _cleanup_empty_parents(source, _library_roots(settings))
            _mark_archived(row.id)
            processed += 1
        except Exception as exc:
            logger.warning(f"【115 归档】{row.file_path} 迁移失败：{exc}")
            failures.append({"path": row.file_path, "error": str(exc)})
    checkpoint(stage="finished", processed=processed, total=len(rows), current_title="")
    message = f"已归档 {processed} 个条目到 115"
    if failures:
        message += f"，{len(failures)} 个失败"
    return {
        "direction": "upload",
        "processed": processed,
        "total": len(rows),
        "archived": processed,
        "failed": len(failures),
        "failures": failures,
        "message": message,
    }


def _download_file(chain: StorageChain, item: FileItem, target: Path) -> bool:
    """下载 115 文件到本地，校验大小后原子替换目标。"""
    if not item.name:
        raise ValueError("115 文件缺少名称")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if item.size and target.is_file() and target.stat().st_size == item.size:
            return False
        raise ValueError(f"本地目标已存在同名文件且大小不一致：{target.name}")
    resolved = chain.get_file_stream_url(item)
    if not resolved:
        raise ValueError(f"115 未返回下载地址：{item.name}")
    url, headers = resolved
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
        raise ValueError("115 下载地址无效")
    part = target.with_name(target.name + ".part")
    client = RequestUtils(
        headers={"User-Agent": headers.get("User-Agent", "Mozilla/5.0"), "Accept-Encoding": "identity"},
        verify=True,
        timeout=45,
    )
    try:
        with client.get_stream(url) as response:
            if response is None or response.status_code != 200:
                raise ValueError(f"115 文件下载失败：{item.name}")
            total = 0
            with part.open("wb") as output:
                for chunk in response.iter_content(512 * 1024):
                    output.write(chunk)
                    total += len(chunk)
            if not total or (item.size and total != item.size):
                raise ValueError(f"115 文件下载不完整：{item.name}")
        part.replace(target)
        return True
    finally:
        part.unlink(missing_ok=True)
        client.close()


def _list_children(chain: StorageChain, item: FileItem) -> list[FileItem]:
    """严格读取 115 目录直接子项。"""
    if not item.fileid:
        raise ValueError("115 目录缺少编号")
    if not item.path:
        item = item.model_copy(update={"path": f"/{item.fileid}/"})
    try:
        return chain.list_files_strict(item)
    except Exception as exc:
        raise ValueError(f"读取 115 目录失败：{item.name or item.fileid}") from exc


def _restore_folder(
    chain: StorageChain,
    folder: FileItem,
    local_dir: Path,
    downloaded: list[Path],
) -> None:
    """
    递归复制 115 文件夹，保留云端文件与目录结构。

    :param chain: 读取云端目录和文件的存储链
    :param folder: 当前云端目录
    :param local_dir: 对应的本地目录
    :param downloaded: 各层共享的已取回文件路径列表
    """
    local_dir.mkdir(parents=True, exist_ok=True)
    for child in sorted(_list_children(chain, folder), key=lambda item: item.name or ""):
        if not child.name:
            continue
        checkpoint(stage="downloading", processed=len(downloaded), current_title=child.name)
        if child.type == "dir":
            subdir = local_dir / _safe_name(child.name, child.fileid or "folder")
            _restore_folder(chain, child, subdir, downloaded)
        elif child.type == "file":
            target = local_dir / _safe_name(child.name, child.fileid or "file")
            _download_file(chain, child, target)
            downloaded.append(target)


def _find_cloud_book(chain: StorageChain, reference: str, cid: str, item_id: int) -> FileItem:
    """按云书架对外的 52 位标识解析 115 文件项。"""
    folder = FileItem(storage=reference, fileid=cid, path=f"/{cid}/", type="dir")
    for child in _list_children(chain, folder):
        if child.type == "file" and child.fileid and _cloud_id("file:" + child.fileid) == item_id:
            return child
    raise ValueError("115 漫画不存在或已移动")


def _download_items(payload: dict[str, Any], settings: MangaSettings) -> dict[str, Any]:
    """
    将 115 漫画或目录复制到本地书架，不删除云端原件。

    :param payload: 取回任务参数
    :param settings: 漫画书架配置
    :return: 取回统计及本地索引或扫描失败记录
    """
    reference = _u115_reference()
    chain = StorageChain()
    restore_root = _restore_root(settings, payload.get("target_dir"))
    cid = str(payload.get("cid") or "").strip()
    if not cid.isdecimal() or len(cid) > 24:
        raise ValueError("无效的 115 目录编号")
    failures: list[dict[str, str]] = []
    downloaded: list[Path] = []
    item_id = payload.get("item_id")
    pictures_only = item_id is not None and int(item_id) == _cloud_id('dir:' + cid)
    if item_id is not None and not pictures_only:
        book = _find_cloud_book(chain, reference, cid, int(item_id))
        target = restore_root / _safe_name(book.name, f"book-{item_id}")
        checkpoint(stage="downloading", processed=0, current_title=book.name or "")
        _download_file(chain, book, target)
        downloaded.append(target)
        try:
            index_paths({target: _root_for(target, settings)}, force=False)
        except Exception as exc:
            failures.append({"path": str(target), "error": f"本地索引失败：{exc}"})
        checkpoint(stage="finished", processed=len(downloaded), total=len(downloaded), current_title="")
        message = f"已取回 {len(downloaded)} 个文件到本地"
        if failures:
            message += f"，{len(failures)} 个步骤失败"
        return {
            "direction": "download",
            "processed": len(downloaded),
            "total": len(downloaded),
            "downloaded": len(downloaded),
            "failed": len(failures),
            "failures": failures,
            "message": message,
        }

    name = str(payload.get("name") or f"115-{cid}").strip()
    folder = FileItem(storage=reference, fileid=cid, path=f"/{cid}/", type="dir", name=name)
    target_dir = restore_root / _safe_name(name, f"115-{cid}")
    if pictures_only:
        # 云书架的“本目录图片”是虚拟卷，只复制当前层的图片，不展开子目录。
        target_dir = restore_root / f'115-{cid}'
        for child in _list_children(chain, folder):
            if child.type != 'file' or not child.name or Path(child.name).suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            checkpoint(stage='downloading', processed=len(downloaded), current_title=child.name)
            target = target_dir / _safe_name(child.name, child.fileid or 'image')
            _download_file(chain, child, target)
            downloaded.append(target)
        if not downloaded:
            raise ValueError('当前 115 目录中已无图片')
    else:
        _restore_folder(chain, folder, target_dir, downloaded)
    try:
        scan = run_shelf_scan(roots=[str(target_dir)])
        if scan.get("error"):
            failures.append({"path": str(target_dir), "error": f"本地扫描失败：{scan['error']}"})
    except Exception as exc:
        failures.append({"path": str(target_dir), "error": f"本地扫描失败：{exc}"})
    checkpoint(stage="finished", processed=len(downloaded), total=len(downloaded), current_title="")
    message = f"已取回 {len(downloaded)} 个文件到本地"
    if failures:
        message += f"，{len(failures)} 个步骤失败"
    return {
        "direction": "download",
        "processed": len(downloaded),
        "total": len(downloaded),
        "downloaded": len(downloaded),
        "failed": len(failures),
        "failures": failures,
        "message": message,
    }


def run_transfer(payload: dict[str, Any]) -> dict[str, Any]:
    """执行 115 归档或取回任务，供漫画任务队列调用。"""
    settings = load_manga_settings()
    direction = str(payload.get("direction") or "")
    if direction == "upload":
        return _upload_items(payload, settings)
    if direction == "download":
        return _download_items(payload, settings)
    raise ValueError("不支持的 115 迁移方向")
