"""
Suwayomi 在线章节入库：逐页取图并打包为 CBZ，再复用下载入库流程归位和建索引。

图片经 Suwayomi 接口读取，不要求两个服务共享下载目录。
"""

import re
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.application.manga.comicinfo import COMICINFO_FILENAME, build_comicinfo_xml, comicinfo_from_series_and_item
from app.application.manga.ingest import ingest_source_path
from app.application.manga.parser import _extract_number, format_number_label, sanitize_filename
from app.application.manga.progress import checkpoint
from app.application.manga.reader import ReaderError, _image
from app.application.manga.scanner import index_paths
from app.application.manga.settings import MangaSettings, load_manga_settings
from app.application.manga.suwayomi import SuwayomiClient, SuwayomiError
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory

_VOLUME_NAME = re.compile(r"[卷冊册]|\bvol", re.I)
_MAX_NUMBER = 10000
_PAGE_ATTEMPTS = 3


def chapter_number(chapter: dict[str, Any], kind: str) -> int | None:
    """
    从在线章节识别整数卷号或话号，番外和小数话不参与自动补缺。

    :param chapter: 已归一化的 Suwayomi 章节
    :param kind: ``volume`` 或 ``chapter``
    :return: 有效编号；单位不符或无法识别时为 None
    """
    name = str(chapter.get("name") or "")
    volume, number, _ = _extract_number(name)
    bound = bool(_VOLUME_NAME.search(name)) and volume is not None and number is None
    if kind == "volume":
        value = volume if bound else None
    elif bound:
        value = None
    else:
        declared = chapter.get("chapter_number")
        value = float(declared) if declared and float(declared) > 0 else number
    if value is None or value != int(value) or not 1 <= value <= _MAX_NUMBER:
        return None
    return int(value)


def discover(manga_id: int, kind: str, include: str, total: int) -> dict[int, dict[str, Any]]:
    """
    刷新在线章节目录，每个编号保留一个版本。

    :param manga_id: 已绑定的 Suwayomi 漫画编号
    :param kind: ``volume`` 或 ``chapter``
    :param include: 章节名或翻译组必须包含的关键词，留空不限制
    :param total: 已知总数，零表示不限制
    :return: 按编号升序排列的章节
    :raises SuwayomiError: 服务未启用、连接失败或漫画已移除
    """
    with SuwayomiClient() as client:
        chapters = client.get_manga_detail(manga_id, refresh_chapters=True)["chapters"]
    keyword = include.strip().casefold()
    found: dict[int, dict[str, Any]] = {}
    for chapter in chapters:
        if keyword and keyword not in f"{chapter['name']} {chapter['scanlator'] or ''}".casefold():
            continue
        number = chapter_number(chapter, kind)
        if number is None or (total and number > total):
            continue
        # 同号多版本时优先已缓存到 Suwayomi 的章节，减少对来源站的请求。
        if number not in found or (chapter["is_downloaded"] and not found[number]["is_downloaded"]):
            found[number] = chapter
    return dict(sorted(found.items()))


def _fetch_page(client: SuwayomiClient, raw_path: str, number: int) -> tuple[bytes, str]:
    """
    读取并核验单页，短暂的网络错误自动重试。

    :param client: 已连接的 Suwayomi 客户端
    :param raw_path: 服务返回的同源图片路径
    :param number: 用于错误提示的页码
    :return: 图片字节及扩展名
    :raises ValueError: 多次重试后仍无法取得有效图片
    """
    for attempt in range(1, _PAGE_ATTEMPTS + 1):
        try:
            data, mime = _image(client.fetch_image(raw_path)[0])
            return data, mime.rsplit("/", 1)[-1].replace("jpeg", "jpg")
        except (SuwayomiError, ReaderError, OSError) as exc:
            if attempt == _PAGE_ATTEMPTS:
                raise ValueError(f"第 {number} 页下载失败：{exc}") from exc
            time.sleep(attempt)
    raise AssertionError("重试循环必须返回或抛出异常")


def _library_target(series: MangaSeries, settings: MangaSettings, filename: str) -> tuple[Path, Path]:
    """
    原始收藏模式不整理文件，直接写入系列目录的新文件名。

    :param series: 目标系列
    :param settings: 当前书库配置
    :param filename: 不含目录的 CBZ 文件名
    :return: 书库根目录和尚不存在的目标路径
    :raises ValueError: 未配置可写入的书架目录
    """
    roots = [Path(item).resolve() for item in settings.library_dirs if item.strip()]
    if not roots:
        raise ValueError("未配置漫画书架目录")
    folder = Path(series.folder_path).resolve() if series.folder_path else None
    root = next((item for item in roots if folder and folder.is_relative_to(item) and folder != item), None)
    if root is None or folder is None:
        root = roots[0]
        folder = root / sanitize_filename(series.title)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    for index in range(2, 1000):
        if not target.exists():
            break
        target = folder / f"{Path(filename).stem} ({index}).cbz"
    return root, target


