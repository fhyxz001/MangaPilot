"""115 索引系列的本地封面缓存，不修改云端文件和主库元数据。"""

import hashlib
import json
import threading
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.application.manga.archive import _save_cover_bytes
from app.application.manga.bangumi import BangumiError, fetch_cover_image, title_match_score
from app.application.manga.metadata_sources import SOURCES
from app.application.manga.settings import get_cover_cache_dir, load_manga_settings

_publish_lock = threading.Lock()


def cover_path(scope: str, series: dict[str, Any]) -> Path:
    """
    使用索引唯一键定位封面，目录重新同步产生新行号时仍可复用。

    :param scope: 115 账号隔离标识。
    :param series: 本地索引系列。
    :return: 账号和系列独立的缓存路径。
    """
    identity = [scope, series['root_cid'], series['folder_cid'], series['raw_name']]
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return get_cover_cache_dir() / f'u115-{digest}.jpg'


def cached_cover_url(path: Path) -> str | None:
    """
    读取本地封面版本，替换图片后让浏览器重新加载。

    :param path: 封面缓存路径。
    :return: 带版本的图片地址，未缓存时为空。
    """
    try:
        return f'/api/v1/manga/covers/{path.name}?v={path.stat().st_mtime_ns}'
    except OSError:
        return None


def _match_cover(title: str) -> str | None:
    """
    按配置顺序逐源匹配；标题不确定时留给用户手选。

    :param title: 索引解析出的书名。
    :return: 匹配的远程封面地址。
    """
    from app.application.manga.metadata import AUTO_MATCH_THRESHOLD, search_metadata_candidates

    failed = False
    for source in dict.fromkeys([*load_manga_settings().preferred_sources, *SOURCES]):
        if source not in SOURCES:
            continue
        rows, errors = search_metadata_candidates(title, sources=[source], limit_per_source=5)
        failed |= bool(errors)
        if not rows:
            continue
        first = rows[0]
        score = title_match_score(title, first)
        if score < AUTO_MATCH_THRESHOLD or any(
            row['id'] != first['id'] and score - title_match_score(title, row) < 0.05 for row in rows[1:]
        ):
            continue
        url = first.get('remote_cover_url') or first.get('cover_url')
        if url:
            return url
    if failed:
        raise BangumiError('部分刮削源不可用')
    return None


def scrape_cover(
    scope: str,
    series: dict[str, Any],
    source: str,
    subject_id: str,
    use_ai: bool = False,
) -> dict[str, Any]:
    """
    自动补齐缺图或按用户指定的候选换图。下载与解码成功后才替换旧封面。

    开启 use_ai 且原名未命中时，调用已配置的 AI 模型清洗检索词后重试一次。

    :param scope: 授权账号标识。
    :param series: 当前索引系列。
    :param source: 手选来源，自动匹配时为空。
    :param subject_id: 手选作品编号。
    :param use_ai: 未命中时是否使用 AI 清洗书名重试。
    :return: 处理状态及本地封面地址。
    """
    target = cover_path(scope, series)
    existing = cached_cover_url(target)
    if not source and existing:
        return {'status': 'skipped', 'cover_url': existing}
    if source:
        from app.application.manga.metadata import get_metadata_candidate

        candidate = get_metadata_candidate(source, subject_id)
        url = candidate.get('remote_cover_url') or candidate.get('cover_url')
    else:
        url = _match_cover(series['title'])
        if not url and use_ai:
            try:
                from app.adapters.external.manga_identify import clean_scrape_query

                cleaned = clean_scrape_query(series.get('raw_name') or series['title'])
                queries = [cleaned['query'], *cleaned['alt_queries']]
                for candidate_title in dict.fromkeys(q for q in queries if q and q != series['title']):
                    url = _match_cover(candidate_title)
                    if url:
                        break
            except (ValueError, OSError):
                pass
    if not url:
        return {'status': 'missed', 'cover_url': existing}
    content, _ = fetch_cover_image(url)
    filename = _save_cover_bytes(content, f'u115:{uuid4().hex}')
    if not filename:
        raise BangumiError('封面图片无法解码')
    temp = target.with_name(filename)
    try:
        with _publish_lock:
            if not source and target.is_file():
                return {'status': 'skipped', 'cover_url': cached_cover_url(target)}
            temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return {'status': 'saved', 'cover_url': cached_cover_url(target)}
