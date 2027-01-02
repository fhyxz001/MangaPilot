"""115 云书架：开放平台设备授权、目录浏览、按页读取、本地归档迁移和独立阅读记录。"""

import hashlib
import json
import secrets
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, HTTPException, Query
from fastapi.responses import Response as ImageResponse
from pydantic import BaseModel, Field

from app.adapters.external.manga_u115 import clear_cache, read_cloud
from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints.manga_reader import Mark, Position
from app.api.response import ResponseAPIRouter
from app.application.manga.bangumi import BangumiError
from app.application.manga.parser import IMAGE_EXTENSIONS, MANGA_ARCHIVE_EXTENSIONS, natural_sort_key
from app.application.manga.reader import ReaderError
from app.application.manga.settings import U115MangaDir, load_manga_settings, save_manga_settings
from app.application.manga.shelf_matching import parse_id_list
from app.application.manga.u115_cover import scrape_cover
from app.application.manga.u115_index import (
    clear_index,
    cloud_id,
    get_index_status,
    get_indexed_recent,
    get_indexed_series_detail,
    get_indexed_volumes_batch,
    list_indexed_series,
    prune_removed_roots,
    u115_account,
)
from app.application.manga.u115_rename import _mark_conflicts, rename_plan, rename_plan_ai
from app.application.storage import StorageHelper
from app.chain.storage import StorageChain
from app.db.adapters import manga_reader as progress
from app.schemas.file import FileItem
from app.schemas.response import Response
from app.startup.composition.manga import submit, task_status

router = ResponseAPIRouter(prefix='/115', dependencies=[Depends(get_current_active_superuser)])
_auth_lock = threading.Lock()
_ticket = ''
_expires = 0.0


class ArchiveRequest(BaseModel):
    """本地漫画归档到 115 的参数。"""

    series_id: int | None = None
    item_ids: list[int] = Field(default_factory=list)
    target_dir: str | None = None


class RestoreRequest(BaseModel):
    """115 漫画或目录取回本地的参数。"""

    cid: str | None = None
    item_id: int | None = None
    name: str | None = None
    target_dir: str | None = None


def _account() -> tuple[str, str]:
    """固定使用首个 115 存储，授权代次变化时隔离旧缓存。"""
    return u115_account()


def _manage(reference: str, action: str) -> dict:
    """授权凭据由存储模块保管，浏览器只接收二维码和状态。"""
    try:
        result = StorageChain().manage_storage(storage=reference, action=action)
    except Exception as exc:
        raise HTTPException(502, '115 授权服务暂不可用，请重新扫码') from exc
    if not result.get('success'):
        raise HTTPException(502, result.get('message') or '115 授权请求失败')
    return result.get('data') or {}


@router.get('/status', summary='检查 115 存储授权')
def status() -> Response[dict]:
    """仅返回绑定状态，不暴露令牌。"""
    return Response(success=True, data={'connected': bool(_account()[1])})


@router.post('/qr', summary='生成 115 扫码授权二维码')
def qr() -> Response[dict]:
    """发起一次限时扫码，同一账号的旧轮询自动失效。"""
    global _ticket, _expires
    with _auth_lock:
        helper = StorageHelper()
        if not helper.get_storage('u115'):
            helper.add_storage('u115', '115 云书架', {})
        ref, _ = _account()
        _ticket = ''
        content = _manage(ref, 'generate_qrcode').get('codeContent')
        if not content:
            raise HTTPException(502, '二维码生成失败，请检查 U115_APP_ID')
        _ticket = secrets.token_urlsafe(24)
        _expires = time.monotonic() + 180
        return Response(success=True, data={'ticket': _ticket, 'content': content})


@router.post('/poll', summary='确认 115 设备授权')
def poll(payload: dict[str, str]) -> Response[dict]:
    """只允许当前二维码的持有者完成本次轮询。"""
    global _ticket
    with _auth_lock:
        if not _ticket or payload.get('ticket') != _ticket or time.monotonic() >= _expires:
            return Response(success=True, data={'status': -1, 'tip': '二维码失效，请刷新'})
        result = _manage(_account()[0], 'check_login')
        code = int(result.get('status', -1))
        if code == 2 or code < 0:
            _ticket = ''
        if code == 2:
            _listing.cache_clear()
            clear_cache()
        return Response(success=True, data={'status': code, 'tip': result.get('tip') or ''})


