"""资源查重与手动下载；仅提交由站点搜索重新取得的原始种子。"""

import re
import unicodedata
from collections import defaultdict
from typing import Any

from sqlalchemy import select

from app.application.manga.ingest import _get_qbittorrent_module
from app.application.manga.settings import load_manga_settings
from app.db.models.manga import MangaIngestRecord, MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.domain.torrent import download_hashes
from app.startup.composition import manga_follow as follow


_SUFFIX = re.compile(r'(?:(?P<prefix>vol(?:ume)?|v|ch(?:apter)?|c)[.\s_-]*|(?P<all>全)|第)?(?P<start>\d{1,5})(?:\s*[-~至–—]\s*(?:第|vol\.?|ch\.?)?\s*(?P<end>\d{1,5}))?\s*(?P<unit>[卷巻册冊话話回])?$', re.I)


def identify(title: str) -> tuple[str, str, range]:
    """按标题明确标注的卷、话或连续区间识别；不把无单位年份当作编号。"""
    text = unicodedata.normalize('NFKC', title).casefold()
    text = re.sub(r'\.(zip|cbz|cbr|rar|7z|pdf|epub)$', '', text)
    text = re.sub(r'[\[【(]([^\]】)]*)[\]】)]', lambda m: ' ' + m[1] if _SUFFIX.fullmatch(m[1].strip()) else ' ', text).strip()
    match = _SUFFIX.search(text)
    if not match or not (match['prefix'] or match['unit']):
        return follow._norm(text), '', range(0)
    end = int(match['end'] or match['start'])
    start = 1 if match['all'] else int(match['start'])
    if not 1 <= start <= end <= 10000:
        return follow._norm(text), '', range(0)
    kind = 'chapter' if (match['prefix'] or '').startswith('c') or match['unit'] in ('话', '話', '回') else 'volume'
    return follow._norm(text[:match.start()]), kind, range(start, end + 1)


def downloader() -> tuple[Any, list]:
    """只读取漫画入库选择的 qB 实例。"""
    qb = _get_qbittorrent_module()
    server = qb.get_instance(load_manga_settings().ingest_downloader or None) if qb else None
    if not server:
        raise follow.FollowError('未配置 qBittorrent')
    torrents, error = server.get_torrents()
    if error:
        raise follow.FollowError('读取下载器失败')
    return server, torrents or []


def hashes_of(torrents: list) -> set[str]:
    """从下载器结果提取任务身份。"""
    return {str(t[k]).lower() for t in torrents for k in ('hash', 'infohash_v1', 'infohash_v2') if t.get(k)}


