"""
下载与整理入库流水线：复用 qBittorrent 下载器骨架与存储配置，
下载完成后自动改名、解压嵌套包、转 CBZ、写入 ComicInfo.xml 并按「系列/卷」归位。
"""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select

from app.application.manga.archive import (
    _extract_archive_with_cli,
    compute_fast_hash,
    convert_to_cbz,
    detect_format,
    is_manga_image_folder,
)
from app.application.manga.comicinfo import comicinfo_from_series_and_item, write_comicinfo
from app.application.manga.metadata import search_metadata_candidates, apply_candidate_to_series
from app.application.manga.parser import (
    MANGA_ARCHIVE_EXTENSIONS,
    RAR_EXTENSIONS,
    ZIP_EXTENSIONS,
    parse_manga_path,
    render_template,
    sanitize_filename,
)
from app.application.manga.scanner import discover_manga_entries, run_shelf_scan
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
    with _ingest_lock:
        return dict(_ingest_state)


def _update_ingest_state(**kwargs: Any) -> None:
    with _ingest_lock:
        _ingest_state.update(kwargs)


def _remap_path(raw_path: str, settings: MangaSettings) -> Path:
    """将下载器上报路径按前缀映射为本机/容器可访问路径。"""
    src = settings.downloader_path_prefix.rstrip("/\\")
    dst = settings.local_path_prefix.rstrip("/\\")
    if src and dst and raw_path.startswith(src):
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