@router.post('/disconnect', summary='断开当前 115 存储并清理阅读缓存')
def disconnect() -> Response[dict]:
    """清除当前存储的本机授权，保留远端原件。"""
    global _ticket
    with _auth_lock:
        _ticket = ''
        ref, scope = _account()
        _manage(ref, 'reset_config')
        _listing.cache_clear()
        clear_cache()
        clear_index(scope or None)
    return Response(success=True, data={})


@router.post('/archive', summary='将本地漫画归档移动到 115 目录')
def archive(payload: ArchiveRequest) -> Response[dict]:
    """上传本地漫画到 115 归档目录，核验成功后清理本地源文件。"""
    if not _account()[1]:
        raise HTTPException(403, '请先授权 115 网盘')
    if payload.series_id is None and not payload.item_ids:
        raise HTTPException(400, '请选择要归档的漫画')
    if payload.target_dir is not None and len(payload.target_dir.strip()) > 512:
        raise HTTPException(400, '115 归档目录过长')
    data = submit('transfer115', {
        'direction': 'upload',
        'series_id': payload.series_id,
        'item_ids': payload.item_ids,
        'target_dir': payload.target_dir,
    })
    return Response(success=True, message='已加入 115 归档队列', data=data)


@router.post('/restore', summary='将 115 漫画或目录取回到本地书架')
def restore(payload: RestoreRequest) -> Response[dict]:
    """仅复制到本地书架，保留 115 源文件和目录。"""
    if not _account()[1]:
        raise HTTPException(403, '请先授权 115 网盘')
    cid = str(payload.cid or '').strip()
    if not cid.isdecimal() or len(cid) > 24:
        raise HTTPException(400, '无效的 115 目录编号')
    if payload.item_id is None and not (payload.name or '').strip():
        raise HTTPException(400, '请选择要取回的 115 漫画或目录')
    data = submit('transfer115', {
        'direction': 'download',
        'cid': cid,
        'item_id': payload.item_id,
        'name': payload.name,
        'target_dir': payload.target_dir,
    })
    return Response(success=True, message='已加入 115 取回队列', data=data)


def _id(value: str) -> int:
    """云端文件号可能超出 JS 安全整数，阅读器使用独立的 52 位标识。"""
    return cloud_id(value)


class IndexConfigPayload(BaseModel):
    """115 漫画目录与定时/防风控索引配置。"""

    dirs: list[U115MangaDir] = Field(default_factory=list, max_length=32)
    auto_enabled: bool = True
    hour: int = Field(default=4, ge=0, le=23)
    minute: int = Field(default=30, ge=0, le=59)
    request_delay_ms: int = Field(default=1200, ge=300, le=10000)
    max_depth: int = Field(default=5, ge=1, le=10)


class IndexSyncPayload(BaseModel):
    """手动触发 115 索引更新参数。"""

    root_cids: list[str] | None = None


@router.get('/index/config', summary='读取 115 漫画目录及索引配置')
def index_config() -> Response[dict]:
    """返回已配置的漫画目录、每日定时时间及防风控参数。"""
    cfg = load_manga_settings()
    return Response(success=True, data={
        'dirs': [item.model_dump() for item in cfg.u115_manga_dirs],
        'auto_enabled': cfg.u115_index_auto_enabled,
        'hour': cfg.u115_index_hour,
        'minute': cfg.u115_index_minute,
        'request_delay_ms': cfg.u115_index_request_delay_ms,
        'max_depth': cfg.u115_index_max_depth,
    })


@router.put('/index/config', summary='保存 115 漫画目录及索引配置')
def save_index_config(payload: IndexConfigPayload) -> Response[dict]:
    """去重后保存漫画目录及定时/限速配置，并清理已移除目录的旧索引。"""
    cfg = load_manga_settings()
    deduped: list[U115MangaDir] = []
    seen_cids: set[str] = set()
    for item in payload.dirs:
        if item.cid in seen_cids:
            continue
        seen_cids.add(item.cid)
        deduped.append(item)
    cfg.u115_manga_dirs = deduped
    cfg.u115_index_auto_enabled = payload.auto_enabled
    cfg.u115_index_hour = payload.hour
    cfg.u115_index_minute = payload.minute
    cfg.u115_index_request_delay_ms = payload.request_delay_ms
    cfg.u115_index_max_depth = payload.max_depth
    saved = save_manga_settings(cfg)
    _, scope = _account()
    if scope:
        prune_removed_roots(scope, {item.cid for item in saved.u115_manga_dirs})
    return Response(success=True, message='115 漫画目录配置已保存', data={
        'dirs': [item.model_dump() for item in saved.u115_manga_dirs],
        'auto_enabled': saved.u115_index_auto_enabled,
        'hour': saved.u115_index_hour,
        'minute': saved.u115_index_minute,
        'request_delay_ms': saved.u115_index_request_delay_ms,
        'max_depth': saved.u115_index_max_depth,
    })


