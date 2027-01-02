"""
三维书架分区分类、缺卷缺话计算、探索匹配与参数解析纯逻辑。

本模块仅依赖标准库，不访问数据库、文件或外部网络。
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

# 与前端 modernBookstore/layout.ts 的 LEFT_BAY_LABELS 保持一致
DEFAULT_BAY_LABELS: tuple[str, str, str, str] = (
    "恋爱日常",
    "绅士向",
    "心理悬疑",
    "奇幻异世界",
)

# 与前端 modernBookstore/layout.ts 的 BAY_KEYWORDS 保持一致
DEFAULT_BAY_KEYWORDS: tuple[tuple[str, ...], ...] = (
    (
        "恋爱",
        "爱情",
        "纯爱",
        "日常",
        "校园",
        "百合",
        "青春",
        "治愈",
        "甜",
        "喜剧",
        "搞笑",
        "美食",
        "家庭",
        "ラブコメ",
        "恋愛",
        "日常系",
        "romance",
        "slice of life",
        "school",
        "yuri",
        "comedy",
        "wholesome",
        "romcom",
    ),
    (
        "绅士",
        "福利",
        "卖肉",
        "色气",
        "肉番",
        "后宫",
        "成人",
        "工口",
        "官能",
        "诱惑",
        "性感",
        "エロ",
        "ハーレム",
        "r18",
        "18x",
        "nsfw",
        "ecchi",
        "adult",
        "hentai",
        "lewd",
        "erotic",
        "harem",
        "fetish",
        "mature",
    ),
    (
        "心理",
        "悬疑",
        "推理",
        "惊悚",
        "恐怖",
        "黑暗",
        "致郁",
        "智斗",
        "犯罪",
        "侦探",
        "猎奇",
        "生存",
        "诡异",
        "郁",
        "ミステリー",
        "サスペンス",
        "ホラー",
        "psychological",
        "mystery",
        "thriller",
        "horror",
        "suspense",
        "crime",
        "detective",
        "dark",
        "survival",
        "gore",
        "tragedy",
    ),
    (
        "奇幻",
        "异世界",
        "转生",
        "穿越",
        "魔法",
        "冒险",
        "魔物",
        "勇者",
        "魔王",
        "地下城",
        "精灵",
        "剑与魔法",
        "ファンタジー",
        "異世界",
        "転生",
        "fantasy",
        "isekai",
        "magic",
        "adventure",
        "dungeon",
        "demon",
        "elf",
        "reincarnation",
        "supernatural",
    ),
)

_MATCH_STRIP_RE = re.compile(
    r"[\s\-_·・:：!！?？~～,，.。'\"“”‘’/\\()（）\[\]【】《》〈〉「」『』]+"
)
_MAX_SQL_INT = 2**63 - 1


def clamp_bay_index(value: int | None) -> int:
    """
    将书架分区编号限制在 0 至 3 之间。

    :param value: 原始分区编号，空值回退为 0
    :return: 合法的分区编号（0..3）
    """
    if value is None:
        return 0
    return max(0, min(3, int(value)))


def parse_id_list(raw: str, *, max_count: int = 200) -> list[int]:
    """
    解析逗号分隔的正整数编号列表并保持去重后的原始顺序。

    拒绝空串、空元素、非 ASCII 数字、超出 64 位有符号整数上限或数量超限的输入。

    :param raw: 逗号分隔的编号字符串
    :param max_count: 允许的最大编号数量，默认 200
    :return: 去重后的正整数编号列表
    :raises ValueError: 输入格式、范围或数量非法
    """
    if not raw:
        raise ValueError("编号列表不能为空")
    parts = raw.split(",")
    if len(parts) > max_count:
        raise ValueError(f"最多允许传入 {max_count} 个正整数编号")
    result: list[int] = []
    seen: set[int] = set()
    for part in parts:
        token = part.strip()
        if not token or not token.isascii() or not token.isdecimal() or len(token) > 19:
            raise ValueError(f"请传入最多 {max_count} 个以逗号分隔的正整数编号")
        value = int(token)
        if value < 1 or value > _MAX_SQL_INT:
            raise ValueError("编号超出有效范围")
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def parse_bay_rules(rules_json: str | None) -> tuple[list[str], ...]:
    """
    解析四个书架分区的自定义关键词规则。

    期望输入为长度为 4 的 JSON 数组字符串，每个元素为逗号分隔的关键词字符串。
    非法 JSON、结构不符或任一分区为空串时，该分区回退为默认关键词列表。

    :param rules_json: JSON 数组字符串，或 None 使用全部默认规则
    :return: 长度为 4 的关键词列表元组，关键词均已去空、转小写并去重
    """
    defaults = tuple(list(keywords) for keywords in DEFAULT_BAY_KEYWORDS)
    if not rules_json or not rules_json.strip():
        return defaults
    try:
        parsed = json.loads(rules_json)
    except (TypeError, ValueError):
        return defaults
    if not isinstance(parsed, list):
        return defaults
    result: list[list[str]] = []
    for idx in range(4):
        raw_entry = parsed[idx] if idx < len(parsed) else None
        if not isinstance(raw_entry, str):
            result.append(list(DEFAULT_BAY_KEYWORDS[idx]))
            continue
        tokens: list[str] = []
        seen: set[str] = set()
        for piece in raw_entry.replace("，", ",").split(","):
            keyword = piece.strip().lower()
            if keyword and keyword not in seen:
                seen.add(keyword)
                tokens.append(keyword)
        result.append(tokens if tokens else list(DEFAULT_BAY_KEYWORDS[idx]))
    return tuple(result)


def classify_bay(
    tags: Sequence[str],
    title: str,
    subtitle: str = "",
    summary: str = "",
    rules: Sequence[Sequence[str]] | None = None,
    default_bay: int = 0,
) -> int:
    """
    按标签高权重、标题与简介低权重将作品归入四个分区之一。

    标签命中计 3 分，标题、副标题或简介命中计 1 分；同一关键词命中标签后不再重复计简介分。
    无任何关键词命中（最高分为 0）时返回 ``default_bay``，不做跨分区均衡填充。

    :param tags: 作品标签列表
    :param title: 主标题
    :param subtitle: 副标题或原文标题，默认为空
    :param summary: 作品简介或路径摘要，默认为空
    :param rules: 四个分区的关键词序列；为 None 时使用默认规则
    :param default_bay: 未命中时的默认分区编号，自动限制在 0..3
    :return: 分区编号（0..3）
    """
    bay_rules = rules if rules is not None else DEFAULT_BAY_KEYWORDS
    tags_text = " ".join(str(tag) for tag in tags if tag).lower()
    meta_text = " ".join(str(part) for part in (title, subtitle, summary) if part).lower()
    best_idx = -1
    best_score = 0
    for idx, keywords in enumerate(bay_rules[:4]):
        score = 0
        for raw_kw in keywords:
            keyword = str(raw_kw).strip().lower()
            if not keyword:
                continue
            if keyword in tags_text:
                score += 3
            elif keyword in meta_text:
                score += 1
        if score > best_score:
            best_score = score
            best_idx = idx
    if best_idx < 0:
        return clamp_bay_index(default_bay)
    return best_idx


def _positive_int_numbers(items: Sequence[Mapping[str, Any]], field: str) -> set[int]:
    """
    提取有效在库条目中指定字段的正整数编号集合，忽略缺失、已移除与小数番外。

    :param items: 条目字典序列
    :param field: 编号字段名，如 ``volume_no`` 或 ``chapter_no``
    :return: 正整数编号集合
    """
    numbers: set[int] = set()
    for item in items:
        if item.get("missing") or item.get("removed_at") is not None:
            continue
        raw = item.get(field)
        if raw is None:
            continue
        value = float(raw)
        if value > 0 and value.is_integer():
            numbers.add(int(value))
    return numbers


def compute_number_gaps(items: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """
    按卷和话分别从 1 检查至已收录最大整数编号，生成缺号区间列表。

    忽略缺失与已移除条目以及小数番外，不推测未发行的后续尾卷。

    :param items: 包含 ``missing``、``volume_no``、``chapter_no`` 字段的条目字典序列
    :return: 键为 ``volumes`` 和 ``chapters`` 的缺号区间文本字典
    """
    result: dict[str, list[str]] = {}
    for label, field in (("volumes", "volume_no"), ("chapters", "chapter_no")):
        numbers = _positive_int_numbers(items, field)
        previous = 0
        gaps: list[str] = []
        for number in sorted(numbers):
            if number > previous + 1:
                gaps.append(
                    str(previous + 1) if number == previous + 2 else f"{previous + 1}–{number - 1}"
                )
            previous = number
        result[label] = gaps
    return result


def missing_integer_numbers(items: Sequence[Mapping[str, Any]], field: str) -> list[int]:
    """
    返回指定字段在 1 至已收录最大正整数之间的全部缺失整数编号。

    :param items: 条目字典序列
    :param field: 编号字段名，如 ``volume_no`` 或 ``chapter_no``
    :return: 升序排列的缺失正整数列表
    """
    numbers = _positive_int_numbers(items, field)
    if not numbers:
        return []
    max_number = max(numbers)
    return [num for num in range(1, max_number + 1) if num not in numbers]


def count_gaps(gaps: Mapping[str, Sequence[str]]) -> int:
    """
    统计缺号区间字典对应的缺失整数卷话总数。

    :param gaps: ``compute_number_gaps`` 返回的区间字典
    :return: 缺失整数条目总数
    """
    total = 0
    for ranges in gaps.values():
        for entry in ranges:
            if "–" in entry:
                start_s, end_s = entry.split("–", 1)
                total += int(end_s) - int(start_s) + 1
            elif entry.strip().isdigit():
                total += 1
    return total


def normalize_match_text(text: str) -> str:
    """
    规范化用于标题与作者精确比对的文本。

    执行 NFKC 归一化、大小写折叠并移除空白与常见标点符号。

    :param text: 原始标题、别名或作者名
    :return: 规范化后的匹配键
    """
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", str(text)).casefold()
    return _MATCH_STRIP_RE.sub("", normalized)


def _title_keys(values: Sequence[str | None]) -> set[str]:
    """
    将一组标题或别名转换为非空规范化匹配键集合。

    :param values: 原始标题序列
    :return: 去重后的规范化键集合
    """
    return {key for raw in values if raw and (key := normalize_match_text(raw))}


def match_explore_candidates(
    explore_items: Sequence[Mapping[str, Any]],
    local_series: Sequence[Mapping[str, Any]],
) -> dict[str, tuple[int, str]]:
    """
    基于规范化书名、别名与作者校验将探索条目保守匹配到本地系列。

    kzz.moe 不提供 Bangumi 或 ISBN 唯一编号，因此本函数仅做元数据精确比对：
    - 同名候选中若恰好一个系列同时命中作者，返回 ``exact_title_author``。
    - 若多个系列作者同时命中，或无作者可消除同名歧义，则跳过不猜。
    - 若仅一个系列命中标题，且双方未给出互相冲突的作者列表，返回 ``exact_title_unique``。

    :param explore_items: 探索条目序列，需含 ``comic_id``、``title`` 及可选 ``alt_titles``、``authors``
    :param local_series: 本地系列序列，需含 ``id`` 及标题、别名、作者、社团字段
    :return: 以 ``comic_id`` 为键、``(series_id, matched_by)`` 为值的匹配映射
    """
    index_by_title: dict[str, list[tuple[int, set[str]]]] = {}
    for series in local_series:
        series_id = series.get("id")
        if series_id is None:
            continue
        titles = _title_keys(
            [
                series.get("title"),
                series.get("title_zh"),
                series.get("title_ja"),
                series.get("title_en"),
                *(series.get("aliases") or ()),
            ]
        )
        if not titles:
            continue
        authors = _title_keys([*(series.get("authors") or ()), *(series.get("circles") or ())])
        entry = (int(series_id), authors)
        for key in titles:
            index_by_title.setdefault(key, []).append(entry)

    matches: dict[str, tuple[int, str]] = {}
    for item in explore_items:
        comic_id = str(item.get("comic_id") or "").strip()
        if not comic_id:
            continue
        titles = _title_keys([item.get("title"), *(item.get("alt_titles") or ())])
        if not titles:
            continue
        candidates: dict[int, set[str]] = {}
        for key in titles:
            for sid, series_authors in index_by_title.get(key, ()):
                candidates[sid] = series_authors
        if not candidates:
            continue
        explore_authors = _title_keys(item.get("authors") or ())
        if explore_authors:
            author_hits = [sid for sid, s_authors in candidates.items() if s_authors & explore_authors]
            if len(author_hits) == 1:
                matches[comic_id] = (author_hits[0], "exact_title_author")
                continue
            if len(author_hits) > 1:
                continue
        if len(candidates) == 1:
            only_sid, only_authors = next(iter(candidates.items()))
            if explore_authors and only_authors:
                # 双方均提供作者且完全不重叠时视为不同作品，避免误配
                continue
            matches[comic_id] = (only_sid, "exact_title_unique")
    return matches