def _place_file(src: Path, dst: Path, mode: str) -> tuple[bool, str]:
    """按 hardlink / copy / move 模式放置文件（hardlink 跨盘失败时自动回退 copy）。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        if mode == "move":
            shutil.move(str(src), str(dst))
            return True, "moved_dir"
        shutil.copytree(src, dst, dirs_exist_ok=True)
        return True, "copied_dir"

    if mode == "move":
        shutil.move(str(src), str(dst))
        return True, "moved"
    if mode == "hardlink":
        try:
            os.link(src, dst)
            return True, "hardlinked"
        except OSError:
            shutil.copy2(src, dst)
            return True, "copied_fallback"
    shutil.copy2(src, dst)
    return True, "copied"


def _resolve_target_path(target_dir: Path, stem: str, ext: str, src_hash: Optional[str]) -> tuple[Path, bool]:
    """生成不覆盖既有文件的目标路径；若已存在且内容指纹相同返回 (existing, True)。"""
    candidate = target_dir / f"{stem}{ext}"
    if not candidate.exists():
        return candidate, False
    if src_hash and compute_fast_hash(candidate) == src_hash:
        return candidate, True
    idx = 2
    while idx < 1000:
        alt = target_dir / f"{stem} ({idx}){ext}"
        if not alt.exists():
            return alt, False
        if src_hash and compute_fast_hash(alt) == src_hash:
            return alt, True
        idx += 1
    return target_dir / f"{stem}_{int(time.time())}{ext}", False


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
                sub_dir = temp_root / sanitize_filename(entry.stem)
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
        import zipfile

        try:
            with zipfile.ZipFile(path, "r") as zf:
                nested = [n for n in zf.namelist() if Path(n).suffix.lower() in MANGA_ARCHIVE_EXTENSIONS]
                return len(nested) >= 1
        except Exception:
            return False
    return False


def ingest_source_path(
    source_path: Path,
    *,
    download_hash: str,
    torrent_name: str,
    downloader: Optional[str] = None,
    force: bool = False,
) -> dict[str, Any]:
    """整理并入库单个本地/NAS 源路径（可来自 qBittorrent 或手动指定）。"""
    settings = load_manga_settings()
    library_dir_str = settings.ingest_library_dir or (settings.library_dirs[0] if settings.library_dirs else "")
    if not library_dir_str:
        raise ValueError("未配置入库目标书架目录（ingest_library_dir 或 library_dirs）")
    library_root = Path(library_dir_str)
    library_root.mkdir(parents=True, exist_ok=True)

    if not source_path.exists():
        raise FileNotFoundError(f"源路径不存在：{source_path}")

    session = SessionFactory()
    try:
        existing_rec = session.execute(
            select(MangaIngestRecord).where(MangaIngestRecord.download_hash == download_hash).limit(1)
        ).scalars().first()
        if existing_rec and existing_rec.status == "completed" and not force:
            return {
                "hash": download_hash,
                "status": "skipped",
                "message": "该任务已入库，跳过重复处理",
                "target_paths": existing_rec.target_paths or [],
            }
        now = time.time()
        if existing_rec is None:
            existing_rec = MangaIngestRecord(
                download_hash=download_hash,
                downloader=downloader,
                torrent_name=torrent_name,
                source_path=str(source_path),
                status="processing",
                target_paths=[],
                created_at=now,
                updated_at=now,
            )
            session.add(existing_rec)
            session.flush()
        else:
            existing_rec.status = "processing"
            existing_rec.updated_at = now
        rec_id = existing_rec.id
        session.commit()
    finally:
        session.close()

    target_paths: list[str] = []
    touched_dirs: set[str] = set()
    notes: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="mangaingest_") as tmp:
            units = _collect_source_units(source_path, Path(tmp), min_images=settings.ingest_min_images)
            if not units:
                raise ValueError("未在源路径中找到可识别的漫画文件或图片文件夹")

            for base_root, item_path in units:
                parsed = parse_manga_path(item_path, root=base_root)
                # 若解析出的系列名过于泛化且来自种子，优先回退到种子名清洗
                series_title = parsed.series_title
                if series_title.lower() in {"untitled", "unknown series"}:
                    series_title = parse_manga_path(Path(torrent_name)).series_title

                vars_map = {
                    "series": series_title,
                    "author": parsed.author_hint or "",
                    "year": str(parsed.year_hint or ""),
                    "volume": str(int(parsed.volume_no)) if (parsed.volume_no is not None and float(parsed.volume_no).is_integer()) else str(parsed.volume_no or ""),
                    "chapter": str(int(parsed.chapter_no)) if (parsed.chapter_no is not None and float(parsed.chapter_no).is_integer()) else str(parsed.chapter_no or ""),
                    "number_label": parsed.number_label or item_path.stem,
                }
                folder_rel = render_template(settings.ingest_folder_template, vars_map, fallback=series_title)
                file_stem = render_template(settings.ingest_file_template, vars_map, fallback=parsed.item_title)
                target_dir = library_root / folder_rel
                target_dir.mkdir(parents=True, exist_ok=True)
                touched_dirs.add(str(target_dir.resolve()))

                src_hash = compute_fast_hash(item_path)
                fmt = detect_format(item_path)

                if settings.ingest_convert_cbz and fmt is not None:
                    dest_path, is_same = _resolve_target_path(target_dir, file_stem, ".cbz", src_hash)
                    if is_same:
                        notes.append(f"跳过相同文件：{dest_path.name}")
                        target_paths.append(str(dest_path))
                        continue
                    ci_payload = None
                    if settings.ingest_write_comicinfo:
                        mock_series = MangaSeries(
                            title=series_title,
                            authors=[parsed.author_hint] if parsed.author_hint else [],
                            circles=[parsed.circle_hint] if parsed.circle_hint else [],
                            tags=parsed.tags_hint,
                            year=parsed.year_hint,
                            status="unknown",
                        )
                        mock_item = MangaItem(
                            title=file_stem,
                            kind=parsed.kind,
                            volume_no=parsed.volume_no,
                            chapter_no=parsed.chapter_no,
                            file_name=dest_path.name,
                            file_path=str(dest_path),
                            file_format="cbz",
                        )
                        ci_payload = comicinfo_from_series_and_item(mock_series, mock_item)
                    ok, msg, _ = convert_to_cbz(item_path, dest_path, comicinfo=ci_payload)
                    if not ok:
                        # PDF 无渲染工具等场景回退原样放置
                        orig_ext = "" if item_path.is_dir() else item_path.suffix.lower()
                        fallback_dst, f_same = _resolve_target_path(target_dir, file_stem, orig_ext, src_hash)
                        if not f_same:
                            _place_file(item_path, fallback_dst, settings.ingest_mode)
                        dest_path = fallback_dst
                        notes.append(f"{item_path.name} 转 CBZ 回退原样（{msg}）")
                    else:
                        notes.append(f"入库 {dest_path.name}（{msg}）")
                    target_paths.append(str(dest_path))
                else:
                    orig_ext = "" if item_path.is_dir() else item_path.suffix.lower()
                    dest_path, is_same = _resolve_target_path(target_dir, file_stem, orig_ext, src_hash)
                    if is_same:
                        notes.append(f"跳过相同文件：{dest_path.name}")
                    else:
                        _place_file(item_path, dest_path, settings.ingest_mode)
                        notes.append(f"入库 {dest_path.name}（{settings.ingest_mode}）")
                        if settings.ingest_write_comicinfo:
                            mock_series = MangaSeries(
                                title=series_title,
                                authors=[parsed.author_hint] if parsed.author_hint else [],
                                circles=[parsed.circle_hint] if parsed.circle_hint else [],
                                tags=parsed.tags_hint,
                                year=parsed.year_hint,
                                status="unknown",
                            )
                            mock_item = MangaItem(
                                title=file_stem,
                                kind=parsed.kind,
                                volume_no=parsed.volume_no,
                                chapter_no=parsed.chapter_no,
                                file_name=dest_path.name,
                                file_path=str(dest_path),
                                file_format=detect_format(dest_path) or "unknown",
                            )
                            write_comicinfo(dest_path, comicinfo_from_series_and_item(mock_series, mock_item))
                    target_paths.append(str(dest_path))

        # 触发书架根目录增量扫描，保持 parent_series 与 folder_path 语义一致
        if touched_dirs:
            run_shelf_scan(roots=[str(library_root.resolve())], force=False)

        # 可选自动在线刮削
        series_id = None
        if settings.ingest_auto_scrape and target_paths:
            s_session = SessionFactory()
            try:
                first_item = s_session.execute(
                    select(MangaItem).where(MangaItem.file_path == str(Path(target_paths[0]).resolve())).limit(1)
                ).scalars().first()
                if first_item and first_item.series_id:
                    series_id = first_item.series_id
                    series_obj = s_session.get(MangaSeries, series_id)
                    series_name = series_obj.title if series_obj else None
                else:
                    series_name = None
            finally:
                s_session.close()
            if series_id and series_name:
                cands, _ = search_metadata_candidates(series_name, limit_per_source=1)
                if cands:
                    apply_candidate_to_series(
                        series_id,
                        cands[0],
                        lock=False,
                        sync_comicinfo=settings.ingest_write_comicinfo,
                    )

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

        summary_msg = "；".join(notes[:10]) or f"成功入库 {len(target_paths)} 项"
        session = SessionFactory()
        try:
            rec = session.get(MangaIngestRecord, rec_id)
            if rec:
                rec.status = "completed"
                rec.series_id = series_id
                rec.target_paths = target_paths
                rec.message = summary_msg
                rec.updated_at = time.time()
                session.commit()
        finally:
            session.close()

        return {
            "hash": download_hash,
            "status": "completed",
            "message": summary_msg,
            "target_paths": target_paths,
        }
    except Exception as error:
        logger.error(f"漫画入库失败 {torrent_name}: {error}")
        session = SessionFactory()
        try:
            rec = session.get(MangaIngestRecord, rec_id)
            if rec:
                rec.status = "failed"
                rec.message = str(error)
                rec.updated_at = time.time()
                session.commit()
        finally:
            session.close()
        return {
            "hash": download_hash,
            "status": "failed",
            "message": str(error),
            "target_paths": target_paths,
        }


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
            if cand["ingest_status"] == "completed" and not force:
                skipped += 1
                continue
            if not cand["path_exists"]:
                skipped += 1
                continue
            _update_ingest_state(current_name=cand["name"])
            res = ingest_source_path(
                Path(cand["mapped_path"]),
                download_hash=cand["hash"],
                torrent_name=cand["name"],
                downloader=cand.get("downloader"),
                force=force,
            )
            processed += 1
            if res["status"] == "completed":
                completed += 1
            elif res["status"] == "skipped":
                skipped += 1
            else:
                failed += 1
            _update_ingest_state(
                processed=processed,
                completed=completed,
                skipped=skipped,
                failed=failed,
            )

        _update_ingest_state(running=False, finished_at=time.time(), current_name="")
    except Exception as error:
        logger.error(f"qBittorrent 自动入库失败：{error}")
        _update_ingest_state(running=False, finished_at=time.time(), current_name="", error=str(error))

    return get_ingest_status()


def start_qbittorrent_ingest_background(
    *,
    download_hash: Optional[str] = None,
    force: bool = False,
) -> dict[str, Any]:
    state = get_ingest_status()
    if state["running"]:
        return state
    threading.Thread(
        target=run_qbittorrent_ingest,
        kwargs={"download_hash": download_hash, "force": force},
        name="manga-qb-ingest",
        daemon=True,
    ).start()
    return {**state, "running": True}
