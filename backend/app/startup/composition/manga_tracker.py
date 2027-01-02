"""
把本地阅读状态、评分和已读卷话单向回写到 Bangumi 与 AniList。

只在用户填写令牌并开启后执行；远端进度更靠前时不会被本地较小的进度覆盖。
"""

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from sqlalchemy import select

from app.adapters.external.manga_metadata import request_anilist
from app.application.manga.bangumi import BangumiClient, BangumiError, BangumiNotFound
from app.application.manga.metadata import search_metadata_candidates
from app.application.manga.metadata_sources import normalize_id
from app.application.manga.progress import TaskInterrupted, checkpoint
from app.application.manga.settings import MangaSettings, load_manga_settings
from app.db.adapters import manga_reader as reader
from app.db.adapters import manga_tracker as store
from app.db.models.manga import MangaItem, MangaSeries, MangaTask
from app.db.session import SessionFactory
from app.runtime.log import logger

TRACKERS = ("bangumi", "anilist")
_LABELS = {"bangumi": "Bangumi", "anilist": "AniList"}
_BANGUMI_TYPES = {"want": 1, "read": 2, "reading": 3, "reread": 3, "paused": 4, "dropped": 5}
_ANILIST_STATUS = {"want": "PLANNING", "read": "COMPLETED", "reading": "CURRENT", "reread": "REPEATING",
                   "paused": "PAUSED", "dropped": "DROPPED"}
# 自动绑定会写入用户的公开收藏，门槛高于只补全本地资料的刮削。
_AUTO_LINK = 0.95
_ANILIST_INTERVAL = 2.1

_VIEWER = "query{Viewer{id name}}"
_ENTRY = "query($id:Int!){Media(id:$id,type:MANGA){id volumes chapters mediaListEntry{status progress progressVolumes score(format:POINT_100)}}}"
_SAVE = """mutation($id:Int!,$status:MediaListStatus,$score:Int,$progress:Int,$volumes:Int){
  SaveMediaListEntry(mediaId:$id,status:$status,scoreRaw:$score,progress:$progress,progressVolumes:$volumes){id}}"""


class TrackerError(ValueError):
    """
    可直接展示的回写错误，不包含令牌。
    """


@dataclass(frozen=True, slots=True)
class LocalState:
    """
    某个系列准备回写的本地状态。

    :param status: 阅读状态；未手动标记但已有阅读记录时视为在读
    :param rating: 十分制个人评分，零表示未评分
    :param volumes: 已读完的最大整数卷号
    :param chapters: 已读完的最大整数话号
    """

    status: str
    rating: int
    volumes: int
    chapters: int


def token_for(source: str, settings: MangaSettings) -> str:
    """
    读取已配置的个人令牌。

    :param source: ``bangumi`` 或 ``anilist``
    :param settings: 当前漫画配置
    :return: 令牌；未填写时为空字符串
    """
    return (settings.bangumi_token if source == "bangumi" else settings.anilist_token).strip()


def enabled_trackers(settings: MangaSettings) -> list[str]:
    """
    列出已开启且填写了令牌的回写目标。

    :param settings: 当前漫画配置
    :return: 来源名称列表
    """
    switches = {"bangumi": settings.tracker_bangumi, "anilist": settings.tracker_anilist}
    return [source for source in TRACKERS if switches[source] and token_for(source, settings)]


