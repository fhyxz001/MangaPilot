"""
本地漫画任务执行器。持久化排队，单工作线程互斥执行；接口与定时器共用同一入口。
"""

import threading
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.adapters.external.manga_metadata import request_metadata
from app.application.manga.archive import convert_to_cbz
from app.application.manga.comicinfo import comicinfo_from_series_and_item
from app.application.manga.ingest import ingest_source_path, run_qbittorrent_ingest
from app.application.manga.metadata import scrape_unmatched_series
from app.application.manga.metadata_sources import configure_transport
from app.application.manga.progress import TaskInterrupted, checkpoint, progress_hook
from app.application.manga.scanner import index_paths, run_shelf_scan
from app.application.manga.settings import load_manga_settings
from app.db.adapters.manga import recompute_duplicates
from app.db.models.manga import MangaItem, MangaSeries, MangaTask
from app.db.session import SessionFactory
from app.runtime.log import logger

configure_transport(request_metadata)

_gate = threading.Condition()
_worker: threading.Thread | None = None
_stopping = False
_ACTIVE = ("queued", "running", "pausing", "cancelling")


def _convert(item_id: int) -> dict:
    """
    单文件转换只索引实际发布的路径，原文件与既有目标都不做原地修改。
    """
    with SessionFactory() as db:
        item = db.get(MangaItem, item_id)
        if not item or item.missing:
            raise ValueError("漫画条目不存在或已缺失")
        src = Path(item.file_path)
        series = db.get(MangaSeries, item.series_id) if item.series_id else None
        info = {**(item.comicinfo_json or {}), **(comicinfo_from_series_and_item(series, item) if series else {})}
    settings = load_manga_settings()
    if settings.storage_policy == "original":
        raise ValueError("原始收藏模式下禁止转换")
    preferred = src.with_suffix(".cbz") if src.is_file() else src.parent / f"{src.name}.cbz"
    outputs = []
    ok, message, pages = convert_to_cbz(src, preferred, comicinfo=info or None, published=outputs)
    if not ok:
        raise ValueError(message)
    dest = outputs[0].resolve()
    checkpoint(stage="indexing", dest=str(dest))
    root = next((Path(r).resolve() for r in settings.library_dirs if dest.is_relative_to(Path(r).resolve())), dest.parent)
    result = index_paths({dest: root}, force=True)
    if result["failures"] or result["corrupt"]:
        raise ValueError(f"已生成 {dest.name}，但索引失败：{result['failures']}")
    return {"dest": str(dest), "page_count": pages, "message": message}


def _dispatch(kind: str, payload: dict) -> dict:
    """
    按白名单分派已校验的任务参数。
    """
    if kind in {"scan", "cover"}:
        return run_shelf_scan(**payload, covers_only=kind == "cover")
    if kind == "follow":
        from app.startup.composition.manga_follow import check

        return check(**payload)
    if kind == "scrape":
        return scrape_unmatched_series(**payload)
    if kind == "ingest":
        if payload.get("source_path"):
            return ingest_source_path(**{**payload, "source_path": Path(payload["source_path"])})
        return run_qbittorrent_ingest(**payload)
    if kind == "convert":
        return _convert(**payload)
    if kind == "duplicate":
        with SessionFactory() as db:
            total = recompute_duplicates(db)
            db.commit()
            return {"duplicates": total}
    if kind == "transfer115":
        from app.application.manga.u115_transfer import run_transfer

        return run_transfer(payload)
    if kind == "index115":
        from app.application.manga.u115_index import run_index_sync

        return run_index_sync(**payload)
    if kind == "suwayomi":
        from app.startup.composition.manga_suwayomi import run_import

        return run_import(payload)
    if kind == "tracker":
        from app.startup.composition.manga_tracker import run_sync

        return run_sync(payload["owner"], payload.get("sid"))
    if kind == "backup":
        from app.startup.composition.manga_backup import run_backup

        return run_backup()
    if kind == "bangumi_archive":
        from app.application.manga.bangumi_archive import sync_bangumi_archive

        return sync_bangumi_archive(local_path=str(payload.get("local_path") or ""))
    raise ValueError("不支持的任务类型")


def _execute(task_id: int, kind: str, payload: dict) -> None:
    """
    检查点之间的工作不可抢占，避免中途打断文件发布或数据库事务。
    """
    def report(data: dict) -> None:
        """
        单独短事务发布进度，检查用户控制请求。
        """
        with _gate, SessionFactory() as db:
            task = db.get(MangaTask, task_id)
            if task.status in {"pausing", "cancelling"} or _stopping:
                raise TaskInterrupted()
            task.progress = data
            db.commit()

    token = progress_hook.set(report)
    result = None
    error = None
    status = "completed"
    try:
        checkpoint(stage="starting")
        result = _dispatch(kind, payload)
        if kind in {"scan", "ingest", "scrape"} and not result.get("error"):
            # 文件变更已提交，分类失败只记录警告，不重放已完成的入库任务。
            from app.startup.composition.manga_rules import run_rules

            try:
                result["classification"] = run_rules()
            except Exception as exc:
                logger.warning(f"漫画自动分类未完成：{exc}")
                result["classification"] = {"warning": "分类失败，请在版本与分类中核对规则"}
        error = result.get("error")
        if result.get("status") == "failed" or result.get("failed"):
            error = result.get("message") or "有入库单元失败，详见入库历史"
        if result.get("status") == "skipped_unsupported":
            status = "skipped"
        if error:
            status = "failed"
    except TaskInterrupted:
        status = "interrupted"
    except Exception as exc:
        logger.error(f"漫画任务 {task_id} 失败：{exc}")
        error, status = str(exc), "failed"
    finally:
        progress_hook.reset(token)
    with _gate, SessionFactory() as db:
        task = db.get(MangaTask, task_id)
        if status == "interrupted":
            status = {"pausing": "paused", "cancelling": "cancelled"}.get(task.status, "queued")
        task.status, task.error = status, error
        if result is not None:
            task.progress = result
        db.commit()
        _gate.notify_all()


