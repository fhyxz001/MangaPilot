"""漫画追更：在现有单工作线程里检查本地缺号、站点新刊及 qBittorrent 任务。"""

import json
import re
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app.application.manga.ingest import _get_qbittorrent_module
from app.application.manga.metadata_sources import SOURCES
from app.application.manga.progress import TaskInterrupted, checkpoint
from app.application.manga.settings import get_manga_config_dir, load_manga_settings
from app.db.models.manga import MangaItem, MangaSeries, MangaTask
from app.db.session import SessionFactory
from app.domain.torrent import download_hashes
from app.runtime.log import logger
from app.startup.composition import manga_updates

_lock = threading.RLock()
_LIMIT = 10000
_ONLINE_BATCH = 10
_ONLINE_PENDING = "Suwayomi 下载中"


class FollowError(ValueError):
    """可直接展示的下载器错误，不含站点凭据。"""


class SeriesRemoved(LookupError):
    """系列已删除或同编号已被另一个系列复用。"""


class FollowRule(BaseModel):
    """系列追更规则；定时执行、联网检索和下载分别授权。"""

    enabled: bool = Field(False, description="定时检查")
    search: bool = Field(False, description="通过站点搜索新刊和缺号")
    download: bool = Field(False, description="将严格匹配的单卷或单话提交至 qBittorrent")
    kind: Literal["volume", "chapter"] = Field("volume", description="单行本或连载话")
    total: int = Field(0, ge=0, le=_LIMIT, description="已知总数，零表示不限制新刊")
    hours: int = Field(6, ge=1, le=168, description="检查间隔（小时）")
    keyword: str = Field("", max_length=180, description="额外认可的准确书名")
    include: str = Field("", max_length=80, description="资源标题必须包含的版本关键词")
    online: bool = Field(False, description="通过已绑定的 Suwayomi 在线漫画检查缺号和更新")
    suwayomi_id: int = Field(0, ge=0, description="绑定的 Suwayomi 漫画编号，零表示未绑定")
    suwayomi_title: str = Field("", max_length=300, description="绑定漫画的标题和来源，仅用于展示")

    @model_validator(mode="after")
    def validate_download(self):
        """未开启联网搜索时禁止自动提交，在线检查必须先绑定漫画。"""
        if self.online and not self.suwayomi_id:
            raise FollowError("请先绑定 Suwayomi 在线漫画")
        if self.download and not (self.search or self.online):
            raise FollowError("自动下载需要开启站点搜索或 Suwayomi 在线源")
        return self


def _path() -> Path:
    """独立存储在漫画配置目录，避免共享设置保存时丢失追更状态。"""
    return get_manga_config_dir() / "manga_follow.json"


def _read() -> dict:
    """读取追更快照，解析失败时禁止覆盖旧数据。"""
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _write(data: dict) -> None:
    """锁内原子替换；不保存站点凭据、资源链接或种子内容。"""
    path = _path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _library(sid: int, kind: str) -> tuple[dict, set[int]]:
    """使用当前在库、未损坏的正整数卷号或话号，忽略番外小数。"""
    with SessionFactory() as db:
        series = db.get(MangaSeries, sid)
        if not series:
            raise SeriesRemoved("系列已移除")
        names = list(
            dict.fromkeys(
                t.strip() for t in (series.title_zh, series.title, series.title_ja, series.title_en) if t and t.strip()
            )
        )
        column = MangaItem.volume_no if kind == "volume" else MangaItem.chapter_no
        stmt = select(column).where(
            MangaItem.series_id == sid,
            MangaItem.missing.is_(False),
            MangaItem.removed_at.is_(None),
            MangaItem.is_corrupt.is_(False),
            column.between(1, _LIMIT),
        )
        if kind == "volume":
            stmt = stmt.where(MangaItem.chapter_no.is_(None))
        owned = {int(n) for n in db.scalars(stmt) if n == int(n)}
        return {
            "title": names[0],
            "names": names,
            "created": series.created_at,
            "source": series.metadata_source,
            "subject": series.metadata_id,
        }, owned


def _view(sid: int, row: dict) -> dict:
    """手动设置优先于出版数据，已收藏的更高编号仍用于检测内部缺号。"""
    rule = FollowRule(**row.get("rule", {}))
    result = {"id": sid, "saved": bool(row), "rule": rule.model_dump(), "pending": {}, "hits": [], **row}
    try:
        series, owned = _library(sid, rule.kind)
        if row and series["created"] != row["created"]:
            raise SeriesRemoved("原系列已移除")
    except SeriesRemoved:
        if not row:
            raise
        return {**result, "removed": True, "owned": 0, "missing": [], "maximum": 0, "missing_count": 0}
    maximum = max(max(owned, default=0), rule.total or row.get("published", 0))
    missing = sorted(set(range(1, maximum + 1)) - owned)
    pending = {k: v for k, v in row.get("pending", {}).items() if int(k) not in owned}
    return {
        **result,
        "title": series["title"],
        "pending": pending,
        "owned": len(owned),
        "maximum": maximum,
        "missing": missing[:80],
        "missing_count": len(missing),
    }