def _graphql(token: str, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    以用户令牌调用 AniList，并把失败转为可展示的原因。

    :param token: AniList 访问令牌
    :param query: GraphQL 语句
    :param variables: 语句变量
    :return: 响应中的 ``data`` 字段
    :raises TrackerError: 网络失败、令牌失效、限流或请求被拒绝
    """
    status, body = request_anilist(token, {"query": query, "variables": variables or {}})
    if not status:
        raise TrackerError("无法连接 AniList")
    if status == 401 or (status == 400 and "token" in str(body).lower()):
        raise TrackerError("AniList 令牌无效或已过期，请重新获取")
    if status == 429:
        raise TrackerError("AniList 请求过于频繁，请稍后重试")
    data = body.get("data") if isinstance(body, dict) else None
    if status != 200 or not isinstance(data, dict) or body.get("errors"):
        errors = body.get("errors") if isinstance(body, dict) else None
        detail = str(errors[0].get("message") or "") if isinstance(errors, list) and errors else ""
        raise TrackerError(f"AniList 拒绝了请求（HTTP {status}）{detail[:120]}")
    return data


@lru_cache(maxsize=4)
def _bangumi_user(token: str) -> str:
    """
    读取令牌对应的用户名并缓存，批量回写时不重复请求；失败结果不会缓存。

    :param token: Bangumi 个人令牌
    :return: 用户名
    """
    with BangumiClient(token=token) as client:
        return str(client.get_me()["username"])


def whoami(source: str) -> str:
    """
    核对令牌并返回账号名称。

    :param source: ``bangumi`` 或 ``anilist``
    :return: 远端账号名称
    :raises TrackerError: 未填写令牌或令牌无效
    """
    token = token_for(source, load_manga_settings())
    if not token:
        raise TrackerError(f"请先填写并保存 {_LABELS[source]} 令牌")
    if source == "anilist":
        return str((_graphql(token, _VIEWER).get("Viewer") or {}).get("name") or "")
    try:
        return _bangumi_user(token)
    except BangumiError as exc:
        raise TrackerError(str(exc)) from exc


def _series(sid: int) -> MangaSeries | None:
    """
    读取脱离会话的系列记录。

    :param sid: 系列编号
    :return: 系列；不存在时为 None
    """
    with SessionFactory() as db:
        series = db.get(MangaSeries, sid)
        if series:
            db.expunge(series)
        return series


def local_state(owner: int, series: MangaSeries) -> LocalState | None:
    """
    合并手动标记与阅读器记录。

    :param owner: 当前读者编号
    :param series: 目标系列
    :return: 待回写状态；既没有标记也没有阅读记录时为 None
    """
    preference = reader.series_preferences(owner).get((series.id, float(series.created_at)), {})
    with SessionFactory() as db:
        items = {row.id: row for row in db.execute(
            select(MangaItem.id, MangaItem.created_at, MangaItem.volume_no, MangaItem.chapter_no)
            .where(MangaItem.series_id == series.id))}
    records = [(items[row["item"]], row) for row in reader.progress_for_items(owner, list(items))
               if items[row["item"]].created_at == row["created"]]
    volumes = chapters = 0
    for item, row in records:
        if not row["finished"]:
            continue
        if item.chapter_no is not None:
            chapters = max(chapters, int(item.chapter_no))
        elif item.volume_no is not None:
            volumes = max(volumes, int(item.volume_no))
    status = str(preference.get("status") or "none")
    if status == "none":
        if not records:
            return None
        status = "reading"
    return LocalState(status=status, rating=int(preference.get("rating") or 0), volumes=volumes, chapters=chapters)


def resolve_link(owner: int, series: MangaSeries, source: str) -> dict[str, Any] | None:
    """
    依次使用已有绑定、系列元数据编号和高匹配度检索确定远端条目。

    :param owner: 当前读者编号
    :param series: 目标系列
    :param source: ``bangumi`` 或 ``anilist``
    :return: 绑定记录；无法可靠匹配时为 None，由用户手动填写编号
    """
    saved = store.links(owner, series.id, series.created_at).get(source)
    declared = str(series.metadata_id or "") if series.metadata_source == source else ""
    if saved and (saved["manual"] or not declared or saved["remote"] == declared):
        return saved
    remote = declared
    if not remote:
        names = [series.title_ja, series.title, series.title_zh, series.title_en]
        for name in dict.fromkeys(text.strip() for text in names if text and text.strip()):
            rows, _ = search_metadata_candidates(name, sources=[source], limit_per_source=5)
            strong = [row for row in rows if row["confidence"] >= _AUTO_LINK]
            if len(strong) == 1:
                remote = str(strong[0]["id"])
                break
    if not remote:
        return None
    store.bind(owner, series.id, series.created_at, source, remote, manual=False)
    return store.links(owner, series.id, series.created_at).get(source)


def _push_bangumi(token: str, remote: str, state: LocalState) -> str:
    """
    修改 Bangumi 书籍收藏。

    :param token: 个人令牌
    :param remote: Bangumi 条目编号
    :param state: 本地状态
    :return: 成功说明
    :raises TrackerError: 令牌无效或条目拒绝写入
    """
    try:
        username = _bangumi_user(token)
        with BangumiClient(token=token) as client:
            current = client.get_collection(username, remote)
            payload: dict[str, Any] = {"type": _BANGUMI_TYPES[state.status]}
            if state.rating:
                payload["rate"] = state.rating
            for key, value in (("vol_status", state.volumes), ("ep_status", state.chapters)):
                if value > int(current.get(key) or 0):
                    payload[key] = value
            if current and all(current.get(key) == value for key, value in payload.items()):
                return "远端已是最新"
            client.save_collection(remote, payload)
    except BangumiNotFound as exc:
        raise TrackerError("Bangumi 条目不存在，请核对编号") from exc
    except BangumiError as exc:
        raise TrackerError(str(exc)) from exc
    return "已同步"


def _push_anilist(token: str, remote: str, state: LocalState) -> str:
    """
    修改 AniList 漫画列表条目。

    :param token: 个人令牌
    :param remote: AniList 条目编号
    :param state: 本地状态
    :return: 成功说明
    :raises TrackerError: 令牌无效或条目拒绝写入
    """
    media = _graphql(token, _ENTRY, {"id": int(remote)}).get("Media") or {}
    if not media:
        raise TrackerError("AniList 条目不存在，请核对编号")
    current = media.get("mediaListEntry") or {}
    variables: dict[str, Any] = {"id": int(remote), "status": _ANILIST_STATUS[state.status]}
    if state.rating:
        variables["score"] = state.rating * 10
    for key, field, value, limit in (("volumes", "progressVolumes", state.volumes, media.get("volumes")),
                                     ("progress", "progress", state.chapters, media.get("chapters"))):
        value = min(value, int(limit)) if limit else value
        if value > int(current.get(field) or 0):
            variables[key] = value
    unchanged = current.get("status") == variables["status"] and not {"volumes", "progress"} & variables.keys()
    if unchanged and ("score" not in variables or current.get("score") == variables["score"]):
        return "远端已是最新"
    time.sleep(_ANILIST_INTERVAL)
    _graphql(token, _SAVE, variables)
    return "已同步"


def _sync_one(owner: int, series: MangaSeries, source: str, token: str) -> tuple[str, str]:
    """
    回写单个系列到单个来源，并保存结果。

    :param owner: 当前读者编号
    :param series: 目标系列
    :param source: ``bangumi`` 或 ``anilist``
    :param token: 个人令牌
    :return: 结果类型 ``synced``、``skipped`` 或 ``error``，以及说明
    """
    state = local_state(owner, series)
    if state is None:
        return "skipped", "没有阅读状态或记录"
    link = resolve_link(owner, series, source)
    if link is None:
        return "skipped", f"未能自动匹配 {_LABELS[source]} 条目，请在详情页填写编号"
    try:
        push = _push_bangumi if source == "bangumi" else _push_anilist
        message = push(token, link["remote"], state)
    except TrackerError as exc:
        store.finish(owner, series.id, series.created_at, source, error=str(exc))
        return "error", str(exc)
    store.finish(owner, series.id, series.created_at, source, message=message)
    return "synced", message


def _marked_series(owner: int) -> list[int]:
    """
    找出有手动标记或阅读记录的系列。

    :param owner: 当前读者编号
    :return: 升序系列编号
    """
    found = {sid for (sid, _), row in reader.series_preferences(owner).items()
             if row["status"] != "none" or row["rating"]}
    items = [int(row["item"]) for row in reader.all_progress(owner)]
    with SessionFactory() as db:
        for start in range(0, len(items), 500):
            found.update(db.scalars(select(MangaItem.series_id).where(
                MangaItem.id.in_(items[start:start + 500]), MangaItem.series_id.is_not(None)).distinct()))
    return sorted(sid for sid in found if sid)


def run_sync(owner: int, sid: int | None = None) -> dict[str, Any]:
    """
    执行队列中的回写任务；单个系列失败不影响其余系列。

    :param owner: 当前读者编号
    :param sid: 系列编号；省略时处理全部有标记或记录的系列
    :return: 处理数量和失败明细
    """
    settings = load_manga_settings()
    sources = enabled_trackers(settings)
    if not sources:
        return {"status": "skipped_unsupported", "message": "尚未开启 Bangumi 或 AniList 进度同步"}
    targets = [sid] if sid is not None else _marked_series(owner)
    counts = {"synced": 0, "skipped": 0, "error": 0}
    failures: list[dict[str, str]] = []
    for index, target in enumerate(targets):
        series = _series(target)
        if series is None:
            continue
        title = series.title_zh or series.title
        checkpoint(processed=index, total=len(targets), current_title=title)
        for source in sources:
            if index and source == "anilist":
                time.sleep(_ANILIST_INTERVAL)
            try:
                outcome, message = _sync_one(owner, series, source, token_for(source, settings))
            except TaskInterrupted:
                raise
            except Exception as exc:
                logger.warning(f"《{title}》回写 {_LABELS[source]} 异常：{type(exc).__name__}")
                outcome, message = "error", f"回写异常（{type(exc).__name__}）"
            counts[outcome] += 1
            # 缺少匹配需要用户处理；没有阅读记录的系列不算问题。
            if outcome == "error" or (outcome == "skipped" and "未能自动匹配" in message):
                failures.append({"path": f"{title} · {_LABELS[source]}", "error": message})
    return {
        "processed": len(targets), "total": len(targets), "failures": failures[:100],
        "message": f"同步 {counts['synced']}，跳过 {counts['skipped']}，失败 {counts['error']}",
        "error": failures[0]["error"] if counts["error"] and failures else None,
    }


def notify(owner: int, sid: int) -> None:
    """
    状态、评分或读完变更后排队回写；未开启时不产生任务，异常不影响调用方保存。

    只合并尚未开始的任务：正在执行的任务可能已读过旧状态，附带时间使新任务不会并入其中。

    :param owner: 当前读者编号
    :param sid: 系列编号
    """
    try:
        if not enabled_trackers(load_manga_settings()):
            return
        from app.startup.composition.manga import submit

        with SessionFactory() as db:
            waiting = [task.payload for task in db.scalars(
                select(MangaTask).where(MangaTask.kind == "tracker", MangaTask.status == "queued"))]
        if not any(row.get("owner") == owner and row.get("sid") == sid for row in waiting):
            submit("tracker", {"owner": owner, "sid": sid, "at": time.time()})
    except Exception as exc:
        logger.warning(f"进度回写任务未能排队：{type(exc).__name__}")


def describe(owner: int, sid: int) -> list[dict[str, Any]]:
    """
    读取详情页展示的绑定与最近结果，不访问网络。

    :param owner: 当前读者编号
    :param sid: 系列编号
    :return: 每个来源一条记录
    :raises LookupError: 系列不存在
    """
    series = _series(sid)
    if series is None:
        raise LookupError("系列不存在")
    settings = load_manga_settings()
    active, saved = enabled_trackers(settings), store.links(owner, sid, series.created_at)
    result = []
    for source in TRACKERS:
        link = saved.get(source, {})
        declared = str(series.metadata_id or "") if series.metadata_source == source else ""
        remote = link.get("remote") or declared
        base = "https://bgm.tv/subject/" if source == "bangumi" else "https://anilist.co/manga/"
        result.append({
            "source": source, "label": _LABELS[source], "enabled": source in active, "remote_id": remote,
            "manual": bool(link.get("manual")), "url": f"{base}{remote}" if remote else None,
            "synced": link.get("synced"), "message": link.get("message") or "", "error": link.get("error") or "",
        })
    return result


def set_link(owner: int, sid: int, source: str, remote: str) -> None:
    """
    手动指定远端条目，留空时恢复自动匹配。

    :param owner: 当前读者编号
    :param sid: 系列编号
    :param source: ``bangumi`` 或 ``anilist``
    :param remote: 来源条目编号
    :raises LookupError: 系列不存在
    :raises TrackerError: 编号格式无效
    """
    series = _series(sid)
    if series is None:
        raise LookupError("系列不存在")
    if not remote.strip():
        store.unbind(owner, sid, series.created_at, source)
        return
    try:
        number = normalize_id(source, remote.strip())
    except BangumiError as exc:
        raise TrackerError("条目编号应为数字") from exc
    store.bind(owner, sid, series.created_at, source, number, manual=True)
