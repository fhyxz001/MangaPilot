"""
漫画书架扫描器：增量扫描、自动抽封面、坏包检测、重复检测与 ComicInfo.xml 导入。
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.manga.archive import (
    can_render_pdf,
    detect_format,
    inspect_manga,
    is_manga_image_folder,
)
from app.application.manga.comicinfo import read_comicinfo
from app.application.manga.parser import MANGA_ARCHIVE_EXTENSIONS, parse_manga_path
from app.application.manga.settings import get_cover_cache_dir, load_manga_settings
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.runtime.log import logger

_IGNORED_DIRS = frozenset({
    "@eadir", "#recycle", ".trashes", ".git", "__macosx", "lost+found", ".stfolder",
})

_scan_lock = threading.Lock()
_scan_state: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "current_path": "",
    "total_discovered": 0,
    "scanned": 0,
    "skipped": 0,
    "added": 0,
    "updated": 0,
    "corrupt": 0,
    "duplicates": 0,
    "missing": 0,
    "error": None,
}


def get_scan_status() -> dict[str, Any]:
    """返回当前或最近一次扫描进度快照。"""
    with _scan_lock:
        return dict(_scan_state)


def _update_state(**kwargs: Any) -> None:
    with _scan_lock:
        _scan_state.update(kwargs)


def discover_manga_entries(root: Path, *, min_images: int = 1) -> list[Path]:
    """递归发现书架根目录下的所有漫画归档与叶子图片文件夹。"""
    results: list[Path] = []
    if not root.is_dir():
        return results

    def _walk(directory: Path) -> None:
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
        except OSError as error:
            logger.warning(f"无法读取漫画目录 {directory}: {error}")
            return

        subdirs: list[Path] = []
        files: list[Path] = []
        for entry in entries:
            name_lower = entry.name.lower()
            if name_lower.startswith(".") or name_lower in _IGNORED_DIRS:
                continue
            if entry.is_dir():
                subdirs.append(entry)
            elif entry.is_file() and entry.suffix.lower() in MANGA_ARCHIVE_EXTENSIONS:
                files.append(entry)

        # 若目录自身直接包含有效漫画图片（且非仅含单个系列 cover.jpg），作为独立图片文件夹收录
        if directory != root and not files and is_manga_image_folder(directory, min_images=min_images):
            results.append(directory)
            return

        for f in files:
            results.append(f)

        for d in subdirs:
            _walk(d)

    _walk(root)
    return results


def _find_or_create_series(
    session: Session,
    *,
    title: str,
    folder_path: Optional[str],
    author_hint: Optional[str],
    circle_hint: Optional[str],
    year_hint: Optional[int],
    tags_hint: list[str],
    cover_path: Optional[str],
    comicinfo: Optional[dict[str, Any]],
) -> MangaSeries:
    """按标题或目录路径查找并（在未锁定时）增量补全系列记录。"""
    now = time.time()
    ci_series = str((comicinfo or {}).get("Series") or "").strip() or None
    effective_title = ci_series or title

    series = session.execute(
        select(MangaSeries).where(MangaSeries.title == effective_title).limit(1)
    ).scalars().first()
    if series is None and folder_path:
        series = session.execute(
            select(MangaSeries).where(MangaSeries.folder_path == folder_path).limit(1)
        ).scalars().first()

    if series is None:
        series = MangaSeries(
            title=effective_title,
            folder_path=folder_path,
            authors=[author_hint] if author_hint else [],
            circles=[circle_hint] if circle_hint else [],
            tags=list(dict.fromkeys(tags_hint)),
            aliases=[],
            year=year_hint,
            cover_path=cover_path,
            status="unknown",
            created_at=now,
            updated_at=now,
        )
        session.add(series)
        session.flush()
    else:
        if not series.cover_path and cover_path:
            series.cover_path = cover_path
        if (not series.folder_path or Path(series.folder_path).is_file()) and folder_path:
            series.folder_path = folder_path
        if not series.metadata_locked:
            if author_hint and not (series.authors or []):
                series.authors = [author_hint]
            if circle_hint and not (series.circles or []):
                series.circles = [circle_hint]
            if year_hint and not series.year:
                series.year = year_hint
        series.updated_at = now

    # 从 ComicInfo.xml 同步元数据（仅在未人工锁定时）
    if comicinfo and not series.metadata_locked:
        _apply_comicinfo_to_series(series, comicinfo)

    return series


def _split_csv(val: Any) -> list[str]:
    if not val:
        return []
    return [part.strip() for part in str(val).replace("；", ",").replace(";", ",").split(",") if part.strip()]


def _apply_comicinfo_to_series(series: MangaSeries, ci: dict[str, Any]) -> None:
    """将 ComicInfo.xml 中的字段非破坏性地写入系列元数据。"""
    mp_extra = ci.get("_mangapilot") if isinstance(ci.get("_mangapilot"), dict) else {}
    if mp_extra.get("title_zh") and not series.title_zh:
        series.title_zh = str(mp_extra["title_zh"])
    if mp_extra.get("title_ja") and not series.title_ja:
        series.title_ja = str(mp_extra["title_ja"])
    if mp_extra.get("title_en") and not series.title_en:
        series.title_en = str(mp_extra["title_en"])
    if mp_extra.get("status") and series.status == "unknown":
        series.status = str(mp_extra["status"])

    aliases = list(dict.fromkeys([
        *(series.aliases or []),
        *(mp_extra.get("aliases") or []),
        *([ci["LocalizedSeries"]] if ci.get("LocalizedSeries") else []),
        *([ci["AlternateSeries"]] if ci.get("AlternateSeries") else []),
    ]))
    if aliases:
        series.aliases = aliases

    if not series.summary and ci.get("Summary"):
        series.summary = str(ci["Summary"])
    if not series.publisher and ci.get("Publisher"):
        series.publisher = str(ci["Publisher"])
    if not series.year and isinstance(ci.get("Year"), int):
        series.year = ci["Year"]
    if not series.language and ci.get("LanguageISO"):
        series.language = str(ci["LanguageISO"])
    if series.rating is None and ci.get("CommunityRating") is not None:
        try:
            series.rating = float(ci["CommunityRating"])
        except (TypeError, ValueError):
            pass

    authors = list(dict.fromkeys([
        *(series.authors or []),
        *(mp_extra.get("authors") or []),
        *_split_csv(ci.get("Penciller") or ci.get("Writer")),
    ]))
    if authors:
        series.authors = authors

    circles = list(dict.fromkeys([
        *(series.circles or []),
        *(mp_extra.get("circles") or []),
        *_split_csv(ci.get("Imprint")),
    ]))
    if circles:
        series.circles = circles

    raw_tags = _split_csv(ci.get("Tags")) + _split_csv(ci.get("Genre"))
    clean_tags: list[str] = []
    for tag in raw_tags:
        if tag.lower().startswith("status:"):
            st = tag.split(":", 1)[1].strip().lower()
            if series.status == "unknown" and st in {"ongoing", "completed", "hiatus", "cancelled"}:
                series.status = st
            continue
        clean_tags.append(tag)
    if clean_tags:
        series.tags = list(dict.fromkeys([*(series.tags or []), *clean_tags]))

    if not series.metadata_source:
        series.metadata_source = str(mp_extra.get("metadata_source") or "comicinfo")
    if not series.metadata_id and mp_extra.get("metadata_id"):
        series.metadata_id = str(mp_extra["metadata_id"])


def recompute_duplicates(session: Session) -> int:
    """
    全量重算重复条目标记（使用并查集归并，确保每个分组至少包含 2 条记录）：
    1. 相同 `content_hash`（内容完全一致）
    2. 同系列下相同 `(series_id, kind, volume_no, chapter_no)` 且编号非空（重复收录不同版本）
    """
    items = session.execute(select(MangaItem).where(MangaItem.missing.is_(False))).scalars().all()
    if not items:
        return 0

    parent: dict[int, int] = {i: i for i in range(len(items))}
    has_hash_edge: set[int] = set()
    has_slot_edge: set[int] = set()

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    hash_groups: dict[str, list[int]] = defaultdict(list)
    slot_groups: dict[str, list[int]] = defaultdict(list)

    for idx, item in enumerate(items):
        item.is_duplicate = False
        item.duplicate_group = None
        if item.content_hash and not item.is_corrupt:
            hash_groups[item.content_hash].append(idx)
        if item.series_id is not None and (item.volume_no is not None or item.chapter_no is not None):
            slot = f"{item.series_id}:{item.kind}:{item.volume_no}:{item.chapter_no}"
            slot_groups[slot].append(idx)

    for idxs in hash_groups.values():
        if len(idxs) > 1:
            for i in idxs:
                has_hash_edge.add(i)
                _union(idxs[0], i)
    for idxs in slot_groups.values():
        if len(idxs) > 1:
            for i in idxs:
                has_slot_edge.add(i)
                _union(idxs[0], i)

    components: dict[int, list[int]] = defaultdict(list)
    for idx in range(len(items)):
        components[_find(idx)].append(idx)

    dup_count = 0
    for idxs in components.values():
        if len(idxs) < 2:
            continue
        any_hash = any(i in has_hash_edge for i in idxs)
        any_slot = any(i in has_slot_edge for i in idxs)
        first = items[idxs[0]]
        if any_hash and any_slot:
            key_seed = first.content_hash or f"{first.series_id}:{first.kind}:{first.volume_no}:{first.chapter_no}"
            group_key = f"mixed:{key_seed[:12]}"
        elif any_hash:
            digest = next((items[i].content_hash for i in idxs if items[i].content_hash), "")
            group_key = f"hash:{digest[:12]}"
        else:
            slot_item = next((items[i] for i in idxs if i in has_slot_edge), first)
            group_key = f"slot:{slot_item.series_id}:{slot_item.kind}:{slot_item.volume_no}:{slot_item.chapter_no}"
        for i in idxs:
            items[i].is_duplicate = True
            items[i].duplicate_group = group_key
            dup_count += 1
    return dup_count


def run_shelf_scan(
    *,
    roots: Optional[list[str]] = None,
    force: bool = False,
) -> dict[str, Any]:
    """执行书架增量（或全量 force=True）扫描。线程互斥执行。"""
    with _scan_lock:
        if _scan_state["running"]:
            return dict(_scan_state)
        _scan_state.update({
            "running": True,
            "started_at": time.time(),
            "finished_at": None,
            "current_path": "",
            "total_discovered": 0,
            "scanned": 0,
            "skipped": 0,
            "added": 0,
            "updated": 0,
            "corrupt": 0,
            "duplicates": 0,
            "missing": 0,
            "error": None,
        })

    try:
        settings = load_manga_settings()
        target_roots = [Path(r) for r in (roots if roots is not None else settings.library_dirs) if r]
        if not target_roots:
            raise ValueError("尚未配置漫画书架目录（library_dirs）")

        cover_dir = get_cover_cache_dir()
        pdf_renderable = can_render_pdf()
        discovered: list[tuple[Path, Path]] = []
        valid_roots: list[Path] = []
        for root in target_roots:
            if not root.is_dir():
                logger.warning(f"跳过不存在的书架目录：{root}")
                continue
            valid_roots.append(root.resolve())
            for entry in discover_manga_entries(root, min_images=settings.ingest_min_images):
                discovered.append((root, entry))

        _update_state(total_discovered=len(discovered))
        seen_paths: set[str] = set()
        scanned = skipped = added = updated = corrupt = 0
        now = time.time()

        session = SessionFactory()
        try:
            existing_rows = session.execute(select(MangaItem)).scalars().all()
            existing_by_path: dict[str, MangaItem] = {row.file_path: row for row in existing_rows}

            for root, entry in discovered:
                resolved = str(entry.resolve())
                seen_paths.add(resolved)
                _update_state(current_path=resolved)

                try:
                    stat = entry.stat()
                    file_size = 0 if entry.is_dir() else int(stat.st_size)
                    mtime_ns = int(stat.st_mtime_ns)
                except OSError as error:
                    logger.warning(f"无法获取文件状态 {entry}: {error}")
                    continue

                existing = existing_by_path.get(resolved)
                cover_exists = bool(existing and existing.cover_path and (cover_dir / existing.cover_path).is_file())
                needs_cover = bool(
                    settings.extract_covers
                    and existing is not None
                    and not existing.is_corrupt
                    and not cover_exists
                    and (existing.file_format != "pdf" or pdf_renderable)
                )
                if (
                    existing is not None
                    and existing.series_id is not None
                    and not force
                    and not existing.missing
                    and existing.mtime_ns == mtime_ns
                    and existing.file_size == file_size
                    and not needs_cover
                ):
                    skipped += 1
                    _update_state(skipped=skipped)
                    continue

                parsed = parse_manga_path(entry, root=root)
                inspection = inspect_manga(
                    entry,
                    extract_cover=settings.extract_covers,
                    verify_crc=settings.verify_zip_crc,
                )
                comicinfo = read_comicinfo(entry) if not inspection.is_corrupt else None
                folder_path = str(entry.resolve()) if entry.is_dir() else str(entry.parent.resolve())

                series = _find_or_create_series(
                    session,
                    title=parsed.series_title,
                    folder_path=folder_path,
                    author_hint=parsed.author_hint,
                    circle_hint=parsed.circle_hint,
                    year_hint=parsed.year_hint,
                    tags_hint=parsed.tags_hint,
                    cover_path=inspection.cover_filename,
                    comicinfo=comicinfo,
                )

                # ComicInfo 覆盖单项卷/话编号（若存在）
                item_title = str((comicinfo or {}).get("Title") or parsed.item_title)
                vol_no = parsed.volume_no
                ch_no = parsed.chapter_no
                if comicinfo:
                    if vol_no is None and comicinfo.get("Volume") is not None:
                        try:
                            vol_no = float(comicinfo["Volume"])
                        except (TypeError, ValueError):
                            pass
                    if ch_no is None and comicinfo.get("Number") is not None:
                        try:
                            num = float(comicinfo["Number"])
                            if parsed.kind == "chapter":
                                ch_no = num
                            elif vol_no is None:
                                vol_no = num
                        except (TypeError, ValueError):
                            pass

                payload = {
                    "series_id": series.id,
                    "title": item_title,
                    "kind": parsed.kind,
                    "volume_no": vol_no,
                    "chapter_no": ch_no,
                    "number_label": parsed.number_label or None,
                    "file_name": entry.name,
                    "file_format": inspection.file_format or detect_format(entry) or "unknown",
                    "file_size": file_size,
                    "mtime_ns": mtime_ns,
                    "content_hash": inspection.content_hash,
                    "page_count": inspection.page_count,
                    "cover_path": inspection.cover_filename or (existing.cover_path if existing else None),
                    "is_corrupt": inspection.is_corrupt,
                    "corrupt_reason": inspection.corrupt_reason,
                    "has_comicinfo": comicinfo is not None,
                    "comicinfo_json": comicinfo,
                    "missing": False,
                    "last_scanned_at": now,
                    "updated_at": now,
                }

                if existing is None:
                    item = MangaItem(file_path=resolved, created_at=now, **payload)
                    session.add(item)
                    existing_by_path[resolved] = item
                    added += 1
                else:
                    for key, val in payload.items():
                        setattr(existing, key, val)
                    updated += 1

                if inspection.is_corrupt:
                    corrupt += 1
                scanned += 1
                _update_state(scanned=scanned, added=added, updated=updated, corrupt=corrupt)

                if scanned % 25 == 0:
                    session.commit()

            # 标记已消失的文件为 missing=True
            missing_count = 0
            for path_str, row in existing_by_path.items():
                if path_str in seen_paths:
                    continue
                if any(Path(path_str).is_relative_to(vr) for vr in valid_roots):
                    if not row.missing:
                        row.missing = True
                        row.updated_at = now
                    missing_count += 1

            session.flush()
            dup_count = recompute_duplicates(session)
            session.commit()

            _update_state(
                duplicates=dup_count,
                missing=missing_count,
                finished_at=time.time(),
                running=False,
                current_path="",
            )
        finally:
            session.close()
    except Exception as error:
        logger.error(f"漫画书架扫描失败：{error}")
        _update_state(
            error=str(error),
            finished_at=time.time(),
            running=False,
            current_path="",
        )
    return get_scan_status()


def start_shelf_scan_background(
    *,
    roots: Optional[list[str]] = None,
    force: bool = False,
) -> dict[str, Any]:
    """在后台线程启动书架扫描并立即返回当前状态。"""
    status = get_scan_status()
    if status["running"]:
        return status
    thread = threading.Thread(
        target=run_shelf_scan,
        kwargs={"roots": roots, "force": force},
        name="manga-shelf-scan",
        daemon=True,
    )
    thread.start()
    return {**status, "running": True}
