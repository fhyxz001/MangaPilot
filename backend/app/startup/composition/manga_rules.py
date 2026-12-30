"""独立的漫画版本分组、版本完整度和追加式系列分类规则。"""

import hashlib
import json
import math
import sqlite3
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session, defer

from app.application.manga.settings import get_manga_config_dir
from app.db.adapters.manga import remember
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory


class Conflict(ValueError):
    """请求所依据的版本、归属或预览已过期。"""


class Version(BaseModel):
    """一个版本对应一个独立系列，版本语言不改写刮削所得的原作语言。"""

    model_config = ConfigDict(str_strip_whitespace=True)
    series_id: int = Field(gt=0, description="系列 ID")
    created: float = Field(description="系列建档时间，防止旧编号复用")
    label: str = Field(min_length=1, max_length=80, description="版本或汉化组名称")
    language: str = Field(min_length=1, max_length=32, description="版本语言")
    kind: Literal["volume", "chapter"] = Field(default="volume", description="完整度统计单位")
    total: int = Field(default=0, ge=0, le=100000, description="已知总数，零表示未知")


class Record(BaseModel):
    """以修订号避免多端编辑覆盖。"""

    model_config = ConfigDict(str_strip_whitespace=True)
    id: str = Field(default="", max_length=32, description="记录编号，新增留空")
    revision: int = Field(default=0, ge=0, description="编辑时携带上次修订号")
    name: str = Field(min_length=1, max_length=80, description="分组或规则名称")


class VersionGroup(Record):
    """分组不会合并或移动原系列。"""

    default_id: int = Field(gt=0, description="默认阅读版本系列 ID")
    members: list[Version] = Field(min_length=2, max_length=100, description="版本列表")

    @model_validator(mode="after")
    def check_members(self) -> Self:
        """每个系列只能作为一个版本，默认项须在组内。"""
        ids = {v.series_id for v in self.members}
        if len(ids) != len(self.members) or self.default_id not in ids:
            raise ValueError("请检查重复系列和默认版本")
        return self


_NUMBERS = {"year", "rating", "size", "count", "completeness"}


class Condition(BaseModel):
    """固定字段与比较运算符；不接受表达式、路径或 SQL。"""

    model_config = ConfigDict(str_strip_whitespace=True)
    field: Literal["title", "author", "tag", "status", "language", "edition", "publisher", "format", "source",
                   "year", "rating", "size", "count", "completeness"] = Field(description="条件字段")
    op: Literal["contains", "eq", "gte", "lte"] = Field(description="比较方式")
    value: str = Field(min_length=1, max_length=100, description="条件值")

    @model_validator(mode="after")
    def validate_value(self) -> Self:
        """对数字条件屏蔽空值、无穷大和不适用的运算符。"""
        if self.field in _NUMBERS:
            if self.op == "contains" or not math.isfinite(float(self.value)):
                raise ValueError("请设置有效数字条件")
        elif self.op not in {"contains", "eq"}:
            raise ValueError("文字条件仅支持包含或等于")
        return self

    def matches(self, facts: dict) -> bool:
        """缺失的数字不按零处理；列表字段逐元素比较。"""
        raw = facts[self.field]
        if self.field in _NUMBERS:
            if raw is None:
                return False
            value = float(self.value)
            return {"gte": raw >= value, "lte": raw <= value, "eq": raw == value}[self.op]
        values = [str(s).casefold() for s in (raw if isinstance(raw, list) else [raw]) if s]
        text = self.value.casefold()
        return text in values if self.op == "eq" else any(text in s for s in values)


class Rule(Record):
    """分类和标签为追加动作，分类以专用前缀写入现有书架标签。"""

    automatic: bool = Field(default=False, description="随调度触发")
    mode: Literal["all", "any"] = Field(default="all", description="满足全部或任意条件")
    conditions: list[Condition] = Field(min_length=1, max_length=16, description="匹配条件")
    category: str = Field(default="", max_length=50, description="分类名称")
    tags: list[str] = Field(default_factory=list, max_length=20, description="追加的标签")

    @model_validator(mode="after")
    def check_tags(self) -> Self:
        """去除空标签，至少保留一个有效动作。"""
        self.tags = list(dict.fromkeys(t for t in self.tags if t))
        if any(len(t) > 64 for t in self.tags) or not (self.tags or self.category):
            raise ValueError("至少填写一项分类或标签，标签最长 64 字")
        return self


@contextmanager
def _store(write: bool = False) -> Iterator[sqlite3.Connection]:
    """使用配置目录独立持久化，分组互斥检查和保存处于同一个写事务。"""
    with closing(sqlite3.connect(get_manga_config_dir() / "manga-versions.sqlite3", timeout=10)) as con, con:
        con.execute("CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, kind TEXT, payload TEXT)")
        if write:
            con.execute("BEGIN IMMEDIATE")
        yield con


def _list(con: sqlite3.Connection, kind: str) -> list[dict]:
    """仅解析指定类型的记录，按创建顺序返回。"""
    return [json.loads(row[0]) for row in con.execute("SELECT payload FROM records WHERE kind=? ORDER BY rowid", (kind,))]


