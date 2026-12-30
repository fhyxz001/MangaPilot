"""115 云书架：开放平台设备授权、目录浏览、按页读取、本地归档迁移和独立阅读记录。"""

import hashlib
import json
import secrets
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import Depends, HTTPException, Query
from fastapi.responses import Response as ImageResponse
from pydantic import BaseModel, Field

from app.adapters.external.manga_u115 import clear_cache, read_cloud
from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints.manga_reader import Mark, Position
from app.api.response import ResponseAPIRouter
from app.application.manga.parser import IMAGE_EXTENSIONS, MANGA_ARCHIVE_EXTENSIONS, natural_sort_key
from app.application.manga.reader import ReaderError
from app.application.manga.u115_rename import rename_plan
from app.application.storage import StorageHelper
from app.chain.storage import StorageChain
from app.db.adapters import manga_reader as progress
from app.schemas.file import FileItem
from app.schemas.response import Response
from app.startup.composition.manga import submit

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
    storage = StorageHelper().get_storage('u115')
    if not storage or storage.type != 'u115':
        return 'u115', ''
    conf = storage.config or {}
    reference = storage.id or 'u115'
    if not conf.get('refresh_token'):
        return reference, ''
    return reference, str(conf.get('reader_scope') or conf.get('user_id') or reference)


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
        _manage(_account()[0], 'reset_config')
        _listing.cache_clear()
        clear_cache()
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
    return int(hashlib.sha256(value.encode()).hexdigest()[:13], 16) or 1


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


_rename_lock = threading.Lock()


@router.post('/rename', summary='预览或批量规范当前 115 目录的漫画名称')
def rename(payload: CloudRenameRequest) -> Response[dict]:
    """
    重新生成计划并核对账号、目录及目标冲突，逐条返回失败原因。

    :raises HTTPException: 未授权、预览过期或选择无效
    """
    with _rename_lock:
        ref, scope = _account()
        if not scope:
            raise HTTPException(403, '请先授权 115 网盘')
        items = _children(ref, payload.cid)
        rows = rename_plan(items)
        token = hashlib.sha256(json.dumps([ref, scope, payload.cid, rows]).encode()).hexdigest()
        if _account() != (ref, scope):
            raise HTTPException(409, '授权已变更，请刷新目录')
        if not payload.token:
            return Response(success=True, data={'rows': rows, 'token': token})
        if token != payload.token:
            raise HTTPException(409, '目录或授权已变化，请重新预览')
        selected = set(payload.ids)
        if not selected or not selected.issubset({row['id'] for row in rows if not row['reason']}):
            raise HTTPException(400, '请选择无冲突的待改名资源')
        targets = [row for row in rows if row['id'] in selected]
        _apply_names(targets, {str(item.fileid): item for item in items}, (ref, scope))
        return Response(success=True, data={'rows': targets, 'token': ''})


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
