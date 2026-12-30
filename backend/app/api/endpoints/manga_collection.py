"""漫画收藏工具：封面、带校验的元数据备份和选择性批量操作。"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Literal
from uuid import uuid4

from fastapi import Depends, HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session, load_only

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.reader import ReaderError, read_book
from app.application.manga.settings import get_cover_cache_dir
from app.db.adapters.manga import METADATA_FIELDS
from app.db.models.manga import MangaHistory, MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.schemas.response import Response

router = ResponseAPIRouter(prefix="/collection", dependencies=[Depends(get_current_active_superuser)])
_VERSION = "mangapilot.metadata.v1"
_LIMIT = 64 * 1024 * 1024
_ACTION = {"restore": "还原备份", "edit": "批量编辑", "undo": "撤销操作", "cover": "更换封面", "repair": "修复封面"}
Status = Literal["unknown", "ongoing", "completed", "hiatus", "cancelled"]


class Strict(BaseModel):
    """不接受未知字段或隐式类型转换。"""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, str_max_length=1000000)


class Scope(Strict):
    """空列表表示没有选择；省略范围时读取全部系列。"""

    series_ids: list[int] | None = None


class Metadata(Strict):
    """可移植字段白名单，不包含文件路径、凭据和任务信息。"""

    title: str = Field(min_length=1, max_length=512)
    title_zh: str | None = Field(max_length=512)
    title_ja: str | None = Field(max_length=512)
    title_en: str | None = Field(max_length=512)
    aliases: list[str] | None
    authors: list[str] | None
    circles: list[str] | None
    tags: list[str] | None
    status: Status
    publisher: str | None = Field(max_length=256)
    year: int | None = Field(ge=0, le=9999)
    summary: str | None
    rating: float | None = Field(ge=0, le=10)
    language: str | None = Field(max_length=32)
    metadata_source: str | None = Field(max_length=64)
    metadata_id: str | None = Field(max_length=128)
    metadata_locked: bool


class Entry(Strict):
    """备份的系列身份和元数据。"""

    id: int = Field(gt=0)
    created: float
    data: Metadata


class Archive(Strict):
    """包含版本、导出时间和系列列表的备份正文。"""

    format: Literal["mangapilot.metadata.v1"]
    created: int
    entries: list[Entry] = Field(min_length=1)


class Backup(Strict):
    """正文保留原始字符串，避免浏览器二次编码改变时间戳精度。"""

    content: str = Field(max_length=_LIMIT)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Operation(Scope):
    """先预览，应用时必须提交预览摘要及明确选择的系列 ID。"""

    action: Literal["restore", "edit", "undo"]
    backup: Backup | None = None
    batch: str = Field(default="", max_length=32)
    tags: list[str] = Field(default_factory=list, max_length=100)
    tag_mode: Literal["add", "remove", "replace"] = "add"
    status: Status | None = None
    locked: bool | None = None
    allow_locked: bool = False
    selected: list[int] = Field(default_factory=list)
    token: str = ""


class Cover(Strict):
    """手动封面可选本系列中的指定页、上传图片或解除自定义保护。"""

    series_id: int
    version: str
    item_id: int | None = None
    page: int = Field(default=1, ge=1)
    image: str | None = Field(default=None, max_length=14_000_000)
    automatic: bool = False


def _json(data: Any) -> str:
    """返回稳定的 UTF-8 JSON。"""
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _digest(value: str) -> str:
    """用于检测备份损坏、过期预览及并发修改。"""
    return hashlib.sha256(value.encode()).hexdigest()


def _snapshot(row: MangaSeries) -> dict:
    """与系列修改历史共用字段约定。"""
    return {k: getattr(row, k) for k in METADATA_FIELDS}


def _version(row: MangaSeries) -> str:
    """防止旧页面覆盖新索引或 ID 被复用后的记录。"""
    return _digest(_json([row.id, row.created_at, row.updated_at, _snapshot(row)]))


def _rows(db: Session, scope: Scope) -> dict[int, MangaSeries]:
    """范围始终由服务端查询，不从客户端接收系列内容。"""
    stmt = select(MangaSeries).order_by(MangaSeries.id)
    if scope.series_ids is not None:
        stmt = stmt.where(MangaSeries.id.in_(scope.series_ids))
    return {s.id: s for s in db.scalars(stmt)}


def _commit_change(db: Session, row: MangaSeries, values: dict, action: str, batch: str) -> None:
    """同事务记录前像和预期后像，任一行版本冲突则回滚整个选择集。"""
    before = _snapshot(row)
    now = time.time()
    values = {**values, "metadata_updated_at": now}
    changed = db.execute(update(MangaSeries).where(
        MangaSeries.id == row.id, MangaSeries.created_at == row.created_at,
        MangaSeries.updated_at == row.updated_at, MangaSeries.metadata_updated_at == row.metadata_updated_at,
        MangaSeries.cover_path == row.cover_path, MangaSeries.metadata_locked == row.metadata_locked,
    ).values(**values, updated_at=now).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise HTTPException(409, f"《{row.title}》已变化，请重新预览")
    after = _digest(_json([row.created_at, {**before, **values}]))
    db.add(MangaHistory(series_id=row.id, action=_ACTION[action], snapshot={
        **before, "_collection": {"batch": batch, "after": after},
    }))


@router.post("/series", summary="列出管理范围内的漫画系列")
def series(scope: Scope) -> Response[list[dict]]:
    """轻量系列清单，不读取卷册及简介。"""
    with SessionFactory() as db:
        stmt = select(MangaSeries).options(load_only(
            MangaSeries.id, MangaSeries.title, MangaSeries.title_zh, MangaSeries.metadata_locked,
            MangaSeries.cover_path, MangaSeries.status, MangaSeries.tags,
        )).order_by(MangaSeries.title, MangaSeries.id)
        if scope.series_ids is not None:
            stmt = stmt.where(MangaSeries.id.in_(scope.series_ids))
        return Response(success=True, data=[{
            "id": s.id, "title": s.title_zh or s.title, "status": s.status, "locked": s.metadata_locked,
            "custom": (s.cover_path or "").startswith("custom-"), "cover": s.cover_path, "tags": s.tags or [],
        } for s in db.scalars(stmt)])


@router.post("/backup", summary="导出所选系列元数据")
def backup(scope: Scope) -> Response[Backup]:
    """只导出还原接口可接受的数据。"""
    with SessionFactory() as db:
        entries = [{"id": s.id, "created": s.created_at, "data": {k: getattr(s, k) for k in Metadata.model_fields}}
                   for s in _rows(db, scope).values()]
    if not entries:
        raise HTTPException(400, "请先选择系列")
    try:
        archive = Archive(format=_VERSION, created=int(time.time()), entries=entries)
        content = _json(archive.model_dump())
    except (ValidationError, ValueError) as exc:
        raise HTTPException(422, "存在异常元数据，请检查所选系列的状态、年份或评分") from exc
    if len(content.encode()) > _LIMIT:
        raise HTTPException(413, "备份较大，请分批选择系列")
    return Response(success=True, data=Backup(content=content, sha256=_digest(content)))


def _restore(req: Operation, rows: dict) -> tuple[dict, list, int]:
    """优先核对 ID 与建档时间；迁移后仅接受唯一外部绑定，不单凭标题猜测。"""
    if not req.backup or _digest(req.backup.content) != req.backup.sha256:
        raise HTTPException(422, "备份校验失败，文件可能已损坏")
    try:
        archive = Archive.model_validate_json(req.backup.content)
    except ValidationError as exc:
        raise HTTPException(422, "备份版本、字段或数值不符合要求") from exc
    by_source: dict[tuple, list] = {}
    for row in rows.values():
        if row.metadata_id and row.metadata_source:
            by_source.setdefault((row.metadata_source, row.metadata_id), []).append(row)
    targets, skipped, seen = {}, [], set()
    for entry in archive.entries:
        if entry.id in seen or not entry.data.title.strip() or "\\u0000" in _json(entry.data.model_dump()):
            raise HTTPException(422, "备份中存在重复 ID、空标题或非法字符")
        seen.add(entry.id)
        row = rows.get(entry.id)
        if not row or row.created_at != entry.created:
            candidates = by_source.get((entry.data.metadata_source, entry.data.metadata_id), [])
            if len(candidates) != 1:
                skipped.append(entry.data.title)
                continue
            row = candidates[0]
        if row.id in targets:
            raise HTTPException(422, "多个备份条目对应同一系列，请核对原库绑定")
        targets[row.id] = entry.data.model_dump()
    return targets, skipped, archive.created


def _targets(db: Session, req: Operation, rows: dict) -> tuple[dict, list, int]:
    """计算目标值，并对撤销批次逐系列核对操作后状态。"""
    if req.action == "restore":
        return _restore(req, rows)
    targets, skipped = {}, []
    if req.action == "undo":
        if not re.fullmatch(r"[0-9a-f]{32}", req.batch):
            raise HTTPException(400, "请选择撤销批次")
        stmt = select(MangaHistory).where(MangaHistory.snapshot["_collection"]["batch"].as_string() == req.batch)
        for h in db.scalars(stmt):
            row = rows.get(h.series_id)
            if not row or _digest(_json([row.created_at, _snapshot(row)])) != h.snapshot["_collection"]["after"]:
                skipped.append(h.snapshot.get("title", "已移除系列"))
                continue
            targets[row.id] = {k: h.snapshot[k] for k in METADATA_FIELDS}
        return targets, skipped, 0
    tags = list(dict.fromkeys(t.strip() for t in req.tags if t.strip()))
    if any(len(t) > 120 or "\x00" in t for t in tags):
        raise HTTPException(422, "单个标签最长 120 字符且不可含空字符")
    for row in rows.values():
        changes = {}
        if tags or req.tag_mode == "replace":
            old = row.tags or []
            changes["tags"] = (tags if req.tag_mode == "replace" else [t for t in old if t not in tags]
                               if req.tag_mode == "remove" else list(dict.fromkeys([*old, *tags])))
        if req.status is not None:
            changes["status"] = req.status
        if req.locked is not None:
            changes["metadata_locked"] = req.locked
        targets[row.id] = changes
    return targets, skipped, 0


def _plan(db: Session, req: Operation) -> tuple[dict, dict]:
    """生成差异和绑定当前版本的计划摘要，不对库执行写入。"""
    rows = _rows(db, req)
    targets, skipped, created = _targets(db, req, rows)
    preview, changes = [], {}
    for sid, target in targets.items():
        row = rows[sid]
        fields = {k: v for k, v in target.items() if getattr(row, k) != v and k != "metadata_updated_at"}
        if not fields:
            continue
        if row.metadata_locked and not req.allow_locked and req.action != "undo" and set(fields) != {"metadata_locked"}:
            skipped.append(row.title)
            continue
        preview.append({"id": sid, "title": row.title_zh or row.title, "version": _version(row), "locked": row.metadata_locked,
                        "diff": {k: [getattr(row, k), v] for k, v in fields.items()}})
        if req.action == "restore" and ("metadata_id" in fields or "metadata_source" in fields):
            fields.update(scrape_status="matched" if target.get("metadata_id") else "pending", scrape_error=None, next_retry_at=None)
        changes[sid] = (row, fields)
    token = _digest(_json([req.action, req.batch, req.backup.sha256 if req.backup else "", preview]))
    return {"token": token, "rows": preview, "skipped": skipped, "created": created}, changes


@router.post("/preview", summary="校验并预览备份恢复、批量编辑或撤销")
def preview(req: Operation) -> Response[dict]:
    """返回逐字段前后值，略过未改变的系列。"""
    with SessionFactory() as db:
        return Response(success=True, data=_plan(db, req)[0])


@router.post("/apply", summary="应用勾选的元数据变更")
def apply(req: Operation) -> Response[dict]:
    """重新生成计划，禁止应用过期或越界的选择。"""
    batch = uuid4().hex
    with SessionFactory() as db:
        plan, changes = _plan(db, req)
        selected = set(req.selected)
        if req.token != plan["token"] or not selected or not selected.issubset(changes):
            raise HTTPException(409, "选择为空或预览已过期，请重新预览")
        for sid in sorted(selected):
            row, values = changes[sid]
            _commit_change(db, row, values, req.action, batch)
        db.commit()
    return Response(success=True, data={"batch": batch, "count": len(selected)})


@router.post("/history", summary="最近可核对的收藏操作批次")
def history(scope: Scope) -> Response[list[dict]]:
    """只返回当前范围的批次，不在列表传输历史全文。"""
    from sqlalchemy import func
    key = MangaHistory.snapshot["_collection"]["batch"].as_string()
    recent = func.max(MangaHistory.created_at)
    stmt = select(key, MangaHistory.action, recent, func.count()).where(key.is_not(None))
    if scope.series_ids is not None:
        stmt = stmt.where(MangaHistory.series_id.in_(scope.series_ids))
    stmt = stmt.group_by(key, MangaHistory.action).order_by(recent.desc()).limit(40)
    with SessionFactory() as db:
        return Response(success=True, data=[{"batch": k, "action": a, "created": t, "count": n} for k, a, t, n in db.execute(stmt)])


def _items(sid: int):
    """按卷话顺序选择当前系列中可读取的卷册。"""
    return select(MangaItem).where(
        MangaItem.series_id == sid, MangaItem.removed_at.is_(None), MangaItem.missing.is_(False),
        MangaItem.is_corrupt.is_(False), MangaItem.availability == "available",
    ).order_by(MangaItem.volume_no.asc().nullslast(), MangaItem.chapter_no.asc().nullslast(), MangaItem.id)


@router.get("/cover/{sid}", summary="可提取封面的卷册")
def pages(sid: int) -> Response[dict]:
    """只公开条目编号、文件名与页数。"""
    with SessionFactory() as db:
        row = db.get(MangaSeries, sid)
        if not row:
            raise HTTPException(404, "系列已移除")
        return Response(success=True, data={"version": _version(row), "items": [
            {"id": i.id, "name": i.file_name, "pages": i.page_count} for i in db.scalars(_items(sid))]})


def _jpeg(raw: bytes) -> bytes:
    """按实际格式解码、限制像素、校正方向并重新生成干净的 JPEG 缩略图。"""
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 48_000_000:
                raise ValueError("图片分辨率过高")
            image.thumbnail((1200, 1800))
            out = io.BytesIO()
            ImageOps.exif_transpose(image).convert("RGB").save(out, "JPEG", quality=90, optimize=True)
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError, UnidentifiedImageError) as exc:
        raise HTTPException(422, "图片无效或超过 4800 万像素") from exc


def _valid_cover(name: str | None) -> bool:
    """缺图、缓存文件丢失及损坏均可修复。"""
    if not name or Path(name).name != name:
        return False
    path = get_cover_cache_dir() / name
    try:
        if path.is_symlink() or not path.is_file():
            return False
        with Image.open(path) as image:
            image.verify()
        return True
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False


def _cover(req: Cover, batch: str, repair: bool = False) -> str:
    """在数据库事务外处理图像，落盘后乐观核对原版本。"""
    with SessionFactory() as db:
        row = db.get(MangaSeries, req.series_id)
        if not row:
            raise HTTPException(404, "系列已移除")
        if repair and (row.metadata_locked or (row.cover_path or "").startswith("custom-")):
            return "protected"
        current, version = row.cover_path, _version(row)
        if not repair and req.version != version:
            raise HTTPException(409, "系列已更新，请刷新后重试")
        stmt = _items(row.id)
        if req.item_id is not None:
            stmt = stmt.where(MangaItem.id == req.item_id)
        paths = [i.file_path for i in db.scalars(stmt.limit(4 if repair or req.automatic else 1))]
    if repair and _valid_cover(current):
        return "normal"
    if req.image is not None:
        try:
            data = _jpeg(base64.b64decode(req.image, validate=True))
        except ValueError as exc:
            raise HTTPException(422, "图片编码无效") from exc
    else:
        if not req.automatic and not req.item_id:
            raise HTTPException(422, "请选择卷册或上传图片")
        for path in paths:
            try:
                data = _jpeg(read_book(path, req.page)[1])
                break
            except (HTTPException, ReaderError):
                continue
        else:
            raise HTTPException(422, "未找到可读页面，请检查卷册和页码")
    prefix = "auto" if req.automatic else "custom"
    name = f"{prefix}-{req.series_id}-{hashlib.sha256(data).hexdigest()}.jpg"
    target = get_cover_cache_dir() / name
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(data)
    try:
        os.replace(tmp.name, target)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    with SessionFactory() as db:
        row = db.get(MangaSeries, req.series_id)
        if not row or version != _version(row):
            raise HTTPException(409, "系列已更新，请刷新后重试")
        if name != current:
            _commit_change(db, row, {"cover_path": name}, "repair" if repair else "cover", batch)
            db.commit()
    return "updated"


@router.post("/cover", summary="使用上传图片或指定漫画页面作为封面")
def cover(req: Cover) -> Response[dict]:
    """自定义封面独立保护；恢复自动时重新提取首卷首图。"""
    if req.automatic and (req.image is not None or req.item_id is not None or req.page != 1):
        raise HTTPException(422, "自动封面仅使用首张图片")
    return Response(success=True, data={"status": _cover(req, uuid4().hex)})


@router.post("/repair", summary="分批修复缺失封面，跳过自定义及已锁定系列")
def repair(scope: Scope) -> Response[list[dict]]:
    """每次最多十个系列，单卷失败不影响其他系列。"""
    if not scope.series_ids or len(scope.series_ids) > 10:
        raise HTTPException(422, "每批请选择 1 至 10 部漫画")
    batch = uuid4().hex
    results = []
    for sid in dict.fromkeys(scope.series_ids):
        try:
            status = _cover(Cover(series_id=sid, version="", automatic=True), batch, repair=True)
            results.append({"id": sid, "status": status})
        except (HTTPException, OSError) as exc:
            results.append({"id": sid, "status": "failed", "error": exc.detail if isinstance(exc, HTTPException) else "封面写入失败"})
    return Response(success=True, data=results)