@router.get('/index/status', summary='获取 115 本地索引状态')
def index_status() -> Response[dict]:
    """合并队列运行态与本地 SQLite 索引统计，不访问 115 接口。"""
    _, scope = _account()
    fallback = {**get_index_status(scope), 'running': False}
    data = task_status('index115', fallback)
    return Response(success=True, data=data)


@router.post('/index/sync', summary='手动触发 115 漫画目录索引更新')
def index_sync(payload: IndexSyncPayload | None = None) -> Response[dict]:
    """提交到漫画单工作线程排队执行，防止并发请求触发 115 风控。"""
    if not _account()[1]:
        raise HTTPException(403, '请先授权 115 网盘')
    cfg = load_manga_settings()
    if not cfg.u115_manga_dirs:
        raise HTTPException(400, '请先配置至少一个 115 漫画目录')
    root_cids = payload.root_cids if payload and payload.root_cids else None
    if root_cids:
        configured = {item.cid for item in cfg.u115_manga_dirs}
        if not set(root_cids).issubset(configured):
            raise HTTPException(400, '指定的目录不在已配置的漫画目录列表中')
    data = submit('index115', {'manual': True, 'root_cids': root_cids})
    return Response(success=True, message='已加入 115 索引更新队列', data=data)


class U115VolumesBatchRequest(BaseModel):
    """
    批量查询 115 索引系列真实卷册清单的请求体。
    """

    ids: list[int] = Field(
        ...,
        max_length=100,
        description="待查询的 115 索引系列正整数编号列表，最多 100 个",
    )


def _u115_owner(user: Any, scope: str) -> int | None:
    """
    计算与 115 阅读器一致的负值用户隔离键。

    :param user: 当前登录用户对象
    :param scope: 115 账号隔离标识
    :return: 负值所有者编号；缺乏用户信息或授权范围时返回 None
    """
    uid = getattr(user, "id", None)
    if uid is None or not scope:
        return None
    return -_id(f"{uid}:{scope}")


@router.get('/index/series', summary='查询本地 115 漫画索引（不请求网盘）')
def index_series(
    q: str = '',
    root_cid: str = '',
    sort: str = 'updated_at',
    page: int = Query(default=1, ge=1),
    count: int = Query(default=24, ge=1, le=100),
    ids: Annotated[str | None, Query(max_length=4000, description='逗号分隔的正整数索引系列编号，最多 200 个')] = None,
    shelf_filter: Annotated[
        str | None,
        Query(alias='filter', description='状态筛选：all/unread/reading/completed/unscraped'),
    ] = None,
    category: Annotated[int | None, Query(ge=0, le=3, description='分区编号筛选，范围 0 至 3')] = None,
    rules: Annotated[str | None, Query(max_length=4000, description='JSON 数组格式的 4 分区关键词规则')] = None,
    default_bay: Annotated[int, Query(ge=0, le=3, description='未命中关键词时的默认分区编号，范围 0 至 3')] = 0,
    with_facets: Annotated[bool, Query(description='是否返回基础筛选集上的分区与状态计数')] = False,
    user: Any = Depends(get_current_active_superuser),
) -> Response[dict]:
    """
    供 115 云书架与 3D 书架读取本地索引，零网盘请求。

    支持按编号列表、阅读进度状态、未刮削（无缓存封面）、分区规则与最近阅读/随机排序查询。

    :param q: 检索关键词
    :param root_cid: 根目录编号
    :param sort: 排序字段（updated_at/title/size/books/indexed_at/last_read/random）
    :param page: 页码，从 1 开始
    :param count: 每页条数
    :param ids: 可选的逗号分隔正整数编号列表
    :param shelf_filter: 可选的状态筛选（all/unread/reading/completed/unscraped）
    :param category: 可选分区筛选（0..3）
    :param rules: 可选自定义 4 分区关键词 JSON 数组字符串
    :param default_bay: 未命中规则时的默认分区（0..3）
    :param with_facets: 是否附带分面统计
    :param user: 当前管理员用户
    :return: 分页索引系列与可选分面统计
    :raises HTTPException: 编号列表或筛选值无效
    """
    parsed_ids: list[int] | None = None
    if ids is not None:
        try:
            parsed_ids = parse_id_list(ids, max_count=200)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if shelf_filter is not None and shelf_filter.strip().lower() not in (
        '', 'all', 'unread', 'reading', 'completed', 'unscraped',
    ):
        raise HTTPException(422, '不支持的筛选条件')

    _, scope = _account()
    if not scope:
        data: dict[str, Any] = {'items': [], 'total': 0, 'page': page, 'count': count}
        if with_facets:
            data['facets'] = {'bays': [0, 0, 0, 0], 'unscraped': 0, 'reading': 0, 'completed': 0, 'unread': 0}
        return Response(success=True, data=data)

    owner = _u115_owner(user, scope)
    progress_rows = progress.all_progress(owner) if owner is not None else []
    data = list_indexed_series(
        scope,
        q=q,
        root_cid=root_cid,
        sort=sort,
        page=page,
        count=count,
        ids=parsed_ids,
        shelf_filter=shelf_filter,
        category=category,
        rules=rules,
        default_bay=default_bay,
        with_facets=with_facets,
        progress_rows=progress_rows,
    )
    return Response(success=True, data=data)