def overview(sid: int | None = None) -> list[dict]:
    """展示当前库存及队列状态，不触发外部请求。"""
    with _lock:
        data = _read()
    with SessionFactory() as db:
        active = {
            t.payload["sid"]: t.status
            for t in db.scalars(
                select(MangaTask)
                .where(
                    MangaTask.kind == "follow",
                    MangaTask.status.in_(["queued", "running", "pausing", "paused", "cancelling"]),
                )
                .order_by(MangaTask.id)
            )
        }
    ids = [sid] if sid is not None else [int(k) for k in data]
    return [{**_view(i, data.get(str(i), {})), "task": active.get(i)} for i in ids]


def configure(sid: int, rule: FollowRule | None, reset: bool = False) -> None:
    """规则修改使排队中的旧任务失效；保留同模式下载去重记录。"""
    key = str(sid)
    with _lock:
        data = _read()
        if rule is None:
            data.pop(key, None)
        else:
            series, _ = _library(sid, rule.kind)
            old = data.get(key, {})
            same = old.get("created") == series["created"] and old["rule"]["kind"] == rule.kind
            data[key] = {
                "rule": rule.model_dump(),
                "revision": uuid4().hex,
                "title": series["title"],
                "created": series["created"],
                "next": time.time() if rule.enabled else None,
                "pending": old.get("pending", {}) if same and not reset else {},
                "published": old.get("published", 0) if same else 0,
            }
        _write(data)


def enqueue(sid: int | None = None) -> None:
    """手动检查指定系列，定时器每轮最多补入五个到期任务。"""
    from app.startup.composition.manga import submit

    with _lock:
        data = _read()
    if sid is not None and str(sid) not in data:
        raise SeriesRemoved("请先保存追更规则")
    rows = [
        (int(k), row)
        for k, row in data.items()
        if int(k) == sid
        or (sid is None and row["rule"]["enabled"] and row.get("next") is not None and row["next"] <= time.time())
    ]
    if not rows:
        return
    with SessionFactory() as db:
        blocked = {
            t.payload.get("revision")
            for t in db.scalars(
                select(MangaTask).where(
                    MangaTask.kind == "follow",
                    MangaTask.status.in_(["paused", "pausing", "cancelling", "queued", "running"]),
                )
            )
        }
    count = 0
    for i, row in sorted(rows, key=lambda pair: pair[1].get("next") or 0):
        if row["revision"] in blocked:
            continue
        submit("follow", {"sid": i, "revision": row["revision"]})
        count += 1
        if count == 5:
            break


def _norm(text: str) -> str:
    """统一全半角、大小写和分隔符，保留副标题等区分信息。"""
    return re.sub(r"[\s._·-]+", "", unicodedata.normalize("NFKC", text).casefold())


def _number(title: str, rule: FollowRule, names: set[str]) -> int | None:
    """只接受明确标注的单卷/单话，拒绝全集、区间、副标题及影视资源。"""
    text = unicodedata.normalize("NFKC", title).casefold()
    if rule.include.strip().casefold() not in text or re.search(
        r"合集|全集|合订|番外|特典|动画|小说|\d\s*[-~至–]\s*\d|\.(mkv|mp4|avi)\b", text
    ):
        return None
    text = re.sub(r"\.(?:zip|cbz|cbr|rar|pdf|7z)$", "", text)
    # 保留括号中的单卷编号，同时拒绝带有多重卷号的资源。
    text = re.sub(
        r"[\[【(]\s*((?:第?\s*\d+\s*[卷巻册冊话話回]|(?:vol(?:ume)?|v|ch(?:apter)?|c)[.\s_-]*\d+))\s*[\]】)]",
        r" \1 ",
        text,
    )
    text = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)", " ", text).strip()
    unit, prefix = ("卷巻册冊", "vol(?:ume)?|v") if rule.kind == "volume" else ("话話回", "ch(?:apter)?|c")
    found = re.fullmatch(rf"(.+?)(?:第?\s*(\d{{1,5}})\s*[{unit}]|(?:{prefix})[.\s_-]*(\d{{1,5}}))", text)
    if not found or _norm(found[1]) not in names:
        return None
    n = int(found[2] or found[3])
    return n if 1 <= n <= (rule.total or _LIMIT) else None


