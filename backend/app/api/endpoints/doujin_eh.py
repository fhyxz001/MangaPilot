"""管理员发起的同人志刮削与本地标签翻译。"""

import sqlite3
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile, ZipFile

from fastapi import BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field, SecretStr

from app.adapters.external import doujin_eh as eh
from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints import doujin
from app.api.response import ResponseAPIRouter
from app.application.manga.comicinfo import parse_comicinfo_xml
from app.db.adapters import doujin as index
from app.db.adapters import doujin_eh as queue
from app.schemas.response import Response as Envelope

router = ResponseAPIRouter(prefix='/eh', dependencies=[Depends(get_current_active_superuser)])


class Batch(BaseModel):
    """
    一次明确选择的作品，不按目录触发隐式全库外发。
    """

    ids: list[int] = Field(min_length=1, max_length=500, description='作品编号，最多 500 本')
    url: str = Field(default='', max_length=256, description='单本确认的画廊链接')


class Options(BaseModel):
    """
    Cookie 只写；翻译仅接收离线词典中的纯文本名称。
    """

    language: Literal['zh', 'en', 'both'] = Field(description='标签显示语言')
    cookie: SecretStr | None = Field(default=None, description='ExHentai 凭据；空串清除，不传保留')
    dictionary: dict[str, str] | None = Field(default=None, max_length=200000, description='离线标签译名')


def _comic_url(path: Path) -> str:
    """
    只解析单本对应的小型 ComicInfo，跳过软链和超大归档条目。

    :param path: 已验证路径。
    """
    limit = 512 * 1024
    try:
        for sidecar in (path.with_name(path.name + '.ComicInfo.xml'),
                        path / 'ComicInfo.xml' if path.is_dir() else path.with_suffix('.ComicInfo.xml')):
            if not sidecar.is_symlink() and sidecar.is_file() and sidecar.stat().st_size <= limit:
                url = parse_comicinfo_xml(sidecar.read_bytes()).get('Web', '')
                if eh.gallery(url):
                    return url
        if path.suffix.lower() in ('.zip', '.cbz') and path.is_file():
            with ZipFile(path) as archive:
                for item in archive.infolist():
                    if Path(item.filename).name.lower() == 'comicinfo.xml' and item.file_size <= limit:
                        return parse_comicinfo_xml(archive.read(item)).get('Web', '')
    except (OSError, BadZipFile, RuntimeError, ValueError, SyntaxError):
        return ''
    return ''


def _one(job: sqlite3.Row) -> None:
    """
    只有可信命中才写入作品；所有字段锁由索引统一处理。

    :param job: 已被当前进程认领的任务。
    """
    work_id = job['id']
    item = doujin._item(work_id)
    work = index.detail(work_id)
    if not work:
        raise eh.GalleryError('作品已移出书架')
    source = job['url'] or work.get('source_url') or ''
    if not eh.gallery(source):
        source = _comic_url(doujin.DOUJIN_ROOT / item['name'])
    if 'exhentai.org/' in source and not job['cookie']:
        raise eh.GalleryError('请先在设置中配置 ExHentai Cookie')
    cover = b'' if eh.gallery(source) else doujin._page(item, 1)[0]
    metadata, candidates = eh.match(work, job['cookie'], source, cover)
    if metadata:
        index.apply_scrape(work_id, **metadata)
        queue.finish(work_id, 'done')
    else:
        index.set_scrape_status(work_id, 'tag-failed')
        queue.finish(work_id, 'review', '需确认候选画廊', candidates)


def _run() -> None:
    """
    逐本隔离错误，异常内容不可写入队列或日志，限流立即暂停。
    """
    while (job := queue.take()) is not None:
        try:
            _one(job)
        except Exception as exc:
            if isinstance(exc, eh.Cooldown):
                queue.pause(True)
            reason = str(exc) if isinstance(exc, eh.GalleryError) else '读取或解析失败，请检查作品和站点配置'
            queue.finish(job['id'], 'failed', reason)
            if index.find(job['id']):
                index.set_scrape_status(job['id'], 'tag-failed')


def enqueue(ids: list[int], tasks: BackgroundTasks, url: str = '') -> dict:
    """
    HTTP 和内部工具共用的批量入口。

    :param ids: 作品编号。
    :param tasks: 后台任务容器。
    :param url: 单本确认的链接。
    """
    if not 1 <= len(ids) <= 500 or (url and (len(ids) != 1 or not eh.gallery(url))):
        raise HTTPException(422, '请指定 1–500 本作品；画廊链接只能用于单本且必须为有效 HTTPS 地址')
    result = queue.schedule(ids, url.strip())
    tasks.add_task(_run)
    return result


def retry(tasks: BackgroundTasks) -> dict:
    """
    重试失败任务，人工候选不自动提交。

    :param tasks: 后台任务容器。
    """
    result = queue.schedule(None)
    tasks.add_task(_run)
    return result


def queue_status() -> dict:
    """
    工具只返回统计和失败摘要，不暴露外部画廊链接或本地相对路径。
    """
    result = queue.status()
    result.pop('items')
    return result


@router.post('/queue', summary='提交同人志画廊匹配任务')
def submit(payload: Batch, tasks: BackgroundTasks) -> Envelope[dict]:
    """
    提交任务并返回新增数量。

    :param payload: 作品编号与可选画廊链接。
    :param tasks: 后台任务容器。
    """
    return Envelope(success=True, data=enqueue(payload.ids, tasks, payload.url))


@router.get('/queue', summary='查询同人志匹配进度和待审核列表')
def status(page: int = Query(1, ge=1, le=1000000)) -> Envelope[dict]:
    """
    分页查询待处理的任务。

    :param page: 页码。
    """
    return Envelope(success=True, data=queue.status(page))


@router.post('/queue/{action}', summary='暂停、继续或重试同人志匹配')
def control(action: Literal['pause', 'resume', 'retry'], tasks: BackgroundTasks) -> Envelope[dict]:
    """
    更新队列执行状态，暂停中的队列重试后仍须手动继续。

    :param action: 队列操作。
    :param tasks: 后台任务容器。
    """
    if action == 'retry':
        return Envelope(success=True, data=retry(tasks))
    queue.pause(action == 'pause')
    if action == 'resume':
        tasks.add_task(_run)
    return Envelope(success=True, data={'paused': action == 'pause'})


@router.get('/settings', summary='读取同人志标签翻译与凭据配置状态')
def options() -> Envelope[dict]:
    """
    不返回凭据原文。
    """
    return Envelope(success=True, data=queue.settings())


@router.post('/settings', summary='更新同人志标签翻译或站点凭据')
def configure(payload: Options) -> Envelope[dict]:
    """
    验证配置并写入独立索引。

    :param payload: 标签语言、可选凭据和本地译名。
    """
    cookie = payload.cookie.get_secret_value() if payload.cookie is not None else None
    if cookie and (len(cookie) > 8192 or not cookie.isascii() or not cookie.isprintable() or '=' not in cookie):
        raise HTTPException(422, 'Cookie 格式无效')
    if payload.dictionary is not None and (not payload.dictionary or any(
            ':' not in key or len(key) > 256 or not value or len(value) > 512
            for key, value in payload.dictionary.items())):
        raise HTTPException(422, '请导入有效的标签词典')
    queue.configure(payload.language, cookie, payload.dictionary)
    return options()
