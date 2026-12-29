"""
标题/搜索关键词解析兼容模块。

`app.domain.meta.metaanime` 依赖 `title_rules.parse_search_keyword` 返回 6 元组。
"""

from __future__ import annotations

import re
from typing import Optional

_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_SEASON_RE = re.compile(r"(?:S|Season\s*)(\d{1,2})\b", re.I)
_EP_RE = re.compile(r"(?:E|EP|Episode\s*)(\d{1,4})\b", re.I)


def parse_search_keyword(
    keyword: Optional[str],
) -> tuple[Optional[str], Optional[str], Optional[str], Optional[int], Optional[int], Optional[str]]:
    """
    解析搜索关键词，返回 `(key_type, cn_name, en_name, season, episode, year)`。
    """
    text = str(keyword or "").strip()
    if not text:
        return None, None, None, None, None, None

    year = None
    ym = _YEAR_RE.search(text)
    if ym:
        year = ym.group(1)

    season = None
    sm = _SEASON_RE.search(text)
    if sm:
        season = int(sm.group(1))

    episode = None
    em = _EP_RE.search(text)
    if em:
        episode = int(em.group(1))

    return None, text, None, season, episode, year