def _search(series: dict, rule: FollowRule, owned: set[int], pending: dict) -> dict:
    """复用资源页的标题搜索及站点过滤，逐号选择做种人数最高的资源。"""
    from app.chain.search.facade import SearchChain

    names = {name for name in map(_norm, [rule.keyword, *series["names"]]) if name}
    choices = {}
    for context in SearchChain().search_by_title(title=rule.keyword.strip() or series["title"], cache_local=False):
        item = context.torrent_info
        if not item or not item.enclosure or not item.title:
            continue
        n = _number(item.title, rule, names)
        if not n or n in owned or str(n) in pending:
            continue
        if n not in choices or (item.seeders or 0) > (choices[n].seeders or 0):
            choices[n] = item
    return dict(sorted(choices.items()))


def _download(sid: int, revision: str, rule: FollowRule, choices: dict) -> int:
    """每次最多提交三项。先核对下载器哈希及规则版本，再写入防重占位。"""
    from app.chain.download import DownloadChain

    cfg = load_manga_settings()
    qb = _get_qbittorrent_module()
    server = qb.get_instance(cfg.ingest_downloader or None) if qb else None
    if not server:
        raise FollowError("请配置默认或入库指定的 qBittorrent 下载器")
    torrents, error = server.get_torrents()
    if error:
        raise FollowError("读取 qBittorrent 任务失败，本轮未下载")
    known = {str(t.get(k) or "").lower() for t in torrents or [] for k in ("hash", "infohash_v1", "infohash_v2")}
    tag = next((s.strip() for s in cfg.ingest_target_tags if s.strip()), "MangaPilot")
    added = 0
    for n, item in list(choices.items())[:3]:
        checkpoint(stage="follow", series_id=sid, number=n)
        content, _, _ = DownloadChain().download_torrent(item, retry=False, notify=False)
        hashes = download_hashes(content) if content else frozenset()
        if not hashes:
            raise FollowError("未取得有效种子，本轮停止提交")
        with _lock:
            data = _read()
            row = data.get(str(sid), {})
            if row.get("revision") != revision or not row["rule"]["download"]:
                break
            series, owned = _library(sid, rule.kind)
            if series["created"] != row["created"] or n in owned or str(n) in row["pending"]:
                continue
            exists = bool(known.intersection(hashes))
            row["pending"][str(n)] = "下载器已有" if exists else "待核实"
            _write(data)
            if exists:
                continue
            ok, _ = server.add_torrent(content=content, tag=[tag], ignore_category_check=False)
            if not ok:
                raise FollowError(f"{n} 号提交未确认，请核对下载器后重置记录")
            known.update(hashes)
            row["pending"][str(n)] = "已提交"
            _write(data)
            added += 1
    return added


def release(sid: int, number: int) -> None:
    """
    在线下载结束后移除占位：成功时由在库编号判断，失败时允许下一轮重试。

    :param sid: 系列编号
    :param number: 卷号或话号
    """
    with _lock:
        data = _read()
        pending = data.get(str(sid), {}).get("pending", {})
        if pending.get(str(number)) == _ONLINE_PENDING:
            del pending[str(number)]
            _write(data)


def _stale_online(sid: int, pending: dict[str, str]) -> set[str]:
    """
    找出任务已取消但仍保留占位的编号，使其可以重新下载。

    :param sid: 系列编号
    :param pending: 尚未入库的占位记录
    :return: 没有对应活动任务的编号
    """
    waiting = {k for k, status in pending.items() if status == _ONLINE_PENDING}
    if not waiting:
        return set()
    with SessionFactory() as db:
        rows = db.scalars(select(MangaTask).where(
            MangaTask.kind == "suwayomi",
            MangaTask.status.in_(["queued", "running", "pausing", "paused", "cancelling"]),
        ))
        active = {str(t.payload.get("number")) for t in rows if t.payload.get("sid") == sid}
    return waiting - active