@router.get('/index/recent', summary='查询最近阅读的 115 索引系列')
def index_recent(
    limit: Annotated[int, Query(ge=1, le=50, description='最多返回的继续阅读系列数，默认 24 条')] = 24,
    user: Any = Depends(get_current_active_superuser),
) -> Response[dict]:
    """
    将 ``manga-reader.sqlite3`` 中负值用户的进度记录与本地 115 索引关联，零网盘请求。

    :param limit: 返回数量上限，范围 1 至 50
    :param user: 当前管理员用户
    :return: 最近阅读的 115 系列列表
    """
    _, scope = _account()
    owner = _u115_owner(user, scope)
    if not scope or owner is None:
        return Response(success=True, data={'items': []})
    rows = progress.all_progress(owner)
    return Response(success=True, data={'items': get_indexed_recent(scope, rows, limit=limit)})


@router.post('/index/volumes-batch', summary='批量查询 115 索引系列真实卷册清单')
def index_volumes_batch(
    payload: U115VolumesBatchRequest,
    user: Any = Depends(get_current_active_superuser),
) -> Response[dict]:
    """
    仅返回 ``index_items`` 中的真实条目与已保存阅读进度，绝不构造缺卷占位。

    :param payload: 系列编号列表请求体
    :param user: 当前管理员用户
    :return: 按系列编号字符串组织的卷册列表与进度
    :raises HTTPException: 存在非正数或越界编号
    """
    deduped: list[int] = []
    seen: set[int] = set()
    for sid in payload.ids:
        if sid < 1 or sid > 2**63 - 1:
            raise HTTPException(422, '系列编号必须为有效的正整数')
        if sid not in seen:
            seen.add(sid)
            deduped.append(sid)
    _, scope = _account()
    owner = _u115_owner(user, scope)
    if not scope or not deduped:
        return Response(success=True, data={'items': {}})
    progress_rows = progress.all_progress(owner) if owner is not None else []
    return Response(
        success=True,
        data={'items': get_indexed_volumes_batch(scope, deduped, progress_rows=progress_rows)},
    )


@router.get('/index/series/{series_id}', summary='查询单个 115 索引系列及卷话清单')
def index_series_detail(series_id: int) -> Response[dict]:
    """仅读取本地 SQLite 索引，不触发 115 目录列举。"""
    _, scope = _account()
    if not scope:
        raise HTTPException(403, '请先授权 115 网盘')
    detail = get_indexed_series_detail(scope, series_id)
    if not detail:
        raise HTTPException(404, '索引系列不存在或已更新，请刷新云书架')
    return Response(success=True, data=detail)


