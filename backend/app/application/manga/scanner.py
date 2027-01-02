"""
漫画书架扫描器：增量扫描、自动抽封面、坏包检测、重复检测与 ComicInfo.xml 导入。
"""

from __future__ import annotations

import stat
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.manga.archive import (
    can_render_pdf,
    detect_format,
    inspect_manga,
    is_manga_image_folder,
    list_folder_images,
)
from app.application.manga.comicinfo import read_comicinfo
from app.application.manga.parser import MANGA_ARCHIVE_EXTENSIONS, parse_manga_path
from app.application.manga.progress import TaskInterrupted, checkpoint
from app.application.manga.settings import DOUJIN_ROOT, get_cover_cache_dir, load_manga_settings
from app.db.adapters.manga import duplicate_keys, recompute_duplicates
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
    "failures": [],
    "error": None,
}


def get_scan_status() -> dict[str, Any]:
    """返回当前或最近一次扫描进度快照。"""
    with _scan_lock:
        return dict(_scan_state)


def _update_state(**kwargs: Any) -> None:
    with _scan_lock:
        _scan_state.update(kwargs)


def discover_manga_entries(root: Path, *, min_images: int = 1, failures: list | None = None) -> list[Path]:
    """递归发现书架根目录下的所有漫画归档与叶子图片文件夹。"""
    results: list[Path] = []

    def _walk(directory: Path) -> None:
        """
        禁止跟随目录链接；目录只要列举不完整就将异常上报给复核阶段。
        """
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
            files, subdirs = [], []
            for entry in entries:
                name = entry.name.lower()
                if name.startswith(".") or name in _IGNORED_DIRS:
                    continue
                mode = entry.lstat().st_mode
                if stat.S_ISDIR(mode) and not entry.is_junction():
                    subdirs.append(entry)
                elif stat.S_ISREG(mode) and entry.suffix.lower() in MANGA_ARCHIVE_EXTENSIONS:
                    files.append(entry)
            if directory != root and not files and is_manga_image_folder(directory, min_images=min_images):
                results.append(directory)
            results.extend(files)
        except OSError as error:
            if failures is None:
                raise
            failures.append({"path": str(directory), "error": str(error)})
            return
        for subdir in subdirs:
            _walk(subdir)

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
) -> MangaSeries | None:
    """
    先匹配来源 ID，再校验系列标题与作者。出现歧义时保留未绑定条目供人工整理。
    """
    now = time.time()
    ci = comicinfo or {}
    extra = ci.get("_mangapilot") or {}
    effective_title = str(ci.get("Series") or title).strip()
    source, remote_id = extra.get("metadata_source"), extra.get("metadata_id")
    authors = extra.get("authors") or _split_csv(ci.get("Writer") or ci.get("Penciller"))
    authors = authors or ([author_hint] if author_hint else [])
    matches = []
    if source and remote_id:
        matches = list(session.scalars(select(MangaSeries).where(
            MangaSeries.metadata_source == source, MangaSeries.metadata_id == str(remote_id))))
    if not matches:
        if not effective_title or effective_title.lower() in {"untitled", "unknown series"} or effective_title.isdecimal():
            return None
        candidates = list(session.scalars(select(MangaSeries).where(MangaSeries.title == effective_title)))
        for candidate in candidates:
            if remote_id and candidate.metadata_id and (candidate.metadata_source, candidate.metadata_id) != (source, str(remote_id)):
                continue
            if authors and candidate.authors and not set(authors).intersection(candidate.authors):
                continue
            matches.append(candidate)
        if authors and any(c.authors for c in matches):
            matches = [c for c in matches if c.authors]
        if len(matches) > 1 and folder_path:
            same_folder = [r for r in matches if r.folder_path == folder_path]
            if len(same_folder) == 1:
                matches = same_folder
    if len(matches) > 1:
        return None
    series = matches[0] if matches else None
    if series is None:
        series = MangaSeries(
            title=effective_title,
            folder_path=folder_path,
            authors=authors,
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
        if not series.metadata_locked and not series.cover_path and cover_path:
            series.cover_path = cover_path
        if not series.folder_path and folder_path:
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

    if not series.metadata_source or (mp_extra.get("metadata_source") and not series.metadata_id):
        series.metadata_source = str(mp_extra.get("metadata_source") or "comicinfo")
    if not series.metadata_id and mp_extra.get("metadata_id"):
        series.metadata_id = str(mp_extra["metadata_id"])


def _save_entry(session: Session, entry: Path, root: Path, inspected: tuple, changed: set) -> bool:
    """
    写入单个成功检查的条目。人工归属优先于任何自动策略。
    """
    parsed, inspection, comicinfo, file_size, mtime_ns = inspected
    resolved = str(entry)
    now = time.time()
    existing = session.scalar(select(MangaItem).where(MangaItem.file_path == resolved))
    if existing:
        changed.add(duplicate_keys(existing))
    series = session.get(MangaSeries, existing.series_id) if existing and existing.series_id else None
    if not series or not (existing.manual_binding or series.metadata_locked):
        series = _find_or_create_series(
            session, title=parsed.series_title, folder_path=str(entry.parent) if entry.parent != root else None,
            author_hint=parsed.author_hint, circle_hint=parsed.circle_hint, year_hint=parsed.year_hint,
            tags_hint=parsed.tags_hint, cover_path=inspection.cover_filename, comicinfo=comicinfo,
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
        "series_id": series.id if series else None,
        "review_reason": None if series else "标题、作者或来源不明确",
        "availability": "corrupt" if inspection.is_corrupt else "available",
        "missing_scans": 0, "removed_at": None, "full_hash": None,
        "resolution": inspection.resolution,
        "translator": (comicinfo or {}).get("Translator") or next((t for t in parsed.tags_hint if "汉化" in t or "漢化" in t), None),
        "title": item_title,
        "kind": "chapter" if ch_no is not None else "volume" if vol_no is not None else parsed.kind,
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
    else:
        item = existing
        # 人工归属且文件未改动时保留用户确认的卷话和汉化组，避免全量扫描重置识别结果。
        if item.manual_binding and (item.file_size, item.mtime_ns) == (file_size, mtime_ns):
            for field in ("kind", "volume_no", "chapter_no", "number_label", "translator"):
                payload.pop(field, None)
        for key, val in payload.items():
            setattr(item, key, val)
    session.flush()
    changed.add(duplicate_keys(item))
    return existing is None


def _file_stamp(entry: Path) -> tuple[int, int]:
    """
    图片内容原地更新不一定修改父目录时间，同时检查子文件的总大小与最新时间。
    """
    st = entry.stat()
    if stat.S_ISDIR(st.st_mode):
        images = [image.stat() for image in list_folder_images(entry)]
        return sum(img.st_size for img in images), max([st.st_mtime_ns, *(img.st_mtime_ns for img in images)])
    return st.st_size, st.st_mtime_ns


def index_paths(paths: dict[Path, Path], *, force: bool = False, report=None, covers_only: bool = False,
                deferred: set | None = None) -> dict:
    """
    仅索引指定目标，不进行缺失判断。检查并发限制为两个，数据库由单线程按批次写入。

    :param paths: 绝对路径到解析根目录的映射
    :param force: 强制重建指定条目
    :param report: 全库扫描进度回调
    :param covers_only: 强制生成封面
    :param deferred: 下载批次统一更新的重复检测键
    :return: 计数和单文件失败明细
    """
    settings = load_manga_settings()
    cover_dir = get_cover_cache_dir()
    pdf_renderable = can_render_pdf()
    counts = dict(scanned=0, added=0, updated=0, skipped=0, corrupt=0, failures=[])
    changed = set()

    def inspect_one(entry: Path) -> tuple | Exception | None:
        """
        文件系统异常由主线程按文件登记，不影响同批其他漫画。
        """
        try:
            size, mtime = _file_stamp(entry)
            old = previous.get(str(entry))
            if old and not force and not covers_only and old.availability == "available" and old.series_id and (
                old.file_size, old.mtime_ns
            ) == (size, mtime) and (
                not settings.extract_covers or (old.file_format == "pdf" and not pdf_renderable)
                or (old.cover_path and (cover_dir / old.cover_path).is_file())
            ):
                return None
            parsed = parse_manga_path(entry, root=paths[entry])
            inspected = inspect_manga(entry, extract_cover=settings.extract_covers or covers_only,
                                      verify_crc=settings.verify_zip_crc)
            ci = None if inspected.is_corrupt else read_comicinfo(entry)
            if (size, mtime) != _file_stamp(entry):
                raise OSError("检查期间文件发生变化")
            return parsed, inspected, ci, size, mtime
        except Exception as error:
            return error

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="manga-read") as pool:
        for batch in batched(paths, 48):
            if report:
                checkpoint(**counts, current_path=str(batch[0]), total_discovered=len(paths))
            with SessionFactory() as db:
                previous = {row.file_path: row for row in db.execute(select(
                    MangaItem.file_path, MangaItem.file_size, MangaItem.mtime_ns, MangaItem.series_id,
                    MangaItem.availability, MangaItem.file_format, MangaItem.cover_path,
                ).where(MangaItem.file_path.in_([str(p) for p in batch])))}
                for entry, result in zip(batch, pool.map(inspect_one, batch, buffersize=4)):
                    if result is None:
                        counts["skipped"] += 1
                        continue
                    try:
                        if isinstance(result, Exception):
                            raise result
                        with db.begin_nested():
                            added = _save_entry(db, entry, paths[entry], result, changed)
                        counts["added" if added else "updated"] += 1
                        counts["scanned"] += 1
                        counts["corrupt"] += int(result[1].is_corrupt)
                    except Exception as error:
                        counts["failures"].append({"path": str(entry), "error": str(error)})
                        if str(entry) in previous:
                            row = db.scalar(select(MangaItem).where(MangaItem.file_path == str(entry)))
                            if row:
                                row.availability = "unreachable" if isinstance(error, OSError) else "pending_verify"
                                row.missing, row.missing_scans = False, 0
                    if report:
                        report(**counts, current_path=str(entry))
                if changed:
                    if deferred is None:
                        counts["duplicates"] = recompute_duplicates(db, changed)
                    else:
                        deferred.update(changed)
                    changed.clear()
                db.commit()
    return counts


def _verify_absent(root: Path, seen: set[Path], failures: list) -> int:
    """
    扫描目录发生读写异常时保留 unreachable 保护；否则对确实不存在的文件立即标记缺失并更新库状态。
    """
    with SessionFactory() as db:
        stmt = select(MangaItem.id, MangaItem.file_path).where(
            MangaItem.file_path.startswith(str(root / "_")[:-1], autoescape=True), MangaItem.removed_at.is_(None))
        absent = []
        for row in db.execute(stmt.execution_options(yield_per=500)):
            if Path(row.file_path) not in seen:
                absent.append(row.id)
        if not absent:
            return 0
        blocked = any(Path(f["path"]).is_relative_to(root) for f in failures)
        count = 0
        changed = set()
        for batch in batched(absent, 300):
            for row in db.scalars(select(MangaItem).where(MangaItem.id.in_(batch))):
                if blocked:
                    status = "unreachable"
                else:
                    try:
                        Path(row.file_path).lstat()
                        status = "pending_verify"
                    except FileNotFoundError:
                        row.missing_scans += 1
                        status = "missing"
                    except OSError:
                        status = "unreachable"
                    else:
                        row.missing_scans = 0
                if status == "unreachable":
                    row.missing_scans = 0
                if row.missing != (status == "missing"):
                    changed.add(duplicate_keys(row))
                row.availability = status
                row.missing = status == "missing"
                count += int(row.missing)
            if changed:
                recompute_duplicates(db, changed)
                changed.clear()
        db.commit()
        return count


def run_shelf_scan(*, roots: Optional[list[str]] = None, force: bool = False, covers_only: bool = False) -> dict:
    """
    全库或局部目录扫描；只有完整、互不重叠的目录扫描才能推进缺失核验。
    """
    with _scan_lock:
        if _scan_state["running"]:
            return {**_scan_state, "error": "已有扫描正在运行"}
        _scan_state.update(running=True, started_at=time.time(), finished_at=None, current_path="",
                           total_discovered=0, scanned=0, skipped=0, added=0, updated=0, corrupt=0,
                           duplicates=0, missing=0, error=None, failures=[])
    failures = []
    try:
        settings = load_manga_settings()
        requested = roots if roots is not None else settings.library_dirs
        targets = sorted({Path(r).resolve() for r in requested if r}, key=lambda p: len(p.parts))
        if not targets:
            raise ValueError("尚未配置漫画书架目录")
        reserved = DOUJIN_ROOT.resolve()
        if any(root.is_relative_to(reserved) or reserved.is_relative_to(root) for root in targets):
            raise ValueError('普通书架不能包含同人志目录，请在同人志页面单独扫描')
        novels = Path(settings.novel_dir).resolve() if settings.novel_dir.strip() else None
        if novels and any(root.is_relative_to(novels) for root in targets):
            raise ValueError('漫画书架不能使用轻小说目录，请在设置中改用不同的目录')
        paths = {}
        scanned_roots = []
        for root in targets:
            if any(root.is_relative_to(parent) for parent in scanned_roots):
                continue
            scanned_roots.append(root)
            base = next((Path(d).resolve() for d in settings.library_dirs if root.is_relative_to(Path(d).resolve())), root)
            entries = discover_manga_entries(root, min_images=settings.ingest_min_images, failures=failures)
            # 轻小说目录可以放在漫画目录下，其中的 EPUB 不应被当成损坏的漫画。
            if novels:
                entries = [entry for entry in entries if not entry.is_relative_to(novels)]
            if base != root and not entries and not failures and is_manga_image_folder(root, min_images=settings.ingest_min_images):
                entries = [root]
            paths.update(dict.fromkeys(entries, base))
        _update_state(total_discovered=len(paths))
        counts = index_paths(paths, force=force, report=_update_state, covers_only=covers_only)
        failures.extend(counts.pop("failures"))
        checkpoint(**counts, total_discovered=len(paths))
        seen = set(paths)
        missing = 0 if covers_only else sum(_verify_absent(root, seen, failures) for root in scanned_roots)
        _update_state(**counts, missing=missing, failures=failures,
                      error=f"{len(failures)} 项扫描异常：{failures[0]['error']}" if failures else None)
    except TaskInterrupted:
        raise
    except Exception as error:
        logger.error(f"漫画书架扫描失败：{error}")
        _update_state(error=str(error), failures=failures)
    finally:
        _update_state(running=False, finished_at=time.time(), current_path="")
    return get_scan_status()
