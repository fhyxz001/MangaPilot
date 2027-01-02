"""
下载与整理入库流水线：复用 qBittorrent 下载器骨架与存储配置，
下载完成后自动改名、解压嵌套包、转 CBZ、写入 ComicInfo.xml 并按「系列/卷」归位。
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Optional

from PIL import Image
from sqlalchemy import select

from app.application.manga.archive import (
    _extract_archive_with_cli,
    compute_full_hash,
    convert_to_cbz,
    detect_format,
    inspect_manga,
    is_manga_image_folder,
)
from app.application.manga.comicinfo import comicinfo_from_series_and_item, read_comicinfo, write_comicinfo
from app.application.manga.metadata import scrape_unmatched_series
from app.application.manga.parser import (
    IMAGE_EXTENSIONS,
    MANGA_ARCHIVE_EXTENSIONS,
    RAR_EXTENSIONS,
    ZIP_EXTENSIONS,
    parse_manga_path,
    render_template,
    sanitize_filename,
)
from app.application.manga.progress import TaskInterrupted, checkpoint
from app.application.manga.reader import read_book
from app.application.manga.scanner import discover_manga_entries, index_paths, recompute_duplicates
from app.application.manga.settings import MangaSettings, load_manga_settings
from app.db.models.manga import MangaIngestRecord, MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.runtime.log import logger
from app.schemas.types import TorrentQueryStatus

_ingest_lock = threading.Lock()
_ingest_state: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "current_name": "",
    "processed": 0,
    "completed": 0,
    "skipped": 0,
    "failed": 0,
    "error": None,
}


def get_ingest_status() -> dict[str, Any]:
    """
    读取当前批次进度副本。
    """
    with _ingest_lock:
        return dict(_ingest_state)


def _update_ingest_state(**kwargs: Any) -> None:
    """
    原子更新当前入库批次进度。
    """
    with _ingest_lock:
        _ingest_state.update(kwargs)


def _remap_path(raw_path: str, settings: MangaSettings) -> Path:
    """将下载器上报路径按前缀映射为本机/容器可访问路径。"""
    src = settings.downloader_path_prefix.rstrip("/\\")
    dst = settings.local_path_prefix.rstrip("/\\")
    if src and dst and (raw_path == src or raw_path.startswith((src + "/", src + "\\"))):
        rel = raw_path[len(src):].lstrip("/\\")
        return Path(dst) / rel
    return Path(raw_path)


def _get_qbittorrent_module() -> Any:
    """从现有宿主模块管理器复用 QbittorrentModule 实例（若已启用）。"""
    try:
        from app.runtime.extensions.module.manager import ModuleManager

        manager = ModuleManager.get_existing_instance()
        if manager is None:
            return None
        return manager.get_running_module("QbittorrentModule")
    except Exception as error:
        logger.debug(f"获取 QbittorrentModule 失败：{error}")
        return None


def list_completed_candidates() -> tuple[list[dict[str, Any]], Optional[str]]:
    """
    复用现有 qBittorrent 下载器骨架列出已完成种子及入库状态。
    返回 (items, warning_message)。
    """
    settings = load_manga_settings()
    qb = _get_qbittorrent_module()
    if qb is None:
        return [], "未检测到已启用的 qBittorrent 下载器模块，请先在设置中配置下载器，或使用下方「手动路径入库」。"

    try:
        torrents = qb.list_torrents(
            status=TorrentQueryStatus.COMPLETED,
            downloader=settings.ingest_downloader or None,
            include_all_tags=True,
        ) or []
    except Exception as error:
        return [], f"查询 qBittorrent 已完成任务失败：{error}"

    session = SessionFactory()
    try:
        records = {
            r.download_hash: r
            for r in session.execute(select(MangaIngestRecord)).scalars().all()
        }
    finally:
        session.close()

    items: list[dict[str, Any]] = []
    target_tags = {t.strip().lower() for t in settings.ingest_target_tags if t.strip()}
    for t in torrents:
        h = str(getattr(t, "hash", "") or "")
        tags_raw = getattr(t, "tags", None) or []
        if isinstance(tags_raw, str):
            tags_list = [x.strip() for x in tags_raw.split(",") if x.strip()]
        else:
            tags_list = [str(x).strip() for x in tags_raw if str(x).strip()]
        tag_match = (not target_tags) or bool(target_tags.intersection({x.lower() for x in tags_list}))
        raw_path = str(getattr(t, "content_path", None) or getattr(t, "path", None) or "")
        mapped_path = str(_remap_path(raw_path, settings)) if raw_path else ""
        rec = records.get(h)
        items.append({
            "hash": h,
            "downloader": getattr(t, "downloader", None),
            "name": getattr(t, "title", None) or getattr(t, "name", "") or h,
            "size": getattr(t, "size", 0) or 0,
            "tags": tags_list,
            "tag_match": tag_match,
            "raw_path": raw_path,
            "mapped_path": mapped_path,
            "path_exists": bool(mapped_path and Path(mapped_path).exists()),
            "ingest_status": rec.status if rec else "pending",
            "ingest_message": rec.message if rec else None,
            "target_paths": (rec.target_paths or []) if rec else [],
        })
    return items, None


def _place_original(src: Path, dest: Path, mode: str, digest: str, create_copy: bool) -> tuple[Path, bool]:
    """
    原样放置必须排他创建。移动模式延后到全部目标索引成功才处理源文件。
    """
    for number in range(1, 10001):
        target = dest if number == 1 else dest.with_stem(f"{dest.stem} ({number})")
        if target.is_symlink():
            continue
        if target.exists():
            if not create_copy and compute_full_hash(target) == digest:
                return target, False
            continue
        if src.is_dir():
            shutil.copytree(src, target)
        else:
            if mode == "hardlink":
                try:
                    os.link(src, target)
                    return target, True
                except FileExistsError:
                    continue
                except OSError:
                    pass
            with src.open("rb") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
        if compute_full_hash(target) != digest:
            raise ValueError(f"复制后完整校验失败：{target}")
        return target, True
    raise ValueError("目标目录同名文件过多")


def _collect_source_units(source: Path, temp_root: Path, *, min_images: int = 3) -> list[tuple[Path, Path]]:
    """
    收集源路径下所有待入库单元 (base_root, item_path)。
    若发现外层压缩包里嵌套了子漫画包/子文件夹，会自动解压一层以拆分各卷。
    """
    if source.is_file():
        fmt = detect_format(source)
        if fmt in {"zip", "cbz", "rar", "cbr"}:
            # 探测是否为包含多个子压缩包的合集包
            sub_dir = temp_root / sanitize_filename(source.stem)
            sub_dir.mkdir(parents=True, exist_ok=True)
            if _is_bundle_archive(source):
                ok, _ = _extract_archive_with_cli(source, sub_dir)
                if ok:
                    nested = discover_manga_entries(sub_dir, min_images=min_images)
                    if nested:
                        return [(sub_dir, p) for p in nested]
        return [(source.parent, source)]

    if source.is_dir():
        if is_manga_image_folder(source, min_images=min_images):
            return [(source.parent, source)]
        entries = discover_manga_entries(source, min_images=min_images)
        units: list[tuple[Path, Path]] = []
        for entry in entries:
            if entry.is_file() and entry.suffix.lower() in (ZIP_EXTENSIONS | RAR_EXTENSIONS) and _is_bundle_archive(entry):
                sub_dir = temp_root / str(len(units)) / sanitize_filename(entry.stem)
                sub_dir.mkdir(parents=True, exist_ok=True)
                ok, _ = _extract_archive_with_cli(entry, sub_dir)
                if ok:
                    nested = discover_manga_entries(sub_dir, min_images=min_images)
                    if nested:
                        units.extend((sub_dir, p) for p in nested)
                        continue
            units.append((source, entry))
        return units
    return []


def _is_bundle_archive(path: Path) -> bool:
    """快速判断压缩包是否为“合集包”（包含嵌套的 cbz/zip/rar/pdf）。"""
    ext = path.suffix.lower()
    if ext in {".cbz", ".zip"}:
        try:
            with zipfile.ZipFile(path, "r") as zf:
                nested = [n for n in zf.namelist() if Path(n).suffix.lower() in MANGA_ARCHIVE_EXTENSIONS]
                return len(nested) >= 1
        except Exception:
            return False
    return False


def _validate_unit(path: Path) -> bool:
    """
    验证真实格式、归档 CRC 和图片内容，不让普通文件或只包含文档的归档进入放置流程。
    """
    fmt = detect_format(path)
    if not fmt:
        return False
    inspection = inspect_manga(path, extract_cover=False, verify_crc=True)
    if inspection.is_corrupt:
        if "未找到任何图片" in (inspection.corrupt_reason or ""):
            return False
        raise ValueError(inspection.corrupt_reason)
    if not inspection.page_count:
        raise ValueError(f"无法验证漫画页数：{path.name}")
    if fmt in {"zip", "cbz"}:
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if Path(entry.filename).suffix.lower() in IMAGE_EXTENSIONS and not Path(entry.filename).name.startswith("._"):
                    with archive.open(entry) as page, Image.open(page) as image:
                        image.verify()
    elif fmt in {"rar", "cbr", "7z", "cb7"}:
        with tempfile.TemporaryDirectory(prefix="manga-verify-") as tmp:
            ok, message = _extract_archive_with_cli(path, Path(tmp))
            if not ok:
                raise ValueError(message)
            images = [p for p in Path(tmp).rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
            if len(images) != inspection.page_count:
                raise ValueError("归档解包前后图片数量不一致")
            for page in images:
                with Image.open(page) as image:
                    image.verify()
    elif fmt == "folder":
        for page in path.iterdir():
            if page.suffix.lower() in IMAGE_EXTENSIONS:
                with Image.open(page) as image:
                    image.verify()
    elif fmt != "pdf":
        for number in range(1, inspection.page_count + 1):
            with Image.open(io.BytesIO(read_book(str(path), number)[1])) as image:
                image.verify()
    return True


def _organize(unit: Path, base: Path, root: Path, settings: MangaSettings, digest: str,
              create_copy: bool) -> Path:
    """
    将单本漫画整理至书库。原始收藏仅建索引，保种模式不改变下载文件或硬链接内容。
    """
    if settings.storage_policy == "original":
        return unit
    parsed = parse_manga_path(unit, root=base)
    original = read_comicinfo(unit) or {}
    title = original.get("Series") or parsed.series_title
    variables = {
        "series": title, "author": parsed.author_hint or "", "year": str(parsed.year_hint or ""),
        "volume": f"{parsed.volume_no:g}" if parsed.volume_no is not None else "",
        "chapter": f"{parsed.chapter_no:g}" if parsed.chapter_no is not None else "",
        "number_label": parsed.number_label or "",
    }
    directory = root / render_template(settings.ingest_folder_template, variables, fallback=sanitize_filename(title))
    stem = render_template(settings.ingest_file_template, variables, fallback=parsed.item_title)
    if not directory.resolve().is_relative_to(root):
        raise ValueError("入库目标不在配置的书库目录内")
    directory.mkdir(parents=True, exist_ok=True)
    info = None
    if settings.ingest_write_comicinfo:
        series = MangaSeries(title=title, authors=[parsed.author_hint] if parsed.author_hint else [],
                            circles=[parsed.circle_hint] if parsed.circle_hint else [], tags=parsed.tags_hint,
                            year=parsed.year_hint, status="unknown")
        item = MangaItem(title=stem, kind=parsed.kind, volume_no=parsed.volume_no, chapter_no=parsed.chapter_no)
        info = {**comicinfo_from_series_and_item(series, item), **original}
    if settings.storage_policy == "standard" and settings.ingest_convert_cbz:
        published = []
        ok, message, _ = convert_to_cbz(unit, directory / f"{stem}.cbz", comicinfo=info,
                                        published=published, create_copy=create_copy)
        if not ok:
            raise ValueError(message)
        return published[0]
    ext = "" if unit.is_dir() else unit.suffix.lower()
    mode = "hardlink" if settings.storage_policy == "seed" else settings.ingest_mode
    target, created = _place_original(unit, directory / f"{stem}{ext}", mode, digest, create_copy)
    if info and created:
        ok, message = write_comicinfo(target, info, policy=settings.storage_policy)
        if not ok:
            raise ValueError(message)
    return target


def _save_record(record_id: int, **values: Any) -> None:
    """
    短事务记录每个可恢复的阶段，不长时间持有数据库写锁。
    """
    with SessionFactory() as db:
        record = db.get(MangaIngestRecord, record_id)
        for key, value in values.items():
            setattr(record, key, value)
        record.updated_at = time.time()
        db.commit()


def ingest_source_path(source_path: Path, *, download_hash: str, torrent_name: str,
                       downloader: Optional[str] = None, force: bool = False, create_copy: bool = False,
                       deferred: set | None = None) -> dict[str, Any]:
    """
    入库按单元保存双指纹和阶段，重试复用已校验的目标；强制重检不代表创建副本。
    """
    settings = load_manga_settings()
    location = settings.ingest_library_dir or next(iter(settings.library_dirs), "")
    source_path = source_path.resolve()
    if not location and settings.storage_policy != "original":
        raise ValueError("未配置入库目标书架目录")
    root = Path(location).resolve() if location else source_path.parent
    if settings.storage_policy == "original" and create_copy:
        raise ValueError("原始收藏模式不创建副本")
    if root.is_relative_to(source_path) and settings.storage_policy != "original":
        raise ValueError("源目录不能包含目标书库，请分开下载目录与正式书库")
    if not source_path.exists():
        raise FileNotFoundError(f"源路径不存在：{source_path}")
    with SessionFactory() as db:
        record = db.scalar(select(MangaIngestRecord).where(MangaIngestRecord.download_hash == download_hash))
        if record is None:
            record = MangaIngestRecord(download_hash=download_hash, downloader=downloader, torrent_name=torrent_name,
                                       source_path=str(source_path), target_paths=[])
            db.add(record)
            db.flush()
        previous = record.fingerprints or {}
        was_complete = record.status == "completed"
        record.status, record.stage, record.message = "processing", "checking", None
        record.source_path = str(source_path)
        record_id = record.id
        db.commit()
    target_paths, receipts, moves = [], {}, []
    changed = force or create_copy or not was_complete
    stage = "checking"
    try:
        with tempfile.TemporaryDirectory(prefix="mangaingest_") as tmp:
            units = _collect_source_units(source_path, Path(tmp), min_images=settings.ingest_min_images)
            for index, (base, unit) in enumerate(units):
                stage = "checking"
                checkpoint(stage="checking", processed=index, total=len(units), current_name=unit.name)
                if not detect_format(unit):
                    continue
                if settings.storage_policy == "original" and unit.is_relative_to(Path(tmp)):
                    raise ValueError("原始收藏无法索引临时解压目录，请先手动解包")
                key = unit.relative_to(source_path).as_posix() if unit.is_relative_to(source_path) else (
                    f"bundle:{unit.relative_to(Path(tmp)).as_posix()}"
                )
                digest = compute_full_hash(unit)
                prior = previous.get(key, {})
                target = Path(prior["path"]) if prior else None
                # 已验证过的同一源和同一目标只需各读一次完整指纹；索引仍会独立复核。
                reuse = (target is not None and not create_copy and prior["source"] == digest
                         and target.exists() and not target.is_symlink()
                         and (target == unit if settings.storage_policy == "original" else target.resolve().is_relative_to(root))
                         and compute_full_hash(target) == prior["target"])
                if reuse:
                    receipts[key] = prior
                else:
                    if not _validate_unit(unit):
                        continue
                    stage = "organizing"
                    _save_record(record_id, stage=stage)
                    target = _organize(unit, base, root, settings, digest, create_copy).resolve()
                    changed = True
                    stage = "verifying"
                    if not _validate_unit(target) or compute_full_hash(unit) != digest:
                        raise ValueError("目标校验失败或入库期间源文件发生变化")
                    receipts[key] = {"source": digest, "target": compute_full_hash(target), "path": str(target)}
                assert target is not None
                target_paths.append(str(target))
                _save_record(record_id, stage=stage, fingerprints={**previous, **receipts}, target_paths=target_paths)
                if (not create_copy and settings.storage_policy == "standard" and settings.ingest_mode == "move"
                        and not settings.ingest_convert_cbz and target != unit and not unit.is_relative_to(Path(tmp))):
                    moves.append((unit, digest))
        if not target_paths:
            message = "未识别到受支持的漫画内容，未移动源文件"
            _save_record(record_id, status="skipped_unsupported", stage=stage, message=message)
            return {"hash": download_hash, "status": "skipped_unsupported", "message": message, "target_paths": []}
        stage = "indexing"
        _save_record(record_id, stage=stage)
        checkpoint(stage=stage, total=len(target_paths))
        paths = {Path(t): root if Path(t).is_relative_to(root) else source_path.parent for t in target_paths}
        indexed = index_paths(paths, force=changed, deferred=deferred)
        if indexed["failures"]:
            raise RuntimeError(indexed["failures"][0]["error"])
        with SessionFactory() as db:
            ids = dict(db.execute(select(MangaItem.file_path, MangaItem.series_id).where(
                MangaItem.file_path.in_(target_paths), MangaItem.availability == "available",
                MangaItem.is_corrupt.is_(False), MangaItem.missing.is_(False), MangaItem.page_count > 0,
            )).all())
        if ids.keys() != set(target_paths):
            raise RuntimeError("部分目标未建立有效书架索引，请重试")
        series_id = ids[target_paths[0]]
        _save_record(record_id, series_id=series_id, fingerprints=receipts)
        if settings.ingest_auto_scrape and changed:
            stage = "scraping"
            _save_record(record_id, stage=stage)
            for sid in set(ids.values()) - {None}:
                scrape_unmatched_series(series_id=sid, sync=settings.ingest_write_comicinfo)
        for unit, digest in moves:
            # 文件夹可能还包含非漫画资料，不递归删除源目录。
            if unit.is_file() and compute_full_hash(unit) == digest:
                unit.unlink()
        # 给 qBittorrent 任务打标签（尽力而为，不阻断入库结果）
        if settings.ingest_done_tag and download_hash and not download_hash.startswith("manual:"):
            qb = _get_qbittorrent_module()
            if qb is not None:
                try:
                    srv = qb.get_instance(downloader) if downloader else next(iter((qb.get_instances() or {}).values()), None)
                    if srv is not None and hasattr(srv, "set_torrents_tag"):
                        srv.set_torrents_tag(download_hash, [settings.ingest_done_tag])
                except Exception as tag_err:
                    logger.warning(f"回写 qBittorrent 标签失败：{tag_err}")

        message = f"成功入库 {len(target_paths)} 项" if changed else "已验证源文件、目标和索引，跳过重复入库"
        _save_record(record_id, status="completed", stage="completed", message=message)
        return {"hash": download_hash, "status": "completed" if changed else "skipped",
                "message": message, "target_paths": target_paths}
    except TaskInterrupted:
        _save_record(record_id, status="pending", stage=stage, message="任务已中断，可从已有目标继续")
        raise
    except Exception as error:
        message = f"{stage}: {error}"
        _save_record(record_id, status="failed", stage=stage, message=message)
        return {"hash": download_hash, "status": "failed", "message": message, "target_paths": target_paths}


def run_qbittorrent_ingest(
    *,
    download_hash: Optional[str] = None,
    force: bool = False,
) -> dict[str, Any]:
    """轮询已完成 qBittorrent 任务并执行整理入库。"""
    with _ingest_lock:
        if _ingest_state["running"]:
            return dict(_ingest_state)
        _ingest_state.update({
            "running": True,
            "started_at": time.time(),
            "finished_at": None,
            "current_name": "",
            "processed": 0,
            "completed": 0,
            "skipped": 0,
            "failed": 0,
            "error": None,
        })

    deferred = set()
    try:
        candidates, warn = list_completed_candidates()
        if warn and not candidates:
            raise RuntimeError(warn)

        processed = completed = skipped = failed = 0
        for cand in candidates:
            if download_hash and cand["hash"] != download_hash:
                continue
            if not download_hash and not cand["tag_match"]:
                continue
            checkpoint(processed=processed, current_name=cand["name"])
            if cand["ingest_status"] == "completed" and not force and not download_hash and (
                cand["target_paths"] and all(Path(p).exists() for p in cand["target_paths"])
            ):
                skipped += 1
                continue
            if not cand["path_exists"]:
                if download_hash:
                    raise FileNotFoundError("下载任务源路径不可达")
                skipped += 1
                continue
            _update_ingest_state(current_name=cand["name"])
            res = ingest_source_path(
                Path(cand["mapped_path"]),
                download_hash=cand["hash"],
                torrent_name=cand["name"],
                downloader=cand.get("downloader"),
                force=force, deferred=deferred,
            )
            processed += 1
            if res["status"] == "completed":
                completed += 1
            elif res["status"].startswith("skipped"):
                skipped += 1
            else:
                failed += 1
            _update_ingest_state(
                processed=processed,
                completed=completed,
                skipped=skipped,
                failed=failed,
            )

        if download_hash and not processed:
            raise ValueError("找不到指定下载任务")
        _update_ingest_state(running=False, finished_at=time.time(), current_name="", skipped=skipped)
    except TaskInterrupted:
        _update_ingest_state(running=False, finished_at=time.time())
        raise
    except Exception as error:
        logger.error(f"qBittorrent 自动入库失败：{error}")
        _update_ingest_state(running=False, finished_at=time.time(), current_name="", error=str(error))

    finally:
        if deferred:
            with SessionFactory() as db:
                recompute_duplicates(db, deferred)
                db.commit()
    return get_ingest_status()
