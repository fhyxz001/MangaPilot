"""漫画文件批量整理：服务端生成计划，校验后排他发布，按历史批次反向执行。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.settings import load_manga_settings
from app.db.models.manga import MangaHistory, MangaIngestRecord, MangaItem, MangaSeries, MangaTask
from app.db.session import SessionFactory
from app.schemas.response import Response
from app.startup.composition.manga import _gate

router = ResponseAPIRouter()
_lock = threading.Lock()
_ACTION = "批量重命名"
_TOKEN = re.compile(r"\{(series|title|author|year|number_label|volume|chapter|translator|original|id)(?::0?([1-8])d?)?\}")
_INVALID = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.I)


class RenameRequest(BaseModel):
    """空系列列表表示全库；撤销只接受历史批号，不接收客户端路径。"""

    series_ids: list[int] = Field(default_factory=list, description="系列范围")
    template: str = Field(default="{series} - {number_label}", min_length=1, max_length=240, description="文件名模板")
    folder: str = Field(default="", max_length=240, description="相对书库根目录的模板，留空保持原目录")
    undo: str = Field(default="", pattern=r"^(?:[0-9a-f]{32})?$", description="待撤销批号")
    token: str = Field(default="", description="预览摘要，执行时必填")


def _key(path: Path) -> str:
    """保守处理不同文件系统的大小写和 Unicode 差异。"""
    return unicodedata.normalize("NFC", str(path)).casefold()


def _render(part: str, values: dict[str, Any]) -> str:
    """仅展开白名单占位符，缺失值不猜测。"""
    def expand(match: re.Match) -> str:
        name, width = match.groups()
        value = values[name]
        if value is None or not str(value).strip():
            raise ValueError(f"缺少 {name}")
        text = f"{value:g}" if isinstance(value, float) else str(value)
        if width:
            if name not in ("volume", "chapter", "id"):
                raise ValueError("仅卷、话和 ID 可补零")
            integer, dot, fraction = text.partition(".")
            text = integer.zfill(int(width)) + dot + fraction
        return _INVALID.sub("_", text)

    name = _TOKEN.sub(expand, part).strip().rstrip(". ")
    if not name or name.startswith(".") or _RESERVED.match(name) or len(name.encode()) > 240:
        raise ValueError("名称无效、隐藏或过长")
    return name


def _stamp(path: Path) -> list[int]:
    """记录文件身份和变更信号；拒绝链接替换。"""
    if path.is_symlink() or not path.is_file():
        raise ValueError("仅整理普通文件")
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_nlink]


def _sidecars(path: Path) -> list[Path]:
    """兼容独立与同名两种 XML。"""
    return [path.with_name(f"{base}.ComicInfo.xml") for base in (path.name, path.stem)]


def _history(db: Session, batch: str) -> list[MangaHistory]:
    """读取指定批次的未撤销快照。"""
    return list(db.scalars(select(MangaHistory).where(
        MangaHistory.action == _ACTION, MangaHistory.snapshot["batch"].as_string() == batch,
    )))


def _plan(db: Session, req: RenameRequest) -> tuple[dict, list, list]:
    """同时核对索引、下载源、文件状态、边车和同批次目标冲突。"""
    settings = load_manga_settings()
    roots = sorted({Path(p).resolve() for p in [*settings.library_dirs, settings.ingest_library_dir]
                    if p.strip() and Path(p).is_dir()}, key=lambda p: len(p.parts), reverse=True)
    if not roots:
        raise HTTPException(400, "请先配置可访问的漫画库根目录")
    parts = req.folder.strip().split("/") if req.folder.strip() else []
    for part in [*parts, req.template]:
        literal = _TOKEN.sub("", part)
        if not part.strip() or part.strip() in (".", "..") or _INVALID.search(literal) or re.search(r"[{}]", literal):
            raise HTTPException(400, "模板含未知变量、非法字符或无效目录")
    history = _history(db, req.undo) if req.undo else []
    reverse = {r["id"]: r for h in history for r in h.snapshot["rows"]}
    if req.undo and not reverse:
        raise HTTPException(409, "批次不存在或已撤销")
    records = list(db.scalars(select(MangaIngestRecord)))
    sources = {Path(rec.source_path).resolve() for rec in records if rec.source_path}
    if settings.local_path_prefix.strip():
        sources.add(Path(settings.local_path_prefix).resolve())
    published = {p for rec in records for p in rec.target_paths or []}
    indexed = {Path(p) for p in db.scalars(select(MangaItem.file_path))}
    occupied = {_key(p) for p in indexed}
    protected = {_key(p) for p in sources}
    stems = Counter(_key(p.with_suffix("")) for p in indexed)
    stmt = select(MangaItem, MangaSeries).join(MangaSeries, MangaSeries.id == MangaItem.series_id)
    if reverse:
        stmt = stmt.where(MangaItem.id.in_(reverse))
    else:
        stmt = stmt.where(MangaItem.removed_at.is_(None))
        if req.series_ids:
            stmt = stmt.where(MangaSeries.id.in_(req.series_ids))
    rows, ready = [], []
    targets = Counter()
    for item, series in db.execute(stmt.order_by(MangaItem.id)):
        src = Path(item.file_path)
        row = {"id": item.id, "source": str(src), "target": "", "status": "blocked", "reason": ""}
        rows.append(row)
        try:
            if settings.storage_policy == "original":
                raise ValueError("原始收藏仅索引")
            if item.file_format == "folder":
                raise ValueError("图片目录保留原位")
            if item.missing or item.removed_at or item.availability != "available" or item.is_corrupt:
                raise ValueError("缺失、异常或待核验")
            root = next((r for r in roots if src.is_relative_to(r)), None)
            if not root or src.resolve(strict=True) != src or src == root:
                raise ValueError("库外路径或符号链接")
            stamp = _stamp(src)
            if stamp[2:4] != [item.file_size, item.mtime_ns]:
                raise ValueError("文件已变化，请先扫描")
            if (settings.storage_policy == "seed" or stamp[-1] > 1) and str(src) not in published:
                raise ValueError("保种保护：不是已确认入库的目标文件")
            if reverse:
                old = reverse[item.id]
                if old["target"] != str(src) or old["series"] != series.id:
                    raise ValueError("条目路径或归属已变化")
                dst = Path(old["source"])
            else:
                label = item.number_label
                if not label and item.chapter_no is not None:
                    label = f"第{item.chapter_no:g}话"
                if not label and item.volume_no is not None:
                    label = f"第{item.volume_no:g}卷"
                values = dict(series=series.title_zh or series.title, title=item.title, author="、".join(series.authors or []),
                              year=series.year, number_label=label, volume=item.volume_no, chapter=item.chapter_no,
                              translator=item.translator, original=src.stem, id=item.id)
                parent = root.joinpath(*(_render(p, values) for p in parts)) if parts else src.parent
                dst = parent / (_render(req.template, values) + src.suffix)
            row["target"] = str(dst)
            if str(src) == str(dst):
                row.update(status="same", reason="无需变更")
                continue
            if not dst.is_relative_to(root) or dst.parent.resolve() != dst.parent or len(str(dst)) > 2048:
                raise ValueError("目标超出书库、路径过长或包含链接")
            if any(_key(p) in protected for path in (src, dst) for p in (path, *path.parents)):
                raise ValueError("保种保护：下载源路径")
            parent = dst.parent
            while not parent.exists():
                parent = parent.parent
            if not parent.is_dir() or parent.stat().st_dev != stamp[0]:
                raise ValueError("目录不可用或跨文件系统")
            if _key(dst) in occupied or os.path.lexists(dst):
                raise ValueError("目标文件或索引已存在")
            moves = [(src, dst, stamp)]
            for i, (a, b) in enumerate(zip(_sidecars(src), _sidecars(dst))):
                if os.path.lexists(b):
                    raise ValueError("目标 XML 已存在")
                if os.path.lexists(a):
                    if i and (stems[_key(src.with_suffix(""))] > 1 or stems[_key(dst.with_suffix(""))]):
                        raise ValueError("同名 XML 存在共享风险")
                    moves.append((a, b, _stamp(a)))
            stamps = [s for _, _, s in moves]
            if reverse and (stamps != old["stamps"] or [str(a) for a, _, _ in moves] != old["files"]):
                raise ValueError("文件或 XML 已变更")
            row.update(status="ready", reason="含 XML" if len(moves) > 1 else "可执行")
            # 用户选择的模板可能不含原系列名；全量重扫时保留原归属，撤销时恢复原标记。
            row.update(stamps=stamps, series=series.id, files=[str(b) for _, b, _ in moves],
                       previous_binding=item.manual_binding,
                       next_binding=old.get("previous_binding", item.manual_binding) if reverse else True)
            ready.append((row, item, series, moves))
            targets.update(_key(p) for p in [dst, *_sidecars(dst)])
        except (OSError, ValueError, RuntimeError) as error:
            row["reason"] = str(error)
    for row, _, _, moves in ready:
        if any(targets[_key(p)] > 1 for p in row["files"]):
            row.update(status="blocked", reason="批内目标重名")
    ready = [entry for entry in ready if entry[0]["status"] == "ready"]
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    public = [{k: r[k] for k in ("id", "source", "target", "status", "reason")} for r in rows]
    return {"rows": public, "token": digest, "count": len(ready), "expected": len(reverse)}, ready, history


def _move(src: Path, dst: Path, stamp: list[int]) -> None:
    """硬链接排他发布后解除旧目录项，既不覆盖目标，也不改写保种内容。"""
    if dst.parent.resolve() != dst.parent:
        raise ValueError("目标目录已变化")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.parent.resolve() != src.parent or dst.parent.resolve() != dst.parent or _stamp(src) != stamp:
        raise ValueError("路径或文件已变化")
    os.link(src, dst)
    try:
        if not src.samefile(dst) or _stamp(dst)[:-1] != stamp[:-1]:
            raise ValueError("文件身份已变化")
        src.unlink()
    except Exception:
        if dst.exists() and dst.samefile(src):
            dst.unlink()
        raise


def _apply(db: Session, ready: list, history: list) -> str:
    """同步索引与入库凭证；提交失败按逆序复原已完成的移动。"""
    batch = uuid4().hex
    grouped = defaultdict(list)
    paths = {}
    now = time.time()
    for row, item, series, moves in ready:
        src, dst, _ = moves[0]
        paths[str(src)] = str(dst)
        grouped[series.id].append(row)
        item.file_path, item.file_name = str(dst), dst.name
        item.manual_binding = row["next_binding"]
        item.updated_at = series.updated_at = now
    if history:
        for h in history:
            h.action = "已撤销重命名"
    else:
        for sid, rows in grouped.items():
            db.add(MangaHistory(series_id=sid, action=_ACTION, snapshot={"batch": batch, "rows": rows}))
    db.flush()
    folders = defaultdict(set)
    for sid, path in db.execute(select(MangaItem.series_id, MangaItem.file_path).where(
        MangaItem.series_id.in_(grouped), MangaItem.removed_at.is_(None), MangaItem.missing.is_(False),
    )):
        folders[sid].add(str(Path(path).parent))
    for sid, parents in folders.items():
        db.get(MangaSeries, sid).folder_path = next(iter(parents)) if len(parents) == 1 else None
    for rec in db.scalars(select(MangaIngestRecord)):
        targets = [paths.get(p, p) for p in rec.target_paths or []]
        receipts = {k: {**v, "path": paths[v["path"]]} if v.get("path") in paths else v
                    for k, v in (rec.fingerprints or {}).items()}
        if targets != (rec.target_paths or []) or receipts != (rec.fingerprints or {}):
            rec.target_paths, rec.fingerprints, rec.updated_at = targets, receipts, now
    db.flush()
    completed = []
    try:
        for _, _, _, moves in ready:
            for src, dst, stamp in moves:
                _move(src, dst, stamp)
                completed.append((dst, src, stamp))
        db.commit()
    except Exception as error:
        failures = []
        for dst, src, stamp in reversed(completed):
            try:
                _move(dst, src, stamp)
            except (OSError, ValueError, RuntimeError):
                failures.append(str(dst))
        detail = f"需人工核对：{', '.join(failures)}" if failures else "已回滚文件变更"
        raise HTTPException(409, f"整理失败，{detail}：{error}") from error
    return batch


@router.post("/rename/preview", summary="预览漫画批量整理或撤销")
def preview(payload: RenameRequest, _: Any = Depends(get_current_active_superuser)) -> Response[dict[str, Any]]:
    """只读生成文件计划。"""
    with SessionFactory() as db:
        return Response(success=True, data=_plan(db, payload)[0])


@router.post("/rename/apply", summary="执行已预览的整理或撤销")
def apply(payload: RenameRequest, _: Any = Depends(get_current_active_superuser)) -> Response[dict[str, Any]]:
    """执行前重新检查冲突，撤销必须整批通过。"""
    with _lock, _gate, SessionFactory() as db:
        if db.scalar(select(MangaTask.id).where(MangaTask.status.in_(["queued", "running", "pausing", "cancelling"])).limit(1)):
            raise HTTPException(409, "漫画任务运行中，请等待任务结束")
        plan, ready, history = _plan(db, payload)
        if not ready or payload.token != plan["token"] or (history and plan["expected"] != len(ready)):
            raise HTTPException(409, "计划已变化或存在撤销冲突，请重新预览")
        batch = _apply(db, ready, history)
        return Response(success=True, data={"count": len(ready), "batch": payload.undo or batch})


@router.get("/rename/history", summary="可撤销的漫画整理批次")
def batches(_: Any = Depends(get_current_active_superuser)) -> Response[list[dict[str, Any]]]:
    """返回最近二十个未撤销批次。"""
    result = {}
    with SessionFactory() as db:
        for entry in db.scalars(select(MangaHistory).where(MangaHistory.action == _ACTION).order_by(MangaHistory.id.desc())):
            batch = entry.snapshot["batch"]
            if len(result) == 20 and batch not in result:
                break
            info = result.setdefault(batch, {"batch": batch, "created_at": entry.created_at, "count": 0})
            info["count"] += len(entry.snapshot["rows"])
    return Response(success=True, data=list(result.values()))