class IndexCoverRequest(BaseModel):
    """
    自动补齐封面时传空对象，手动换图需同时指定来源和作品编号。
    """

    source: str = Field(default='', max_length=24, description='刮削来源')
    subject_id: str = Field(default='', max_length=64, description='来源内的作品编号')
    use_ai: bool = Field(default=False, description='自动匹配未命中时是否使用 AI 清洗书名重试')


@router.post('/index/series/{series_id}/cover', summary='仅刮削 115 索引系列的封面')
def index_cover(series_id: int, payload: IndexCoverRequest) -> Response[dict]:
    """
    只将图片写入本地缓存，不读取或修改网盘文件。

    :param series_id: 当前账号下的索引系列编号。
    :param payload: 自动匹配或手选候选参数。
    :return: 刮削状态和封面地址。
    """
    _, scope = _account()
    if not scope:
        raise HTTPException(403, '请先授权 115 网盘')
    if bool(payload.source) != bool(payload.subject_id):
        raise HTTPException(422, '请同时指定来源和作品编号')
    detail = get_indexed_series_detail(scope, series_id)
    if not detail:
        raise HTTPException(404, '索引已更新，请刷新书架')
    try:
        result = scrape_cover(scope, detail['series'], payload.source, payload.subject_id, use_ai=payload.use_ai)
    except (BangumiError, OSError) as exc:
        raise HTTPException(502, '无法获取或保存封面，请稍后重试或更换来源') from exc
    return Response(success=True, data=result)


def _children(ref: str, cid: str) -> list[FileItem]:
    """
    获取完整目录；改名前必须重新读取，不能使用阅读缓存。
    """
    folder = FileItem(storage=ref, fileid=cid, path='/' if cid == '0' else f'/{cid}/', type='dir')
    try:
        return StorageChain().list_files_strict(folder)
    except Exception as exc:
        raise HTTPException(502, '115 目录读取失败，请刷新或重新扫码授权') from exc


@lru_cache(maxsize=16)
def _listing(ref: str, scope: str, cid: str, window: int) -> tuple[list, list, list]:
    """按授权会话和目录短暂缓存，客户端无须提交 pickcode 或直链。"""
    children = _children(ref, cid)
    folders, books, pictures = [], [], []
    for item in sorted(children, key=lambda row: natural_sort_key(row.name or '')):
        if not item.fileid or not item.name:
            continue
        ext = Path(item.name).suffix.lower()
        if item.type == 'dir':
            folders.append({'id': str(item.fileid), 'name': item.name})
        elif ext in MANGA_ARCHIVE_EXTENSIONS:
            books.append((_id('file:' + str(item.fileid)), item))
        elif ext in IMAGE_EXTENSIONS:
            pictures.append(item)
    return folders, books, pictures


class CloudRenameRequest(BaseModel):
    """
    不接受客户端指定目标名称或路径，只能选择当前预览中的资源。
    """

    cid: str = Field(pattern=r'^[0-9]{1,24}$', description='当前 115 目录编号')
    token: str = Field(default='', pattern=r'^(?:[0-9a-f]{64})?$', description='预览摘要，留空只预览')
    ids: list[str] = Field(default_factory=list, description='勾选的原始字符串文件或目录编号')
    engine: Literal['local', 'ai'] = Field(default='local', description='预览识别方式：local 规则或 ai 模型')
    instruction: str = Field(default='', max_length=200, description='可选的 AI 命名补充要求')


_rename_lock = threading.Lock()
_ai_plans: dict[str, tuple[str, str, str, list[dict[str, str]], float]] = {}
_AI_PLAN_TTL = 900.0
_AI_PLAN_LIMIT = 32


def _prune_ai_plans(now: float) -> None:
    """清理过期的 AI 重命名预览缓存，并限制最大条目数。"""
    expired = [k for k, v in _ai_plans.items() if v[4] <= now]
    for k in expired:
        _ai_plans.pop(k, None)
    while len(_ai_plans) >= _AI_PLAN_LIMIT:
        oldest = min(_ai_plans, key=lambda k: _ai_plans[k][4])
        _ai_plans.pop(oldest, None)


