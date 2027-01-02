"""
Bangumi 条目关联查询与离线 Archive 管理接口，挂载在 `/api/v1/manga` 下。
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from typing import Any, Optional

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.bangumi import (
    BangumiError,
    fetch_bangumi_relations,
    get_bangumi_api_key,
)
from app.application.manga.bangumi_archive import (
    archive_status,
    clear_archive,
    get_archive_relations,
    is_archive_installed,
)
from app.application.manga.settings import get_manga_config_dir, load_manga_settings
from app.db.models.manga import MangaSeries, MangaTask
from app.db.session import SessionFactory
from app.schemas.response import Response as _SchemaResponse
from app.startup.composition.manga import submit

router = ResponseAPIRouter(dependencies=[Depends(get_current_active_superuser)])

_TITLE_CLEAN_RE = re.compile(r"[\s\u3000·・\-_—–:：!！?？,，。.、'\"“”‘’()（）\[\]【】《》<>]+")


class ArchiveSyncRequest(BaseModel):
    """
    触发 Bangumi Archive 导入或更新的请求体。

    :ivar local_path: 可选本地 ``.zip`` 文件或解压目录绝对路径；留空则在线下载最新版本
    """

    local_path: str = Field(default="", max_length=1024, description="本地 Archive 压缩包或目录路径")


def _norm_title(value: Any) -> str:
    """
    规范化作品名，用于关联条目与本地漫画/轻小说书库的保守标题匹配。

    :param value: 原始标题
    :return: 去除标点与空白的小写字符串
    """
    text = str(value or "").strip().lower()
    if not text:
        return ""
    return _TITLE_CLEAN_RE.sub("", text)


def _load_local_novel_series_map() -> dict[str, str]:
    """
    从轻小说独立索引读取在库系列名映射（规范化名 -> 原始系列名）。

    轻小说索引尚未建立时静默返回空映射。

    :return: ``{norm_name: original_series_name}`` 字典
    """
    path = get_manga_config_dir() / "novel-library.sqlite3"
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)) as conn:
            rows = conn.execute(
                "SELECT DISTINCT series FROM books WHERE present = 1 AND series != ''"
            ).fetchall()
            for (series_name,) in rows:
                norm = _norm_title(series_name)
                if norm and norm not in result:
                    result[norm] = str(series_name)
    except sqlite3.Error:
        return {}
    return result


def _load_local_manga_lookup() -> tuple[dict[str, tuple[int, str]], dict[str, tuple[int, str]]]:
    """
    构建本地漫画系列的 Bangumi ID 映射与规范化标题映射。

    :return: ``(by_bgm_id, by_norm_title)`` 二元组
    """
    by_bgm_id: dict[str, tuple[int, str]] = {}
    by_title: dict[str, tuple[int, str]] = {}
    ambiguous: set[str] = set()
    with SessionFactory() as session:
        rows = session.execute(
            select(
                MangaSeries.id,
                MangaSeries.title,
                MangaSeries.title_zh,
                MangaSeries.title_ja,
                MangaSeries.aliases,
                MangaSeries.metadata_source,
                MangaSeries.metadata_id,
            )
        ).all()
    for sid, title, title_zh, title_ja, aliases, meta_src, meta_id in rows:
        display = str(title_zh or title or "")
        if meta_src == "bangumi" and meta_id:
            by_bgm_id[str(meta_id).strip()] = (int(sid), display)
        names = [title, title_zh, title_ja, *(aliases or [])]
        for raw_name in names:
            norm = _norm_title(raw_name)
            if len(norm) < 2:
                continue
            existing = by_title.get(norm)
            if existing is None:
                by_title[norm] = (int(sid), display)
            elif existing[0] != int(sid):
                ambiguous.add(norm)
    for norm in ambiguous:
        by_title.pop(norm, None)
    return by_bgm_id, by_title


def _annotate_local_matches(
    relations: list[dict[str, Any]],
    *,
    current_series_id: int,
) -> list[dict[str, Any]]:
    """
    为关联条目补充本地漫画库与轻小说库的命中信息，方便前端直接跳转阅读。

    :param relations: 归一化后的 Bangumi 关联条目列表
    :param current_series_id: 当前系列 ID（避免匹配回自身）
    :return: 补充本地关联字段后的条目列表
    """
    if not relations:
        return []
    by_bgm_id, by_title = _load_local_manga_lookup()
    novel_map = _load_local_novel_series_map()
    annotated: list[dict[str, Any]] = []
    for item in relations:
        row = dict(item)
        rel_id = str(row.get("id") or "")
        local_match = by_bgm_id.get(rel_id)
        if local_match is None and row.get("type") == 1:
            for candidate_title in (row.get("name_cn"), row.get("name"), row.get("title")):
                norm = _norm_title(candidate_title)
                if norm and norm in by_title:
                    local_match = by_title[norm]
                    break
        if local_match is not None and local_match[0] != current_series_id:
            row["local_series_id"] = local_match[0]
            row["local_series_title"] = local_match[1]
        else:
            row["local_series_id"] = None
            row["local_series_title"] = None

        novel_match: Optional[str] = None
        if row.get("type") == 1:
            for candidate_title in (row.get("name_cn"), row.get("name"), row.get("title")):
                norm = _norm_title(candidate_title)
                if norm and norm in novel_map:
                    novel_match = novel_map[norm]
                    break
        row["local_novel_series"] = novel_match
        row["explore_source"] = "bangumi" if row.get("type") == 1 else None
        annotated.append(row)
    return annotated


@router.get("/series/{series_id}/relations", summary="获取系列的 Bangumi 关联作品（优先离线 Archive）")
def get_series_relations(
    series_id: int,
    refresh: bool = Query(False, description="为 True 时绕过本地 Archive 强制在线查询 Bangumi 接口"),
    include_volumes: bool = Query(False, description="是否包含单行本关联条目"),
) -> _SchemaResponse[dict[str, Any]]:
    """
    查询已绑定 Bangumi ID 的漫画系列的续作、前传、番外、原作与动画化等关联作品，
    并自动标注本地漫画库和轻小说库中已收藏的对应作品。

    :param series_id: 本地漫画系列 ID
    :param refresh: 是否强制在线刷新
    :param include_volumes: 是否保留单行本条目
    :return: 关联作品清单及来源说明
    """
    with SessionFactory() as session:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise HTTPException(status_code=404, detail="漫画系列不存在")
        meta_source = (series.metadata_source or "").strip().lower()
        meta_id = (series.metadata_id or "").strip()

    archive_available = is_archive_installed()
    if meta_source != "bangumi" or not meta_id.isdigit():
        return _SchemaResponse(
            success=True,
            data={
                "bound": False,
                "bangumi_id": None,
                "source": None,
                "archive_available": archive_available,
                "total": 0,
                "volume_count": 0,
                "items": [],
            },
        )

    rows: Optional[list[dict[str, Any]]] = None
    data_source = "archive"
    if not refresh and archive_available:
        rows = get_archive_relations(int(meta_id))

    if rows is None:
        token = get_bangumi_api_key() or load_manga_settings().bangumi_token
        try:
            rows = fetch_bangumi_relations(meta_id, token=token, force_refresh=refresh)
            data_source = "api"
        except BangumiError as error:
            if refresh and archive_available:
                fallback = get_archive_relations(int(meta_id))
                if fallback is not None:
                    rows = fallback
                    data_source = "archive"
                else:
                    raise HTTPException(status_code=502, detail=str(error)) from error
            else:
                raise HTTPException(status_code=502, detail=str(error)) from error

    volume_count = sum(1 for item in rows if item.get("is_volume_edition"))
    filtered = rows if include_volumes else [item for item in rows if not item.get("is_volume_edition")]
    annotated = _annotate_local_matches(filtered, current_series_id=series_id)
    return _SchemaResponse(
        success=True,
        data={
            "bound": True,
            "bangumi_id": meta_id,
            "source": data_source,
            "archive_available": archive_available,
            "total": len(annotated),
            "volume_count": volume_count,
            "items": annotated,
        },
    )


@router.get("/bangumi-archive/status", summary="查询本地 Bangumi Archive 离线库状态")
def get_bangumi_archive_status() -> _SchemaResponse[dict[str, Any]]:
    """
    返回本地 ``bangumi-archive.sqlite3`` 统计及最近一次同步任务进度。
    """
    status = archive_status()
    task_info: Optional[dict[str, Any]] = None
    with SessionFactory() as session:
        latest = session.scalar(
            select(MangaTask)
            .where(MangaTask.kind == "bangumi_archive")
            .order_by(MangaTask.id.desc())
            .limit(1)
        )
        if latest is not None:
            task_info = {
                "id": latest.id,
                "status": latest.status,
                "progress": latest.progress,
                "error": latest.error,
                "created_at": latest.created_at,
                "updated_at": latest.updated_at,
            }
    return _SchemaResponse(success=True, data={**status, "task": task_info})


@router.post("/bangumi-archive/sync", summary="下载或导入 Bangumi Archive 离线库")
def trigger_bangumi_archive_sync(
    payload: ArchiveSyncRequest,
) -> _SchemaResponse[dict[str, Any]]:
    """
    将 Bangumi Archive 导入任务提交到漫画后台单工作线程队列执行。

    :param payload: 可选本地路径；留空时自动从 GitHub 下载最新版本
    :return: 已入队的任务记录
    """
    local_path = payload.local_path.strip()
    task = submit("bangumi_archive", {"local_path": local_path})
    message = "已开始导入本地 Bangumi Archive" if local_path else "已加入 Bangumi Archive 在线同步队列"
    return _SchemaResponse(success=True, message=message, data=task)


@router.delete("/bangumi-archive", summary="移除本地 Bangumi Archive 离线库")
def remove_bangumi_archive() -> _SchemaResponse[dict[str, bool]]:
    """
    删除本地离线数据库文件，不影响已保存的漫画元数据。
    """
    removed = clear_archive()
    return _SchemaResponse(
        success=True,
        message="已清除本地 Bangumi Archive" if removed else "本地尚未导入 Bangumi Archive",
        data={"removed": removed},
    )
