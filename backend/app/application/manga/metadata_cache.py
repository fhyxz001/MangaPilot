"""按来源、身份范围和查询内容分片的持久缓存，写入失败时仍返回线上结果。"""

import hashlib
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any

from app.application.manga.bangumi import BangumiError, BangumiNotFound
from app.application.manga.settings import get_manga_config_dir
from app.runtime.log import logger

_LOCKS = [Lock() for _ in range(128)]
_DAY = 86400


def _store(path: Path, rows: list[dict[str, Any]]) -> None:
    """同目录原子发布，清理失败写入的临时文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            tmp = Path(handle.name)
            json.dump(rows, handle, ensure_ascii=False, allow_nan=False)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def cached_candidates(
    source: str, key: tuple, fetch: Callable[[], list[dict[str, Any]]], *, detail: bool = False,
) -> list[dict[str, Any]]:
    """
    搜索保留六小时，详情保留七天；上游临时不可用时允许三十天以内的旧结果。

    :param source: 已校验的来源名。
    :param key: 含身份范围的查询键，仅摘要用于文件名。
    :param fetch: 线上加载函数。
    :param detail: 是否缓存单条详情。
    :return: 规范化的候选列表，命中时包含缓存标记。
    """
    digest = hashlib.sha256(json.dumps([1, source, detail, key]).encode()).hexdigest()
    with _LOCKS[int(digest[:2], 16) % len(_LOCKS)]:
        stale = []
        path = None
        try:
            path = get_manga_config_dir() / "manga_metadata" / source / digest[:2] / f"{digest}.json"
            age = time.time() - path.stat().st_mtime
            rows = json.loads(path.read_text(encoding="utf-8"))
            if (0 <= age < 30 * _DAY and isinstance(rows, list) and (not detail or len(rows) == 1)
                    and all(isinstance(r, dict) and r.get("source") == source and r.get("id") and r.get("title") for r in rows)):
                ttl = 7 * _DAY if detail else (21600 if rows else 300)
                if age < ttl:
                    return [dict(row, cache_status="hit") for row in rows]
                stale = rows
        except (OSError, ValueError):
            pass
        try:
            results = fetch()
        except BangumiNotFound:
            raise
        except (BangumiError, OSError):
            if not stale:
                raise
            return [dict(row, cache_status="stale") for row in stale]
        if path:
            try:
                _store(path, results)
            except (OSError, ValueError, TypeError) as error:
                logger.warning(f"写入 {source} 元数据缓存失败：{error}")
        return results