@router.post('/rename', summary='预览或批量规范当前 115 目录的漫画名称')
def rename(payload: CloudRenameRequest) -> Response[dict]:
    """
    支持本地规则和 AI 模型两种识别方式生成预览；确认执行前核对账号、目录及目标冲突。

    :raises HTTPException: 未授权、AI 未配置、预览过期或选择无效
    """
    with _rename_lock:
        ref, scope = _account()
        if not scope:
            raise HTTPException(403, '请先授权 115 网盘')
        now = time.monotonic()
        _prune_ai_plans(now)
        items = _children(ref, payload.cid)
        item_map = {str(item.fileid): item for item in items}

        if not payload.token:
            if payload.engine == 'ai':
                try:
                    rows = rename_plan_ai(items, instruction=payload.instruction)
                except (ValueError, OSError) as exc:
                    raise HTTPException(422, str(exc) or 'AI 识别失败，请检查 AI 配置') from exc
                if _account() != (ref, scope):
                    raise HTTPException(409, '授权已变更，请刷新目录')
                token = hashlib.sha256(json.dumps([ref, scope, payload.cid, 'ai', now, rows]).encode()).hexdigest()
                _ai_plans[token] = (ref, scope, payload.cid, rows, now + _AI_PLAN_TTL)
                return Response(success=True, data={'rows': rows, 'token': token, 'engine': 'ai'})
            rows = rename_plan(items)
            token = hashlib.sha256(json.dumps([ref, scope, payload.cid, rows]).encode()).hexdigest()
            if _account() != (ref, scope):
                raise HTTPException(409, '授权已变更，请刷新目录')
            return Response(success=True, data={'rows': rows, 'token': token, 'engine': 'local'})

        if payload.engine == 'ai':
            cached = _ai_plans.get(payload.token)
            if not cached or cached[0] != ref or cached[1] != scope or cached[2] != payload.cid or cached[4] <= now:
                raise HTTPException(409, 'AI 预览已过期或授权已变更，请重新识别')
            saved_rows = cached[3]
            if any(row['id'] not in item_map or item_map[row['id']].name != row['before'] for row in saved_rows):
                _ai_plans.pop(payload.token, None)
                raise HTTPException(409, '目录内容已变化，请重新预览')
            rows = _mark_conflicts([dict(row) for row in saved_rows], items)
        else:
            rows = rename_plan(items)
            token = hashlib.sha256(json.dumps([ref, scope, payload.cid, rows]).encode()).hexdigest()
            if _account() != (ref, scope):
                raise HTTPException(409, '授权已变更，请刷新目录')
            if token != payload.token:
                raise HTTPException(409, '目录或授权已变化，请重新预览')

        selected = set(payload.ids)
        if not selected or not selected.issubset({row['id'] for row in rows if not row['reason']}):
            raise HTTPException(400, '请选择无冲突的待改名资源')
        targets = [row for row in rows if row['id'] in selected]
        if payload.engine == 'ai':
            _ai_plans.pop(payload.token, None)
        _apply_names(targets, item_map, (ref, scope))
        return Response(success=True, data={'rows': targets, 'token': '', 'engine': payload.engine})


def _apply_names(rows: list[dict[str, str]], items: dict[str, FileItem], account: tuple[str, str]) -> None:
    """
    按远端编号原地改名，不移动、不删除；部分失败也刷新目录缓存。

    :param rows: 已确认的建议，失败信息写入对应行
    :param items: 本次实际读取的文件项
    :param account: 预览所属的存储实例及账号范围
    """
    chain = StorageChain()
    try:
        for row in rows:
            with _auth_lock:
                if _account() != account:
                    row['reason'] = '授权变化，未执行'
                    continue
                try:
                    if not chain.rename_file(items[row['id']], row['after']):
                        row['reason'] = '115 未确认改名，请刷新核对'
                except Exception:
                    row['reason'] = '改名请求异常，请刷新核对'
    finally:
        _listing.cache_clear()