def _valid_groups(db: Session, groups: list[dict]) -> list[dict]:
    """排除删除和重用的系列，默认版不存在时选取第一个有效版本。"""
    ids = {v["series_id"] for g in groups for v in g["members"]}
    if not ids:
        return []
    stamps = dict(db.execute(select(MangaSeries.id, MangaSeries.created_at).where(MangaSeries.id.in_(ids))).all())
    for group in groups:
        members = [v for v in group["members"] if stamps.get(v["series_id"]) == v["created"]]
        group["members"] = members
        if group["default_id"] not in {m["series_id"] for m in members}:
            group["default_id"] = members[0]["series_id"] if members else 0
    return groups


def version_defaults(db: Session) -> dict[int, int]:
    """返回每个在库分组成员到有效默认版本的映射，未分组系列不在映射中。"""
    with _store() as con:
        groups = _valid_groups(db, _list(con, "groups"))
    return {m["series_id"]: g["default_id"] for g in groups for m in g["members"]}


def hidden_version_ids(db: Session) -> list[int]:
    """供书架查询在分页、计数前排除非默认版。"""
    return [sid for sid, default in version_defaults(db).items() if sid != default]


def save(record: VersionGroup | Rule) -> dict:
    """持久化规则或分组，拒绝陈旧快照和跨组重复系列。"""
    kind = "groups" if isinstance(record, VersionGroup) else "rules"
    with _store(True) as con:
        rows = _list(con, kind)
        prior = next((row for row in rows if row["id"] == record.id), None)
        if (record.id and not prior) or record.revision != (prior or {}).get("revision", 0):
            raise Conflict("该记录已修改，请刷新后重试")
        if isinstance(record, VersionGroup):
            with SessionFactory() as db:
                groups = _valid_groups(db, [*rows, record.model_dump()])
            if len(groups[-1]["members"]) != len(record.members):
                raise Conflict("系列已删除或重新建档，请重新选择")
            occupied = {v["series_id"] for g in groups[:-1] if g["id"] != record.id for v in g["members"]}
            if any(m.series_id in occupied for m in record.members):
                raise Conflict("系列已属于其他版本组，请先从原组移除")
        data = {**record.model_dump(), "id": record.id or uuid4().hex, "revision": record.revision + 1}
        con.execute("INSERT INTO records VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                    (data["id"], kind, json.dumps(data, ensure_ascii=False)))
        return data


def remove(kind: str, key: str, revision: int) -> None:
    """仅移除定义，不改变库中数据。"""
    with _store(True) as con:
        if not any(row["id"] == key and row["revision"] == revision for row in _list(con, kind)):
            raise Conflict("记录不存在或已修改")
        con.execute("DELETE FROM records WHERE kind=? AND id=?", (kind, key))


def _inventory(db: Session, ids: set[int] | None = None) -> dict:
    """汇总可阅读文件，卷话独立去重；番外和未编号文件仍可通过目录阅读。"""
    result = defaultdict(lambda: {"volume": {}, "chapter": {}, "other": [], "size": 0, "format": set(), "count": 0})
    stmt = select(MangaItem.series_id, MangaItem.id, MangaItem.volume_no, MangaItem.chapter_no,
                  MangaItem.file_size, MangaItem.file_format, MangaItem.title).where(
        MangaItem.series_id.is_not(None), MangaItem.removed_at.is_(None), MangaItem.missing.is_(False),
        MangaItem.availability == "available", MangaItem.is_corrupt.is_(False))
    if ids is not None:
        stmt = stmt.where(MangaItem.series_id.in_(ids))
    for sid, item, vol, ch, size, fmt, title in db.execute(stmt.order_by(MangaItem.id)):
        stats = result[sid]
        stats["size"] += size
        stats["count"] += 1
        stats["format"].add(fmt)
        kind, n = ("chapter", ch) if ch is not None else ("volume", vol)
        if n is not None and 1 <= n <= 100000 and n == int(n):
            stats[kind].setdefault(int(n), item)
        else:
            stats["other"].append({"id": item, "title": title})
    return result


def _coverage(member: dict, stats: dict) -> dict:
    """用明确的出版总数计算完整度，未知总数仅标记已观察范围内的断号。"""
    slots = stats[member["kind"]]
    total = member["total"]
    end = max(total, max(slots, default=0))
    missing = []
    for n in range(1, end + 1):
        if n not in slots:
            missing.append(n)
            if len(missing) == 30:
                break
    return {"owned": len(slots), "end": end, "missing": missing, "missing_count": end - len(slots),
            "completeness": 100 * len(slots) / end if total and end else None,
            "first": slots[min(slots)] if slots else (stats["other"][0]["id"] if stats["other"] else None)}


def overview(series_id: int | None = None) -> dict:
    """返回当前分组与全局规则；只为请求范围汇总完整度。"""
    with _store() as con, SessionFactory() as db:
        groups = _valid_groups(db, _list(con, "groups"))
        if series_id:
            groups = [g for g in groups if any(m["series_id"] == series_id for m in g["members"])]
        ids = {m["series_id"] for g in groups for m in g["members"]}
        if series_id:
            ids.add(series_id)
        series = {s.id: {"id": s.id, "title": s.title_zh or s.title, "created": s.created_at, "language": s.language}
                  for s in db.execute(select(MangaSeries.id, MangaSeries.title, MangaSeries.title_zh,
                                             MangaSeries.created_at, MangaSeries.language).where(MangaSeries.id.in_(ids)))}
        inventory = _inventory(db, ids)
        for group in groups:
            for member in group["members"]:
                sid = member["series_id"]
                member.update(title=series[sid]["title"], **_coverage(member, inventory[sid]))
        return {"groups": groups, "current": series.get(series_id), "rules": _list(con, "rules")}


def reading_options(series_id: int) -> list[dict]:
    """按独立版本的卷话编号切换，未编号条目保留原题名。"""
    with SessionFactory() as db:
        stats = _inventory(db, {series_id})[series_id]
    return [{"id": item, "title": f"第 {n} {unit}"} for k, unit in (("volume", "卷"), ("chapter", "话"))
            for n, item in sorted(stats[k].items())] + stats["other"]


def _facts(series: MangaSeries, stats: dict, member: dict) -> dict:
    """同轮规则均使用执行前的标签集合，避免顺序改变分类结果。"""
    return {"title": [series.title, series.title_zh, series.title_ja, series.title_en, *(series.aliases or [])],
            "author": series.authors, "tag": series.tags, "status": series.status,
            "language": member.get("language") or series.language, "edition": member.get("label"),
            "source": series.metadata_source, "publisher": series.publisher, "year": series.year,
            "rating": series.rating, "size": stats["size"] / 1048576, "count": stats["count"],
            "format": list(stats["format"]), "completeness": _coverage(member, stats)["completeness"] if member else None}


def _changes(rules: list[Rule], series: MangaSeries, facts: dict) -> list[str]:
    """分类沿用普通标签索引，已有标签不删除、不重复添加。"""
    seen = {str(tag).casefold() for tag in series.tags or []}
    changes = []
    for rule in rules:
        predicate = all if rule.mode == "all" else any
        if predicate(condition.matches(facts) for condition in rule.conditions):
            for tag in [*rule.tags, *([f"分类：{rule.category}"] if rule.category else [])]:
                if tag.casefold() not in seen:
                    changes.append(tag)
                    seen.add(tag.casefold())
    return changes


def _execute(con: sqlite3.Connection, rules: list[Rule], preview: bool, token: str = "") -> dict:
    """预览不写主库；执行前重算摘要，写入时复核锁定和修改时间，保存历史快照。"""
    with SessionFactory() as db:
        groups = _valid_groups(db, _list(con, "groups"))
        members = {v["series_id"]: v for g in groups for v in g["members"]}
        inventory = _inventory(db)
        changes = []
        locked = 0
        for series in db.scalars(select(MangaSeries).options(defer(MangaSeries.summary)).order_by(MangaSeries.id)):
            facts = _facts(series, inventory[series.id], members.get(series.id, {}))
            additions = _changes(rules, series, facts)
            if additions and series.metadata_locked:
                locked += 1
            elif additions:
                changes.append((series, additions))
        rows = [{"id": s.id, "title": s.title_zh or s.title, "tags": tags, "updated": s.updated_at, "created": s.created_at}
                for s, tags in changes]
        digest = hashlib.sha256(json.dumps([[r.model_dump() for r in rules], rows], sort_keys=True).encode()).hexdigest()
        if token and token != digest:
            raise Conflict("书架或规则已变化，请重新预览")
        result = {"count": len(rows), "locked": locked, "rows": rows[:100], "token": digest, "changed": 0}
        if preview:
            return result
        for series, additions in changes:
            stamp = time.time()
            updated = db.execute(update(MangaSeries).where(
                MangaSeries.id == series.id, MangaSeries.created_at == series.created_at,
                MangaSeries.metadata_locked.is_(False), MangaSeries.updated_at == series.updated_at,
            ).values(tags=[*(series.tags or []), *additions], updated_at=stamp, metadata_updated_at=stamp)
              .execution_options(synchronize_session=False))
            if updated.rowcount:
                remember(db, series, "规则分类")
                result["changed"] += 1
        db.commit()
        return result


def classify(rule: Rule, token: str = "") -> dict:
    """手动预览或确认执行草稿，执行必须带预览摘要。"""
    with _store(bool(token)) as con:
        return _execute(con, [rule], not token, token)


def run_rules() -> dict:
    """供定时器或扫描结束后调用，仅处理启用自动执行的规则。"""
    with _store(True) as con:
        rules = [Rule.model_validate(row) for row in _list(con, "rules") if row["automatic"]]
        if not rules:
            return {"rules": 0, "changed": 0, "locked": 0}
        result = _execute(con, rules, False)
        return {"rules": len(rules), "changed": result["changed"], "locked": result["locked"]}
