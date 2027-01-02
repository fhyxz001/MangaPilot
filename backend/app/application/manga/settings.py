"""
漫画功能配置读写（存储在 SystemConfig 表键 `MangaSettings` 下）。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.db.oper.systemconfig import SystemConfigOper
from app.runtime.settings import get_runtime_setting
from app.schemas.types import SystemConfigKey

MANGA_SETTINGS_KEY = SystemConfigKey.MangaSettings


class U115MangaDir(BaseModel):
    """已配置视为漫画目录的 115 网盘文件夹。"""

    cid: str = Field(..., pattern=r"^[0-9]{1,24}$", description="115 目录编号")
    name: str = Field(..., min_length=1, max_length=256, description="目录显示名称")
    path: str = Field(default="", max_length=1024, description="可读路径，仅用于展示")


class MangaSettings(BaseModel):
    """漫画书架扫描、元数据刮削与下载整理入库配置。"""

    library_dirs: list[str] = Field(
        default_factory=list,
        description="NAS 漫画书架根目录列表（支持多个挂载路径）",
    )
    novel_dir: str = Field(
        default="/novel",
        max_length=512,
        description="轻小说根目录，使用独立索引，漫画扫描会跳过此目录",
    )
    u115_archive_dir: str = Field(
        default="/漫画归档",
        description="115 云盘归档目录路径（上传本地漫画时使用）",
    )
    u115_restore_dir: str = Field(
        default="",
        description="115 取回本地目录；留空使用入库目标目录或首个书架目录",
    )
    u115_manga_dirs: list[U115MangaDir] = Field(
        default_factory=list,
        description="视为漫画目录的 115 网盘目录列表，用于定时/手动建立云书架索引",
    )
    u115_index_auto_enabled: bool = Field(
        default=True,
        description="是否每天定时更新 115 漫画目录索引",
    )
    u115_index_hour: int = Field(
        default=4,
        ge=0,
        le=23,
        description="每日定时更新 115 索引的小时（0-23）",
    )
    u115_index_minute: int = Field(
        default=30,
        ge=0,
        le=59,
        description="每日定时更新 115 索引的分钟（0-59）",
    )
    u115_index_request_delay_ms: int = Field(
        default=1200,
        ge=300,
        le=10000,
        description="115 索引防风控：每次列举目录的最小间隔（毫秒）",
    )
    u115_index_max_depth: int = Field(
        default=5,
        ge=1,
        le=10,
        description="115 索引递归扫描的最大深度",
    )
    auto_scan_interval_minutes: int = Field(
        default=0,
        ge=0,
        le=10080,
        description="定时增量扫描间隔（分钟），0 表示仅手动扫描",
    )
    verify_zip_crc: bool = Field(
        default=False,
        description="扫描时是否对 zip/cbz 执行完整 CRC 校验（较慢但可发现静默损坏）",
    )
    extract_covers: bool = Field(
        default=True,
        description="扫描时是否自动抽取封面缩略图",
    )
    preferred_sources: list[str] = Field(
        default_factory=lambda: ["bangumi"],
        description="优先刮削来源，其余来源作为备选（bangumi、anilist、mangadex、mangaupdates、kitsu）",
    )
    bangumi_token: str = Field(
        default="",
        description="可选的 Bangumi Personal Access Token（提高配额与 R18/受限条目可访问性）",
    )
    # 阅读状态、评分与卷话进度回写
    tracker_bangumi: bool = Field(
        default=False,
        description="阅读状态、评分或读完变更后回写到 Bangumi，需要具有写权限的个人令牌",
    )
    tracker_anilist: bool = Field(
        default=False,
        description="阅读状态、评分或读完变更后回写到 AniList",
    )
    anilist_token: str = Field(
        default="",
        max_length=4000,
        description="AniList 个人访问令牌，仅用于进度回写",
    )
    # 完整备份
    backup_enabled: bool = Field(
        default=False,
        description="每天自动创建一次完整备份",
    )
    backup_hour: int = Field(
        default=3,
        ge=0,
        le=23,
        description="每日自动备份的小时（0-23）",
    )
    backup_keep: int = Field(
        default=7,
        ge=1,
        le=90,
        description="本地最多保留的完整备份份数",
    )
    backup_covers: bool = Field(
        default=False,
        description="备份包含封面缓存；关闭时普通封面可重新生成，自定义封面不会保留",
    )
    backup_u115: bool = Field(
        default=False,
        description="创建后上传到 115 网盘。备份包含站点与网盘凭据，默认关闭",
    )
    backup_u115_dir: str = Field(
        default="/MangaPilot备份",
        max_length=512,
        description="115 网盘中的备份目录",
    )
    auto_sync_comicinfo: bool = Field(
        default=True,
        description="匹配或修改元数据后是否自动回写 ComicInfo.xml",
    )
    # 下载与整理入库设置
    auto_ingest_enabled: bool = Field(
        default=False,
        description="是否开启已完成下载任务自动整理入库",
    )
    ingest_downloader: str = Field(
        default="",
        description="限定读取的 qBittorrent 下载器名称，留空表示所有已启用下载器",
    )
    ingest_target_tags: list[str] = Field(
        default_factory=list,
        description="定时入库必须匹配至少一个漫画标签；留空仅允许手动执行",
    )
    ingest_done_tag: str = Field(
        default="已入库",
        description="整理完成后写回 qBittorrent 任务的标签，留空不写入",
    )
    downloader_path_prefix: str = Field(
        default="",
        description="下载器报告的路径前缀（用于 Docker/NAS 路径映射）",
    )
    local_path_prefix: str = Field(
        default="",
        description="本容器/本机对应的实际挂载路径前缀",
    )
    ingest_library_dir: str = Field(
        default="",
        description="下载整理入库的目标书架目录（留空取 library_dirs[0]）",
    )
    storage_policy: Literal["standard", "seed", "original"] = Field(
        default="standard", description="标准化、保种优先（硬链接和独立元数据）或原始收藏（仅索引）",
    )
    ingest_mode: str = Field(
        default="hardlink",
        description="原样入库文件操作模式：hardlink / copy / move",
    )
    ingest_convert_cbz: bool = Field(
        default=True,
        description="入库时是否自动解压并转换为标准 cbz",
    )
    ingest_write_comicinfo: bool = Field(
        default=True,
        description="入库时是否自动写入 ComicInfo.xml",
    )
    ingest_auto_scrape: bool = Field(
        default=False,
        description="入库后是否自动在线刮削元数据并回写 ComicInfo.xml",
    )
    ingest_folder_template: str = Field(
        default="{series}",
        description="入库目录模板，可用变量：{series}、{author}、{year}",
    )
    ingest_file_template: str = Field(
        default="{series} {number_label}",
        description="入库文件名模板（不含扩展名），可用变量：{series}、{number_label}、{volume}、{chapter}、{author}、{year}",
    )
    ingest_min_images: int = Field(
        default=3,
        ge=1,
        le=100,
        description="识别为漫画图片文件夹的最少图片数量",
    )


# 单容器下的专用只读挂载，不属于普通书库目录。
DOUJIN_ROOT = Path('/doujin')


def get_manga_config_dir() -> Path:
    """返回配置根目录（兼容本地与容器环境）。"""
    try:
        cfg = get_runtime_setting("CONFIG_PATH", None)
        if cfg:
            path = Path(str(cfg))
            path.mkdir(parents=True, exist_ok=True)
            return path
    except Exception:
        pass
    env_dir = os.environ.get("CONFIG_DIR")
    path = Path(env_dir) if env_dir else (Path(__file__).resolve().parents[3] / "config")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_cover_cache_dir() -> Path:
    """返回封面缩略图缓存目录。"""
    cover_dir = get_manga_config_dir() / "manga_covers"
    cover_dir.mkdir(parents=True, exist_ok=True)
    return cover_dir


def load_manga_settings() -> MangaSettings:
    """读取并规范化当前漫画配置。"""
    try:
        raw = SystemConfigOper().get(MANGA_SETTINGS_KEY)
        if isinstance(raw, dict):
            return MangaSettings.model_validate(raw)
    except Exception:
        pass
    # Docker 场景常见挂载点自动兜底（不落库，仅作为展示建议）
    default_dirs = []
    if Path("/data/library").is_dir():
        default_dirs.append("/data/library")
    elif Path("/manga").is_dir():
        default_dirs.append("/manga")
    return MangaSettings(library_dirs=default_dirs, ingest_library_dir=default_dirs[0] if default_dirs else "")


def save_manga_settings(settings: MangaSettings | dict[str, Any]) -> MangaSettings:
    """校验并保存漫画配置到 SystemConfig 表。"""
    model = settings if isinstance(settings, MangaSettings) else MangaSettings.model_validate(settings)
    if model.ingest_mode not in {"hardlink", "copy", "move"}:
        model.ingest_mode = "hardlink"
    if not model.ingest_library_dir and model.library_dirs:
        model.ingest_library_dir = model.library_dirs[0]
    SystemConfigOper().set(MANGA_SETTINGS_KEY, model.model_dump())
    return model