def _directory(cid: str) -> tuple:
    """按当前存储身份列举，拒绝过期授权。"""
    ref, scope = _account()
    if not scope:
        raise HTTPException(403, '请先授权 115 网盘')
    if not cid.isdecimal() or len(cid) > 24:
        raise HTTPException(400, '无效的 115 目录编号')
    folders, books, pictures = _listing(ref, scope, cid, int(time.monotonic() // 600))
    if _account() != (ref, scope):
        raise HTTPException(409, '授权已变更，请刷新目录')
    return scope, folders, books, pictures


@router.get('/files', summary='浏览 115 漫画目录')
def files(cid: str = '0', refresh: bool = False) -> Response[dict]:
    """返回字符串目录 ID、支持的漫画和图片集入口。"""
    if refresh:
        _listing.cache_clear()
    _, folders, books, pictures = _directory(cid)
    items = [{'id': key, 'name': item.name, 'size': item.size} for key, item in books]
    if pictures:
        items.insert(0, {'id': _id('dir:' + cid), 'name': f'本目录图片 · {len(pictures)} 页',
                         'size': sum(p.size or 0 for p in pictures)})
    return Response(success=True, data={'folders': folders, 'books': items})


def _resolve(item_id: int, cid: str = Query(...), user: Any = Depends(get_current_active_superuser)) -> dict:
    """仅从授权目录中解析卷册，以独立负用户空间保存进度。"""
    scope, _, books, pictures = _directory(cid)
    parts = [{'id': key, 'title': item.name} for key, item in books]
    folder_id = _id('dir:' + cid)
    if pictures:
        parts.insert(0, {'id': folder_id, 'title': '目录图片'})
    archive = next((item for key, item in books if key == item_id), None)
    if not archive and not (pictures and item_id == folder_id):
        raise HTTPException(404, '漫画已移动或授权已变化，请返回云书架刷新')
    return {'scope': scope, 'key': (-_id(f'{user.id}:{scope}'), item_id, 0.0), 'parts': parts,
            'archive': archive, 'pictures': pictures, 'id': item_id}


def _read(book: dict, page: int | None = None) -> tuple[int, bytes, str]:
    """归档按卷加载；图片目录只获取请求页。"""
    try:
        if book['archive']:
            result = read_cloud(book['scope'], book['archive'], page)
        else:
            images = book['pictures']
            if page is None:
                return len(images), b'', ''
            if not 1 <= page <= len(images):
                raise HTTPException(404, '页码超出范围')
            _, data, mime = read_cloud(book['scope'], images[page - 1], None, picture=True)
            result = len(images), data, mime
        if book['scope'] != _account()[1]:
            raise HTTPException(403, '授权已变更')
        return result
    except ReaderError as exc:
        raise HTTPException(422, str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, '读取 115 漫画失败，请检查授权、文件及网络') from exc


@router.get('/reader/{item_id}', summary='打开 115 漫画')
def book(entry: dict = Depends(_resolve)) -> Response[dict]:
    """返回与本地阅读器一致的卷册目录和阅读状态。"""
    total = _read(entry)[0]
    state = progress.state(entry['key'])
    state['page'] = min(total, state['page'])
    state['bookmarks'] = [n for n in state['bookmarks'] if n <= total]
    return Response(success=True, data={**state, 'id': entry['id'], 'title': entry['archive'].name if entry['archive'] else '目录图片',
                    'series': '115 云书架', 'series_id': None, 'total': total, 'parts': entry['parts'],
                    'version': str(entry['archive'].modify_time) if entry['archive'] else str(total)})


@router.get('/reader/{item_id}/pages/{page}', response_class=ImageResponse, response_model=None, summary='读取 115 漫画页面')
def image(page: int, entry: dict = Depends(_resolve)) -> ImageResponse:
    """云端页面不进入浏览器持久缓存。"""
    _, data, mime = _read(entry, page)
    return ImageResponse(data, media_type=mime, headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post('/reader/{item_id}/progress', summary='保存云漫画进度')
def save(payload: Position, entry: dict = Depends(_resolve)) -> Response[dict]:
    """以版本号防止旧设备覆盖进度。"""
    total = _read(entry)[0]
    if payload.page > total:
        raise HTTPException(422, '页码超出范围')
    ok = progress.save(entry['key'], payload.page, total, payload.finished, payload.revision)
    return Response(success=True, data={'saved': True, 'revision': payload.revision + 1} if ok else
                    {'saved': False, **progress.state(entry['key'])})


@router.post('/reader/{item_id}/bookmark', summary='设置云漫画书签')
def bookmark(payload: Mark, entry: dict = Depends(_resolve)) -> Response[dict]:
    """按账号隔离云漫画书签。"""
    if payload.page > _read(entry)[0]:
        raise HTTPException(422, '页码超出范围')
    progress.bookmark(entry['key'], payload.page, payload.enabled)
    return Response(success=True, data={'bookmarks': progress.state(entry['key'])['bookmarks']})