def _pack(client: SuwayomiClient, chapter_id: int, label: str, target: Path, info: dict[str, Any]) -> int:
    """
    逐页写入 CBZ，每页之间检查暂停和取消请求。

    :param client: 已连接的 Suwayomi 客户端
    :param chapter_id: 在线章节编号
    :param label: 任务中心展示的名称
    :param target: 输出路径
    :param info: 写入归档的 ComicInfo
    :return: 页数
    :raises ValueError: 章节没有图片或某页无法取得
    """
    pages = client.fetch_chapter_pages(chapter_id)["pages"]
    if not pages:
        raise ValueError("在线章节没有可下载的图片")
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as archive:
        for number, page in enumerate(pages, start=1):
            checkpoint(stage="downloading", processed=number - 1, total=len(pages), current_title=label)
            data, extension = _fetch_page(client, page["raw_path"], number)
            archive.writestr(f"{number:04d}.{extension}", data)
        archive.writestr(COMICINFO_FILENAME, build_comicinfo_xml({**info, "PageCount": len(pages)}))
    return len(pages)


def _bind(targets: list[str], sid: int, kind: str, number: int | None) -> None:
    """
    入库文件固定归到发起追更的系列，并写入已知编号，避免重扫时被文件名规则改动。

    :param targets: 已建立索引的文件路径
    :param sid: 目标系列编号
    :param kind: ``volume`` 或 ``chapter``
    :param number: 在线目录识别出的编号；番外为 None
    """
    now = time.time()
    with SessionFactory() as db:
        series = db.get(MangaSeries, sid)
        for item in db.scalars(select(MangaItem).where(MangaItem.file_path.in_(targets))):
            item.series_id, item.manual_binding, item.updated_at = sid, True, now
            if number is not None:
                item.kind = kind
                item.volume_no = float(number) if kind == "volume" else None
                item.chapter_no = float(number) if kind == "chapter" else None
                item.number_label = format_number_label(kind, item.volume_no, item.chapter_no)
            if series and not series.cover_path:
                series.cover_path = item.cover_path
        if series:
            series.updated_at = now
        db.commit()


def run_import(payload: dict[str, Any]) -> dict[str, Any]:
    """
    下载单个在线章节并加入本地书库。

    :param payload: 任务参数，包含 ``sid``、``created``、``chapter_id``、``name``、``kind`` 与 ``number``
    :return: 可展示的处理结果
    :raises ValueError: 系列已移除、下载失败或入库失败
    """
    from app.startup.composition import manga_follow, manga_updates

    sid, kind, number = int(payload["sid"]), str(payload["kind"]), payload.get("number")
    chapter_id, name = int(payload["chapter_id"]), str(payload.get("name") or "")
    try:
        with SessionFactory() as db:
            series = db.get(MangaSeries, sid)
            if not series or series.created_at != payload["created"]:
                raise ValueError("系列已移除，已停止下载在线章节")
            db.expunge(series)
        settings = load_manga_settings()
        volume_no = float(number) if number is not None and kind == "volume" else None
        chapter_no = float(number) if number is not None and kind == "chapter" else None
        title = f"{series.title} {format_number_label(kind, volume_no, chapter_no) or name}".strip()
        draft = MangaItem(title=title, kind=kind, volume_no=volume_no, chapter_no=chapter_no)
        info = comicinfo_from_series_and_item(series, draft)
        filename = f"{sanitize_filename(title, fallback=f'chapter-{chapter_id}')}.cbz"
        with SuwayomiClient() as client, tempfile.TemporaryDirectory(prefix="manga-suwayomi-") as temporary:
            staged = Path(temporary) / filename
            pages = _pack(client, chapter_id, title, staged, info)
            if settings.storage_policy == "original":
                root, target = _library_target(series, settings, filename)
                with staged.open("rb") as source, target.open("xb") as output:
                    while block := source.read(1024 * 1024):
                        output.write(block)
                indexed = index_paths({target.resolve(): root}, force=True)
                if indexed["failures"]:
                    raise ValueError(indexed["failures"][0]["error"])
                targets = [str(target.resolve())]
            else:
                # 手动来源前缀避免向 qBittorrent 回写不存在的任务标签。
                result = ingest_source_path(staged, download_hash=f"manual:suwayomi:{chapter_id}",
                                            torrent_name=title, downloader="Suwayomi")
                targets = result["target_paths"]
                if result["status"] not in {"completed", "skipped"} or not targets:
                    raise ValueError(result["message"])
        _bind(targets, sid, kind, number)
    finally:
        # 成功后由在库编号判断；失败则允许下一轮重试。
        if number is not None:
            manga_follow.release(sid, number)
    if number is not None:
        manga_updates.filled(sid, {"title": series.title, "created": series.created_at}, kind, [number])
    return {"processed": pages, "total": pages, "current_title": title, "message": "已加入本地书库", "dest": targets[0]}


def queue_import(sid: int, chapter: dict[str, Any], kind: str, number: int | None) -> int:
    """
    将单个在线章节加入任务队列，相同章节的活动任务不会重复创建。

    :param sid: 目标系列编号
    :param chapter: 已归一化的 Suwayomi 章节
    :param kind: ``volume`` 或 ``chapter``
    :param number: 识别出的编号；番外为 None
    :return: 任务编号
    :raises LookupError: 系列不存在
    """
    from app.startup.composition.manga import submit

    with SessionFactory() as db:
        created = db.scalar(select(MangaSeries.created_at).where(MangaSeries.id == sid))
    if created is None:
        raise LookupError("系列已移除")
    return submit("suwayomi", {
        "sid": sid, "created": created, "chapter_id": int(chapter["id"]), "name": chapter["name"],
        "kind": kind, "number": number,
    })["task_id"]