def _online(sid: int, revision: str, rule: FollowRule, skipped: set[int]) -> dict[str, Any]:
    """
    比对 Suwayomi 在线目录；允许自动下载时把缺少的章节逐个加入任务队列。

    :param sid: 系列编号
    :param revision: 发起检查时的规则版本，变化后不再提交
    :param rule: 当前追更规则
    :param skipped: 在库、等待下载或本轮已由站点提交的编号
    :return: 新发现的编号、展示条目和提交数量
    :raises FollowError: Suwayomi 未启用、无法连接或漫画已移除
    """
    from app.application.manga.suwayomi import SuwayomiError
    from app.startup.composition.manga_suwayomi import discover, queue_import

    checkpoint(stage="online", current_title=rule.suwayomi_title)
    try:
        found = discover(rule.suwayomi_id, rule.kind, rule.include, rule.total)
    except SuwayomiError as exc:
        raise FollowError(f"Suwayomi 检查失败：{exc}") from exc
    fresh = {n: chapter for n, chapter in found.items() if n not in skipped}
    hits = [{"number": n, "title": chapter["name"][:250], "site": "Suwayomi"} for n, chapter in list(fresh.items())[:20]]
    batch = dict(list(fresh.items())[:_ONLINE_BATCH]) if rule.download else {}
    if batch:
        with _lock:
            data = _read()
            row = data.get(str(sid), {})
            if row.get("revision") != revision:
                batch = {}
            else:
                row["pending"].update({str(n): _ONLINE_PENDING for n in batch})
                _write(data)
    # 任务队列有自己的锁，必须在释放追更锁之后提交。
    for n, chapter in batch.items():
        try:
            queue_import(sid, chapter, rule.kind, n)
        except Exception:
            release(sid, n)
            raise
    return {"numbers": list(fresh), "hits": hits, "added": len(batch)}


def check(sid: int, revision: str) -> dict[str, Any]:
    """执行单系列检查；网络失败保存可读状态，下一周期继续检查。"""
    with _lock:
        row = _read().get(str(sid), {})
    if row.get("revision") != revision:
        return {"status": "skipped_unsupported"}
    rule = FollowRule(**row["rule"])
    result: dict[str, Any] = {"hits": [], "added": 0, "error": None, "warning": None}
    deadline = time.time() + rule.hours * 3600 if rule.enabled else None
    pending = None
    numbers: list[int] = []
    try:
        series, owned = _library(sid, rule.kind)
        if series["created"] != row["created"]:
            raise SeriesRemoved("原系列已移除")
        # 保留原始待补记录供通知比对，结束时再从最新状态清理已入库项。
        pending = {k: v for k, v in row["pending"].items() if int(k) not in owned}
        if rule.search or rule.online:
            if not rule.total and series["subject"] and series["source"] in SOURCES:
                try:
                    from app.application.manga.metadata import get_metadata_candidate

                    meta = get_metadata_candidate(series["source"], series["subject"])
                    count = meta.get("volumes" if rule.kind == "volume" else "chapters")
                    if count and 0 < int(count) <= _LIMIT:
                        result["published"] = int(count)
                except Exception:
                    result["warning"] = "出版数据刷新失败，继续按本地编号和在线结果检查"
        taken: set[int] = set()
        if rule.search:
            checkpoint(stage="search", current_title=series["title"])
            choices = _search(series, rule, owned, pending)
            numbers.extend(choices)
            result["hits"] = [
                {"number": n, "title": item.title[:250], "site": item.site_name}
                for n, item in list(choices.items())[:20]
            ]
            if rule.download and choices:
                try:
                    result["added"] = _download(sid, revision, rule, choices)
                    # 站点每轮只提交前三项，其余缺号仍可由在线源补齐。
                    taken = set(list(choices)[:3])
                except FollowError as exc:
                    if not rule.online:
                        raise
                    result["warning"] = f"{exc}；已改由 Suwayomi 补齐"
        if rule.online:
            stale = _stale_online(sid, pending)
            online = _online(sid, revision, rule, owned | {int(k) for k in pending if k not in stale} | taken)
            numbers.extend(n for n in online["numbers"] if n not in numbers)
            result["hits"] = [*result["hits"], *online["hits"]][:20]
            result["added"] += online["added"]
    except TaskInterrupted:
        raise
    except SeriesRemoved:
        result["error"] = "系列已移除，请取消追更"
        deadline = None
    except Exception as exc:
        logger.warning(f"漫画追更 {sid} 检查异常：{type(exc).__name__}")
        result["error"] = (
            str(exc) if isinstance(exc, FollowError) else f"检查失败（{type(exc).__name__}），请核对站点或下载器"
        )
    if pending is not None:
        with _lock:
            if _read().get(str(sid), {}).get("revision") != revision:
                return {"status": "skipped_unsupported"}
        # 渠道转发可能访问网络，避免占用下载锁；下载失败也保留已发现的资源。
        manga_updates.record(sid, series, row, result, numbers, owned)
    with _lock:
        data = _read()
        if data.get(str(sid), {}).get("revision") == revision:
            if pending is not None:
                for key in row["pending"].keys() - pending.keys():
                    data[str(sid)]["pending"].pop(key, None)
            data[str(sid)].update(result, last=time.time(), next=deadline)
            _write(data)
    return result