def _drain() -> None:
    """
    以持久化 ID 顺序出队。空闲时退出，避免常驻轮询。
    """
    global _worker
    try:
        while True:
            with _gate, SessionFactory() as db:
                task = db.scalar(select(MangaTask).where(MangaTask.status == "queued").order_by(MangaTask.id).limit(1))
                if not task or _stopping:
                    _worker = None
                    return
                task.status = "running"
                args = task.id, task.kind, dict(task.payload)
                db.commit()
            _execute(*args)
    finally:
        with _gate:
            if _worker is threading.current_thread():
                _worker = None
            _gate.notify_all()


def _wake() -> None:
    """
    在条件锁内唤醒唯一的工作线程。
    """
    global _worker
    if _worker is None and not _stopping:
        _worker = threading.Thread(target=_drain, name="manga-queue", daemon=True)
        _worker.start()


def submit(kind: str, payload: dict, *, wait: bool = False) -> dict[str, Any]:
    """
    相同活动请求复用任务；同步旧接口等待结果，后台请求只返回任务号。
    """
    with _gate:
        if _stopping:
            raise RuntimeError("漫画任务服务正在停止")
        with SessionFactory() as db:
            active = db.scalars(select(MangaTask).where(MangaTask.kind == kind, MangaTask.status.in_(_ACTIVE)))
            task = next((row for row in active if row.payload == payload), None)
            if task is None:
                task = MangaTask(kind=kind, payload=payload, status="queued")
                db.add(task)
                db.flush()
            task_id = task.id
            db.commit()
        _wake()
        if not wait:
            return {"running": True, "task_id": task_id}
        while True:
            with SessionFactory() as db:
                task = db.get(MangaTask, task_id)
                if task.status not in _ACTIVE:
                    return {**(task.progress or {}), "task_id": task_id, "error": task.error,
                            "task_status": task.status}
                if _worker is None:
                    raise RuntimeError("任务已中断，请在任务中心恢复")
            _gate.wait(timeout=5)


def task_status(kind: str, fallback: dict) -> dict:
    """
    将排队窗口也视为运行中，避免客户端在工作线程启动前停止轮询。
    """
    with SessionFactory() as db:
        task = db.scalar(select(MangaTask).where(MangaTask.kind == kind, MangaTask.status.in_(_ACTIVE))
                         .order_by(MangaTask.id).limit(1))
        if task:
            return {**fallback, **(task.progress or {}), "task_id": task.id, "running": True, "error": None}
        return fallback


def control(task_id: int, action: str) -> None:
    """
    暂停、继续、取消或重新排队。重试保留原失败记录，不重放强制创建副本指令。
    """
    with _gate, SessionFactory() as db:
        task = db.get(MangaTask, task_id)
        if not task:
            raise ValueError("任务不存在")
        transitions = {
            "pause": {"queued": "paused", "running": "pausing"},
            "resume": {"paused": "queued"},
            "cancel": {"queued": "cancelled", "paused": "cancelled", "running": "cancelling", "pausing": "cancelling"},
        }
        if action == "retry" and task.status in {"failed", "cancelled", "skipped"}:
            payload = {k: v for k, v in task.payload.items() if k != "create_copy"}
            db.add(MangaTask(kind=task.kind, payload=payload, status="queued"))
        elif task.status in transitions.get(action, {}):
            task.status = transitions[action][task.status]
            if task.status == "queued" and task.payload.get("create_copy"):
                task.payload = {**task.payload, "create_copy": False}
        else:
            raise ValueError("任务状态已变化，请刷新后重试")
        db.commit()
        _wake()
        _gate.notify_all()


def recover() -> None:
    """
    启动时恢复未完成的幂等任务，断电时的显式副本请求需人工决定是否重试。
    """
    global _stopping
    with _gate, SessionFactory() as db:
        _stopping = False
        for row in db.scalars(select(MangaTask).where(MangaTask.status.in_(_ACTIVE))):
            row.status = {"pausing": "paused", "cancelling": "cancelled"}.get(row.status, "queued")
            if row.payload.get("create_copy") and row.status == "queued":
                row.status, row.error = "failed", "副本任务中断，请先核实已生成的文件"
        db.commit()
        _wake()


def stop() -> None:
    """
    停止出队并给当前批次留出收尾时间，未完成任务由下一次启动恢复。
    """
    global _stopping
    with _gate:
        _stopping = True
        worker = _worker
    if worker:
        worker.join(timeout=10)