def inspect_resources(resources: list, torrents: list | None, verified: frozenset[str] = frozenset()) -> list[dict]:
    """批量匹配本地别名、在库卷号、追更队列、入库历史及现有下载。"""
    parsed = [identify(r.title) for r in resources]
    requested = {name for name, _, _ in parsed if name}
    by_name = defaultdict(set)
    created = {}
    owned = defaultdict(set)
    titles = {follow._norm(r.title) for r in resources}
    history = set()
    hashes = set()
    with SessionFactory() as db:
        for sid, stamp, title, zh, ja, en, aliases in db.execute(select(
            MangaSeries.id, MangaSeries.created_at, MangaSeries.title, MangaSeries.title_zh,
            MangaSeries.title_ja, MangaSeries.title_en, MangaSeries.aliases,
        )):
            for name in (title, zh, ja, en, *(aliases or [])):
                key = follow._norm(str(name or ''))
                if key in requested:
                    by_name[key].add(sid)
                    created[sid] = stamp
        if created:
            for sid, vol, ch in db.execute(select(MangaItem.series_id, MangaItem.volume_no, MangaItem.chapter_no).where(
                MangaItem.series_id.in_(created), MangaItem.missing.is_(False), MangaItem.removed_at.is_(None),
                MangaItem.is_corrupt.is_(False), MangaItem.availability == 'available',
            )):
                n = ch if ch is not None else vol
                if n and n == int(n):
                    owned[sid, 'chapter' if ch is not None else 'volume'].add(int(n))
        for name, digest in db.execute(select(MangaIngestRecord.torrent_name, MangaIngestRecord.download_hash).where(
            MangaIngestRecord.status == 'completed')):
            if follow._norm(name) in titles:
                history.add(follow._norm(name))
            hashes.add(digest.lower())
    with follow._lock:
        rules = follow._read()
    known = hashes_of(torrents or [])
    active = {follow._norm(t.get('name') or '') for t in torrents or []}
    downloading = defaultdict(set)
    for torrent in torrents or []:
        base, group, nums = identify(torrent.get('name') or '')
        if base in requested and group:
            downloading[base, group].update(nums)
    result = []
    for r, (key, mode, nums) in zip(resources, parsed):
        ids = by_name[key]
        name = follow._norm(r.title)
        actual = verified or download_hashes(r.magnet)
        found, pending = set(), set(nums).intersection(downloading[key, mode])
        for sid in ids:
            found.update(owned[sid, mode].intersection(nums))
            rule = rules.get(str(sid), {})
            if rule.get('created') == created[sid] and rule['rule']['kind'] == mode:
                pending.update(int(i) for i in rule['pending'] if int(i) in nums)
        pending -= found
        unit = '话' if mode == 'chapter' else '卷'
        notes = []
        if actual & known:
            notes.append('下载器已有相同哈希')
        elif name in active:
            notes.append('下载器有同名任务')
        if actual & hashes or name in history:
            notes.append('有入库历史')
        if len(ids) > 1:
            notes.append('同名系列待核对')
        if found:
            notes.append(f'在库 {len(found)}/{len(nums)} {unit}')
        if pending:
            notes.append(f'已提交或待核实 {len(pending)} {unit}')
        if ids and not mode:
            notes.append('已有系列，编号不明')
        if not ids and not notes:
            notes.append('未精确匹配书库')
        if torrents is None:
            notes.append('未核对下载器')
        result.append({'label': ' · '.join(notes) or '未发现重复', 'warning': bool(notes),
                       'blocked': bool(actual & known), 'series_id': next(iter(ids)) if len(ids) == 1 else None})
    return result


def submit(payload: Any) -> str:
    """重新搜索验证真实来源，取种后按哈希复核，并与追更提交共享互斥锁。"""
    from app.chain.download import DownloadChain
    from app.chain.search.facade import SearchChain

    item = payload.resource
    candidates = SearchChain().search_by_title(title=payload.keyword, cache_local=False)
    matches = [c.torrent_info for c in candidates if c.torrent_info and c.torrent_info.enclosure
               and c.torrent_info.title == item.title and c.torrent_info.site_name == payload.site
               and int(c.torrent_info.size or 0) == payload.size and c.torrent_info.enclosure == payload.enclosure]
    if not matches:
        raise follow.FollowError('站点资源已变化，请重新搜索')
    content, _, _ = DownloadChain().download_torrent(matches[0], retry=False, notify=False)
    digests = download_hashes(content) if content else frozenset()
    if not digests:
        raise follow.FollowError('无法核对种子哈希，本次没有提交')
    with follow._lock:
        server, torrents = downloader()
        current = inspect_resources([item], torrents, digests)[0]
        if current['blocked'] or current['label'] != payload.confirmed:
            raise follow.FollowError(f"查重状态变化：{current['label']}，请重新确认")
        tag = next((s.strip() for s in load_manga_settings().ingest_target_tags if s.strip()), 'MangaPilot')
        ok, _ = server.add_torrent(content=content, tag=[tag], ignore_category_check=False)
        if not ok:
            raise follow.FollowError('下载器未确认提交，请先核对下载任务')
        sid = current['series_id']
        _, mode, nums = identify(item.title)
        if sid and mode:
            rules = follow._read()
            row = rules.get(str(sid))
            if row and row['rule']['kind'] == mode:
                series, owned = follow._library(sid, mode)
                if row['created'] == series['created']:
                    row['pending'].update({str(n): '手动提交' for n in nums if n not in owned})
                    follow._write(rules)
    return '已提交至 qBittorrent'
