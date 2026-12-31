"""同人志 EH 只读匹配：仅向固定站点传递查询词、首页摘要和可选的用户凭据。"""

import hashlib
import html
import re
import threading
import time
from typing import Any

from app.adapters.network.http import RequestUtils

_URL = re.compile(r'https://(?:e-hentai\.org|exhentai\.org)/g/([1-9]\d{0,11})/([0-9a-fA-F]{10})/?')
_GID = re.compile(r'(?i)(?:(?<![a-z])(?:gid|eh|exh)[\s_:#=-]*|\[)(\d{5,10})(?!\d)')
_lock = threading.Lock()
_next = 0.0


class GalleryError(Exception):
    """
    可在队列中显示的固定错误，不包含请求头、响应内容或用户凭据。
    """


class Cooldown(GalleryError):
    """
    上游限流或拒绝访问，需要暂停整个队列。
    """


def gallery(url: str) -> tuple[int, str] | None:
    """
    只解析 HTTPS 画廊链接，取编号和令牌，不直接访问输入 URL。

    :param url: 用户或本地元数据提供的画廊链接。
    """
    match = _URL.fullmatch(url.strip())
    return (int(match[1]), match[2].lower()) if match else None


def _request(cookie: str, **kwargs: Any) -> Any:
    """
    串行限速，禁止跳转，Cookie 只发给 ExHentai。

    :param cookie: 用户自行提供的站点凭据，空值使用公开站。
    :param kwargs: 查询参数或画廊元数据请求体。
    """
    global _next
    base = 'https://exhentai.org' if cookie else 'https://e-hentai.org'
    api = 'https://s.exhentai.org/api.php' if cookie else 'https://api.e-hentai.org/api.php'
    client = RequestUtils(verify=True, timeout=15, cookies=cookie or None, ua='MangaPilot/1.0',
                          content_type='application/json', accept_type='application/json' if 'json' in kwargs else 'text/html')
    with _lock:
        if (wait := _next - time.monotonic()) > 0:
            time.sleep(wait)
        _next = time.monotonic() + 4
        method, target = ('POST', api) if 'json' in kwargs else ('GET', base + '/')
        response = client.request(method, target, allow_redirects=False, **kwargs)
    if response is not None and (response.status_code in (403, 429, 509) or
                                 'temporarily banned' in response.text[:500].lower()):
        raise Cooldown('站点限流或拒绝访问，队列已暂停，请稍后检查凭据并继续')
    if response is None or response.status_code != 200:
        raise GalleryError('站点请求失败，请检查连接和凭据')
    return response


def _search(cookie: str, **params: str) -> list[tuple[int, str]]:
    """
    从搜索结果中去重提取画廊标识，不跟随页面上的链接。

    :param cookie: 站点凭据。
    :param params: 文件摘要或文本查询。
    """
    text = _request(cookie, params=params).text
    pairs = dict.fromkeys((int(gid), token.lower()) for gid, token in _URL.findall(text))
    return list(pairs)[:20]


def _metadata(cookie: str, pairs: list[tuple[int, str]]) -> list[dict]:
    """
    批量获取画廊，忽略未请求的编号、无效记录以及不可识别的数据。

    :param cookie: 站点凭据。
    :param pairs: 画廊编号和令牌对。
    """
    if not pairs:
        return []
    response = _request(cookie, json={'method': 'gdata', 'gidlist': pairs, 'namespace': 1})
    data = response.json()
    if data.get('error'):
        raise GalleryError('画廊元数据暂不可用，请稍后重试')
    host = 'exhentai.org' if cookie else 'e-hentai.org'
    results = []
    for entry in data.get('gmetadata', []):
        gid, token = entry.get('gid'), entry.get('token')
        if (gid, token) not in pairs or not entry.get('title'):
            continue
        tags = []
        for raw in entry.get('tags', []):
            namespace, sep, value = raw.partition(':')
            tags.append((namespace if sep else 'other', html.unescape(value if sep else raw)))
        if entry.get('category'):
            tags.append(('category', entry['category']))
        results.append({'title': html.unescape(entry.get('title_jpn') or entry['title']), 'tags': tags,
                        'source_url': f'https://{host}/g/{gid}/{token}/', 'page_count': int(entry['filecount']),
                        'rating': float(entry.get('rating') or 0)})
    return results


def match(work: dict, cookie: str, source: str, cover: bytes) -> tuple[dict | None, list[dict]]:
    """
    依次使用来源、首图 SHA-1、标题内编号与带命名空间的文本查询。文本不自动写库。

    :param work: 作品标题、文件名及标签快照。
    :param cookie: 站点凭据。
    :param source: 人工指定或本地记录的链接。
    :param cover: 原始首图，仅在本地计算检索摘要。
    """
    if pair := gallery(source):
        rows = _metadata(cookie, [pair])
        if not rows:
            raise GalleryError('画廊链接已失效或不可访问，请重新指定链接')
        return rows[0], []
    pairs = _search(cookie, f_shash=hashlib.sha1(cover, usedforsecurity=False).hexdigest()) if cover else []
    title = work['title']
    gid = _GID.search(title) or _GID.search(work['name'].rsplit('/', 1)[-1])
    if len(pairs) == 1 and (not gid or pairs[0][0] == int(gid[1])):
        rows = _metadata(cookie, pairs)
        if rows and rows[0]['page_count'] == work['pages']:
            return rows[0], []
        if rows:
            return None, rows
    if gid and all(pair[0] != int(gid[1]) for pair in pairs):
        found = _search(cookie, f_search=_GID.sub('', title).strip(' []') or gid[1])
        pairs = list(dict.fromkeys(found + pairs))[:20]
    if gid and (exact := [pair for pair in pairs if pair[0] == int(gid[1])]):
        rows = _metadata(cookie, exact)
        if rows:
            return rows[0], []
    if not pairs or gid:
        terms = [title]
        for tag in work['tags']:
            if tag['namespace'] in ('artist', 'language'):
                terms.append(f'{tag["namespace"]}:"{tag["value"]}$"')
        found = _search(cookie, f_search=' '.join(terms)[:500])
        pairs = list(dict.fromkeys(pairs + found))[:20]
    rows = _metadata(cookie, pairs)
    if not rows:
        raise GalleryError('没有匹配结果，请手动指定画廊链接')
    return None, rows
