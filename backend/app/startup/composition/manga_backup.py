"""
完整备份与恢复：主库、阅读进度等独立数据、系统设置和可选封面打包为单个归档。

恢复分两步：先在运行中校验并解包到暂存目录，重启时在数据库迁移之前替换；替换前保留当前数据，失败时自动还原。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, set_key

from app.adapters.system.backup.database import PostgreSQLBackupBackend, SQLiteBackupBackend
from app.application.manga.progress import checkpoint
from app.application.manga.settings import (
    MangaSettings,
    get_cover_cache_dir,
    get_manga_config_dir,
    load_manga_settings,
)
from app.db.engine import get_engine
from app.runtime.log import logger
from app.runtime.version import get_app_version

_FORMAT = "mangapilot-full-1"
_NAME = re.compile(r"^mangapilot-full_(\d{8}_\d{6})\.zip$")
_MEMBER = re.compile(r"^(?:database/main\.(?:db|dump)|data/[\w.-]+|settings/app\.env|covers/[\w.-]+)$")
_STAMP = "%Y%m%d_%H%M%S"
_ROOT = "full_backup"
_STAGED = ".restore-staged"
_MARKER = "restore-pending.json"
_RESULT = "restore-result.json"
_ENV = "app.env"
_ENV_COPY = "app.env.before-restore"
_BLOCK = 1024 * 1024
_RESERVED_BYTES = 256 * _BLOCK
_RETRY_SECONDS = 3600
# 这些设置描述当前机器的数据库连接和端口，从其他机器恢复时不能覆盖。
_LOCAL_ENV = re.compile(r"^(?:DB_|CONFIG_DIR$|HOST$|PORT$|NGINX_PORT$|CACHE_BACKEND_)")
_restore_lock = threading.Lock()
_attempted = 0.0


class BackupError(ValueError):
    """
    可直接展示的备份或恢复错误。
    """


def _root() -> Path:
    """
    返回完整备份目录。

    :return: 配置目录下的专用子目录
    """
    path = get_manga_config_dir() / _ROOT
    path.mkdir(parents=True, exist_ok=True)
    return path


def _backend() -> SQLiteBackupBackend | PostgreSQLBackupBackend:
    """
    按活动数据库选择备份实现。

    :return: 主库备份后端
    """
    engine = get_engine()
    return SQLiteBackupBackend(engine) if engine.dialect.name == "sqlite" else PostgreSQLBackupBackend(engine)


def _companions(config: Path) -> list[Path]:
    """
    列出阅读进度、追更、版本、同人志和轻小说等独立数据文件。

    :param config: 配置目录
    :return: 存在的 SQLite 与 JSON 文件
    """
    found = [*config.glob("manga-*.sqlite3"), *config.glob("doujin-*.sqlite3"), *config.glob("novel-*.sqlite3"),
             config / "manga_follow.json"]
    return sorted(path for path in found if path.is_file())


def _snapshot(source: Path, target: Path) -> None:
    """
    生成一致副本；SQLite 使用在线备份接口，避免复制到写入一半的文件。

    :param source: 正在使用的数据文件
    :param target: 副本路径
    """
    if source.suffix != ".sqlite3":
        shutil.copy2(source, target)
        return
    with closing(sqlite3.connect(source, timeout=10)) as origin, closing(sqlite3.connect(target)) as copy:
        origin.backup(copy)
        copy.commit()


def _archive_path(name: str) -> Path:
    """
    按固定命名规则解析备份，拒绝目录跳转。

    :param name: 归档文件名
    :return: 已存在的归档路径
    :raises BackupError: 名称无效或文件不存在
    """
    path = _root() / name
    if not _NAME.fullmatch(name) or not path.is_file() or path.is_symlink():
        raise BackupError("备份文件不存在")
    return path


def _archives() -> list[Path]:
    """
    按创建时间倒序列出完整备份。

    :return: 归档路径
    """
    return sorted((path for path in _root().iterdir() if _NAME.fullmatch(path.name) and path.is_file()),
                  key=lambda path: path.name, reverse=True)


def _created(path: Path) -> datetime:
    """
    从文件名读取创建时间。

    :param path: 符合命名规则的归档
    :return: 本地时间
    """
    match = _NAME.fullmatch(path.name)
    assert match is not None
    return datetime.strptime(match[1], _STAMP)


def _add(archive: zipfile.ZipFile, source: Path, name: str) -> dict[str, Any]:
    """
    边写入边计算摘要，恢复时据此核对每个成员。

    :param archive: 正在写入的归档
    :param source: 本地文件
    :param name: 归档内名称
    :return: 清单条目
    """
    digest, size = hashlib.sha256(), 0
    # 封面已是压缩图片，重复压缩只会拖慢备份。
    method = zipfile.ZIP_STORED if name.startswith("covers/") else zipfile.ZIP_DEFLATED
    info = zipfile.ZipInfo(name, time.localtime()[:6])
    info.compress_type = method
    with source.open("rb") as stream, archive.open(info, "w", force_zip64=True) as output:
        while block := stream.read(_BLOCK):
            digest.update(block)
            size += len(block)
            output.write(block)
    return {"name": name, "size": size, "sha256": digest.hexdigest()}


def create_archive(*, covers: bool) -> Path:
    """
    创建一份完整备份，写完并核验后才以正式名称出现。

    :param covers: 是否包含封面缓存
    :return: 归档路径
    :raises BackupError: 主库快照未通过校验
    """
    config, root, backend = get_manga_config_dir(), _root(), _backend()
    created = datetime.now()
    target = root / f"mangapilot-full_{created.strftime(_STAMP)}.zip"
    partial = target.with_suffix(".partial")
    try:
        with tempfile.TemporaryDirectory(prefix=".building-", dir=root) as temporary:
            work = Path(temporary)
            checkpoint(stage="database", current_title="正在备份主数据库")
            database = work / f"main{backend.suffix}"
            backend.create(database)
            check = backend.verify(database)
            if not check.valid:
                raise BackupError(f"主数据库备份校验失败：{check.detail or check.method}")
            files = [(database, f"database/main{backend.suffix}")]
            for source in _companions(config):
                copy = work / source.name
                _snapshot(source, copy)
                files.append((copy, f"data/{source.name}"))
            if (config / _ENV).is_file():
                files.append((config / _ENV, f"settings/{_ENV}"))
            if covers:
                images = sorted(path for path in get_cover_cache_dir().iterdir() if path.is_file())
                files.extend((path, f"covers/{path.name}") for path in images if _MEMBER.fullmatch(f"covers/{path.name}"))
            entries = []
            with zipfile.ZipFile(partial, "w", allowZip64=True) as archive:
                for index, (source, name) in enumerate(files):
                    if index % 50 == 0:
                        checkpoint(stage="packing", processed=index, total=len(files), current_title=name)
                    entries.append(_add(archive, source, name))
                manifest = {"format": _FORMAT, "created": created.isoformat(timespec="seconds"),
                            "version": get_app_version(), "db_type": backend.db_type, "covers": covers, "files": entries}
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        partial.chmod(0o600)
        os.replace(partial, target)
        return target
    finally:
        partial.unlink(missing_ok=True)


def _upload(path: Path, settings: MangaSettings) -> None:
    """
    上传到 115；同名同大小的文件视为已经上传。

    :param path: 本地归档
    :param settings: 当前漫画配置
    :raises ValueError: 未授权、目录不可用或上传失败
    """
    from app.application.manga.u115_transfer import _archive_root, _u115_reference, _upload_file
    from app.chain.storage import StorageChain

    chain, reference = StorageChain(), _u115_reference()
    _upload_file(chain, reference, _archive_root(chain, reference, settings, settings.backup_u115_dir), path)


def run_backup() -> dict[str, Any]:
    """
    执行队列中的完整备份；上传失败时保留本地归档并报告原因。

    :return: 可展示的处理结果
    """
    settings = load_manga_settings()
    path = create_archive(covers=settings.backup_covers)
    for old in _archives()[settings.backup_keep:]:
        old.unlink(missing_ok=True)
    result: dict[str, Any] = {"processed": 1, "total": 1, "dest": str(path), "message": f"已创建 {path.name}"}
    if settings.backup_u115:
        checkpoint(stage="uploading", current_title="正在上传到 115")
        try:
            _upload(path, settings)
            result["message"] += "，并上传到 115"
        except Exception as exc:
            logger.warning(f"完整备份上传 115 失败：{type(exc).__name__}")
            result["error"] = f"本地备份已完成，上传 115 失败：{exc}"
    return result


def is_due(settings: MangaSettings) -> bool:
    """
    判断是否到达当天的自动备份时间；失败后一小时内不重复尝试。

    :param settings: 当前漫画配置
    :return: 是否需要创建备份
    """
    global _attempted
    if not settings.backup_enabled:
        return False
    now = datetime.now()
    scheduled = now.replace(hour=settings.backup_hour, minute=0, second=0, microsecond=0)
    latest = next(iter(_archives()), None)
    if now < scheduled or (latest and _created(latest) >= scheduled):
        return False
    if _attempted and time.monotonic() - _attempted < _RETRY_SECONDS:
        return False
    _attempted = time.monotonic()
    return True


def _read_json(path: Path) -> dict[str, Any] | None:
    """
    读取状态文件，缺失或损坏时按不存在处理。

    :param path: 状态文件
    :return: 解析后的内容
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def overview() -> dict[str, Any]:
    """
    汇总备份列表、待执行的恢复和最近一次恢复结果。

    :return: 供设置页展示的数据
    """
    config = get_manga_config_dir()
    return {
        "directory": str(_root()),
        "items": [{"name": path.name, "created": _created(path).timestamp(), "size": path.stat().st_size}
                  for path in _archives()],
        "pending": _read_json(config / _MARKER),
        "last_restore": _read_json(config / _RESULT),
    }


