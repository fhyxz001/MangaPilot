"""115 云书架的保守命名规则和同目录冲突检测。"""

import re
import unicodedata
from collections import Counter
from pathlib import PurePosixPath

from app.application.manga.parser import MANGA_ARCHIVE_EXTENSIONS, format_number_label, natural_sort_key
from app.schemas.file import FileItem

_NOISE = re.compile(r"[\[【](?:digital|raw|高清|电子版|扫图|扫描版|自扫|\d{3,4}p)[\]】]", re.I)
_DIGITS = '零一二三四五六七八九'
_NUMBER = re.compile(
    r"(?:第\s*(\d{1,6}(?:\.\d{1,3})?|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])\s*([卷册冊话話回章])|"
    r"(?<![a-z0-9(（\[【])(?:vol(?:ume)?|v|ch(?:apter)?|c|ep)\.?\s*(\d{1,6}(?:\.\d{1,3})?)(?![a-z0-9]))",
    re.I,
)


def _label(match: re.Match[str]) -> str:
    """
    只替换明确标记的卷话，不把年份或标题里的数字当作序号。
    """
    chinese, unit, english = match.groups()
    if chinese and '十' in chinese:
        tens, ones = chinese.split('十')
        number = 10 * _DIGITS.index(tens or '一') + _DIGITS.index(ones or '零')
    elif chinese and chinese in _DIGITS:
        number = _DIGITS.index(chinese)
    else:
        number = float(chinese or english)
    volume = unit in ('卷', '册', '冊') if unit else match[0].lower().startswith('v')
    label = format_number_label('volume', number, None) if volume else format_number_label('chapter', None, number)
    return ' ' + label


def suggested_name(name: str, folder: bool) -> str:
    """
    保留标题、作者、版本和扩展名，不猜测裸数字、范围或不支持的文件类型。

    :return: 无可靠建议时返回原名
    """
    suffix = '' if folder else PurePosixPath(name).suffix
    if name.startswith('.') or (not folder and suffix.lower() not in MANGA_ARCHIVE_EXTENSIONS):
        return name
    stem = name.removesuffix(suffix)
    if re.search(r'\d\s*[-~至～–]\s*\d', stem):
        return name
    text = _NOISE.sub(' ', stem).replace('_', ' ')
    text = _NUMBER.sub(_label, text)
    text = ' '.join(text.split()).strip(' .')
    if not text or re.search(r'[<>:"/\\|?*\x00-\x1f]', text) or len((text + suffix).encode()) > 240:
        return name
    return text + suffix


def _key(name: str) -> str:
    """
    统一大小写和等价字符，保守判断重名。
    """
    return unicodedata.normalize('NFKC', name).strip().casefold()


def _mark_conflicts(rows: list[dict[str, str]], items: list[FileItem]) -> list[dict[str, str]]:
    """
    检查目标是否与目录中现有名称或批内其他目标冲突，并按自然序排列。
    """
    occupied = {_key(item.name or '') for item in items}
    counts = Counter(_key(row['after']) for row in rows)
    for row in rows:
        key = _key(row['after'])
        row['reason'] = '目标重名，已跳过' if key in occupied or counts[key] > 1 else ''
    return sorted(rows, key=lambda row: (natural_sort_key(row['before']), row['id']))


def sanitize_ai_name(original: str, candidate: str, folder: bool) -> str:
    """
    校验并清理 AI 返回的新名称：强制保留原扩展名、拒绝非法字符与超长名称。

    :return: 不合法或无需变更时返回原名
    """
    suffix = '' if folder else PurePosixPath(original).suffix
    if original.startswith('.') or (not folder and suffix.lower() not in MANGA_ARCHIVE_EXTENSIONS):
        return original
    raw = ' '.join((candidate or '').replace('\r', ' ').replace('\n', ' ').split()).strip(' .')
    if not raw:
        return original
    if not folder and suffix and raw.lower().endswith(suffix.lower()):
        stem = raw[: -len(suffix)].strip(' .')
    else:
        stem = raw
    if not stem or re.search(r'[<>:"/\\|?*\x00-\x1f]', stem) or stem.startswith('.'):
        return original
    result = stem + suffix
    if len(result.encode()) > 240:
        return original
    return result


def rename_plan(items: list[FileItem]) -> list[dict[str, str]]:
    """
    生成当前目录候选项；同名目标全部跳过，不依赖执行顺序。

    :param items: 115 目录的完整直接子项，包括非漫画资源
    :return: 含字符串标识、前后名称和跳过原因的预览行
    """
    rows = []
    for item in items:
        if not item.fileid or not item.name:
            continue
        target = suggested_name(item.name, item.type == 'dir')
        if target != item.name:
            rows.append({'id': str(item.fileid), 'before': item.name, 'after': target, 'type': item.type, 'reason': ''})
    return _mark_conflicts(rows, items)


def _lookup_bangumi_meta(query: str) -> dict[str, str]:
    """
    在 Bangumi 检索最佳匹配的元数据（译名、作者、出版社）；失败或无高置信匹配时返回空字典。
    """
    if not query.strip():
        return {}
    try:
        from app.application.manga.bangumi import title_match_score
        from app.application.manga.metadata import search_metadata_candidates

        rows, _ = search_metadata_candidates(query, sources=['bangumi'], limit_per_source=3)
        if not rows:
            return {}
        best = max(rows, key=lambda row: title_match_score(query, row))
        if title_match_score(query, best) < 0.6:
            return {}
        meta: dict[str, str] = {}
        title = str(best.get('title_zh') or best.get('title') or '').strip()
        if title:
            meta['bangumi_title'] = title
        return meta
    except Exception:
        return {}


def rename_plan_ai(items: list[FileItem], instruction: str = '') -> list[dict[str, str]]:
    """
    使用已配置的 AI 模型（并尽量对齐 Bangumi 中文译名）为当前目录生成重命名建议。

    仅发送名称和类型；AI 输出经 sanitize_ai_name 清洗后执行统一冲突检测。
    """
    from app.adapters.external.manga_identify import suggest_rename_names

    eligible: list[FileItem] = []
    for item in items:
        if not item.fileid or not item.name or item.name.startswith('.'):
            continue
        is_dir = item.type == 'dir'
        if not is_dir and PurePosixPath(item.name).suffix.lower() not in MANGA_ARCHIVE_EXTENSIONS:
            continue
        eligible.append(item)
    if not eligible:
        return []
    entries: list[dict[str, str]] = []
    for idx, item in enumerate(eligible):
        entry: dict[str, str] = {'type': 'dir' if item.type == 'dir' else 'file', 'name': item.name or ''}
        if item.type == 'dir' and idx < 30:
            entry.update(_lookup_bangumi_meta(item.name or ''))
        entries.append(entry)
    suggestions = suggest_rename_names(entries, instruction=instruction)
    rows = []
    for idx, item in enumerate(eligible):
        candidate = suggestions.get(idx, '')
        if not candidate:
            continue
        target = sanitize_ai_name(item.name or '', candidate, item.type == 'dir')
        if target != item.name:
            rows.append({'id': str(item.fileid), 'before': item.name or '', 'after': target, 'type': item.type, 'reason': ''})
    return _mark_conflicts(rows, items)