def delete_archive(name: str) -> None:
    """
    删除一份本地备份，不影响已上传到 115 的副本。

    :param name: 归档文件名
    :raises BackupError: 文件不存在
    """
    _archive_path(name).unlink()


def _extract(path: Path, staged: Path) -> dict[str, Any]:
    """
    核对清单并解包到暂存目录，任何成员不符都拒绝恢复。

    :param path: 完整备份
    :param staged: 空的暂存目录
    :return: 归档清单
    :raises BackupError: 归档损坏、格式不符或空间不足
    """
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            files = manifest.get("files") if isinstance(manifest, dict) else None
            if not isinstance(files, list) or manifest.get("format") != _FORMAT:
                raise BackupError("不是受支持的完整备份")
            if sum(int(entry["size"]) for entry in files) + _RESERVED_BYTES > shutil.disk_usage(staged).free:
                raise BackupError("磁盘空间不足，无法解包备份")
            for entry in files:
                name = str(entry["name"])
                if not _MEMBER.fullmatch(name):
                    raise BackupError("备份包含未知文件，已停止恢复")
                target = staged / name
                target.parent.mkdir(parents=True, exist_ok=True)
                digest, size = hashlib.sha256(), 0
                with archive.open(name) as source, target.open("xb") as output:
                    while block := source.read(_BLOCK):
                        digest.update(block)
                        size += len(block)
                        output.write(block)
                if size != entry["size"] or digest.hexdigest() != entry["sha256"]:
                    raise BackupError(f"备份内容校验失败：{name}")
            return manifest
    except BackupError:
        raise
    except (OSError, KeyError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        raise BackupError("备份文件损坏或无法读取") from exc


def _merge_env(config: Path, staged: Path) -> None:
    """
    合并系统设置，重启后生效；数据库连接和端口保留本机取值。

    :param config: 配置目录
    :param staged: 已核验的暂存目录
    """
    source, current = staged / "settings" / _ENV, config / _ENV
    if not source.is_file():
        return
    if current.is_file():
        shutil.copy2(current, config / _ENV_COPY)
    else:
        current.touch(mode=0o600)
    for key, value in dotenv_values(source, interpolate=False, encoding="utf-8").items():
        if value is not None and not _LOCAL_ENV.match(key):
            set_key(current, key, value, quote_mode="always", encoding="utf-8")


def schedule_restore(name: str) -> None:
    """
    校验并暂存备份，下次启动时替换当前数据。

    :param name: 归档文件名
    :raises BackupError: 备份无效，或数据库类型与当前不同
    """
    config, backend = get_manga_config_dir(), _backend()
    path = _archive_path(name)
    with _restore_lock:
        cancel_restore()
        staged = config / _STAGED
        staged.mkdir(mode=0o700)
        try:
            manifest = _extract(path, staged)
            if manifest.get("db_type") != backend.db_type:
                raise BackupError(f"备份使用 {manifest.get('db_type')} 数据库，与当前的 {backend.db_type} 不同，无法恢复")
            database = staged / "database" / f"main{backend.suffix}"
            if not database.is_file() or not backend.verify(database).valid:
                raise BackupError("备份中的主数据库未通过校验")
            _merge_env(config, staged)
            marker = {"name": name, "created": manifest.get("created"), "version": manifest.get("version"),
                      "requested": time.time()}
            (config / _MARKER).write_text(json.dumps(marker, ensure_ascii=False), encoding="utf-8")
        except Exception:
            cancel_restore()
            raise


def cancel_restore() -> None:
    """
    放弃尚未执行的恢复，并还原已合并的系统设置。
    """
    config = get_manga_config_dir()
    (config / _MARKER).unlink(missing_ok=True)
    if (config / _ENV_COPY).is_file():
        os.replace(config / _ENV_COPY, config / _ENV)
    shutil.rmtree(config / _STAGED, ignore_errors=True)


def _replace(source: Path, target: Path) -> None:
    """
    替换单个数据文件，并移除旧文件遗留的 SQLite 日志。

    :param source: 同一文件系统内的新文件
    :param target: 正式路径
    """
    for suffix in ("-wal", "-shm", "-journal"):
        target.with_name(target.name + suffix).unlink(missing_ok=True)
    os.replace(source, target)


def _swap(config: Path, staged: Path, rollback: Path) -> None:
    """
    先保存当前数据再逐个替换；中途失败时用保存的数据还原。

    :param config: 配置目录
    :param staged: 已核验的暂存目录
    :param rollback: 保存当前数据的目录
    :raises Exception: 替换失败，当前数据已经还原
    """
    backend = _backend()
    previous = rollback / f"main{backend.suffix}"
    backend.create(previous)
    incoming = sorted((staged / "data").iterdir()) if (staged / "data").is_dir() else []
    for source in incoming:
        if (config / source.name).is_file():
            _snapshot(config / source.name, rollback / source.name)
    try:
        backend.restore(staged / "database" / f"main{backend.suffix}")
        for source in incoming:
            _replace(source, config / source.name)
        if (staged / "covers").is_dir():
            covers = get_cover_cache_dir()
            for image in (staged / "covers").iterdir():
                os.replace(image, covers / image.name)
    except Exception:
        backend.restore(previous)
        for source in incoming:
            saved = rollback / source.name
            if saved.is_file():
                shutil.copy2(saved, saved.with_suffix(".copy"))
                _replace(saved.with_suffix(".copy"), config / source.name)
        raise


def apply_pending_restore() -> None:
    """
    启动时执行已安排的恢复，必须早于数据库迁移；无论成败都不阻止服务启动。
    """
    config = get_manga_config_dir()
    marker = _read_json(config / _MARKER)
    if marker is None:
        return
    staged = config / _STAGED
    result: dict[str, Any] = {"name": marker.get("name"), "at": time.time(), "success": False}
    rollback = _root() / f"before-restore_{datetime.now().strftime(_STAMP)}"
    # 先移除标记，避免异常退出后每次启动都重复替换。
    (config / _MARKER).unlink(missing_ok=True)
    try:
        rollback.mkdir(mode=0o700)
        _swap(config, staged, rollback)
        (config / _ENV_COPY).unlink(missing_ok=True)
        result.update(success=True, rollback=str(rollback), message=f"已恢复 {marker.get('name')}")
        logger.info(f"完整备份恢复完成：{marker.get('name')}，恢复前的数据保存在 {rollback}")
    except Exception as exc:
        cancel_restore()
        result["message"] = f"恢复失败，已保留原有数据：{exc}"
        logger.error(f"完整备份恢复失败，已保留原有数据：{exc}")
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    try:
        (config / _RESULT).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        logger.warning(f"无法记录恢复结果：{type(exc).__name__}")
