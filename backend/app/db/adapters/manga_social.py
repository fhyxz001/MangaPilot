"""个人收藏与阅读记录查询：复用阅读器独立 SQLite 库，不改动主库结构。"""

import time
from collections import Counter
from typing import Any

from sqlalchemy import select

from app.db.adapters.manga_reader import _store
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory

_DEFAULT = {"favorite": False, "status": "none", "rating": 0, "note": ""}
_ACTIVE = (MangaItem.missing.is_(False), MangaItem.removed_at.is_(None), MangaItem.is_corrupt.is_(False),
           MangaItem.availability == "available")


def _preferences(owner: int, sid: int | None = None) -> dict:
    """按用户、系列和建档时间区分收藏，避免复用 ID 时串档。"""
    with _store() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS series_preferences (
            owner INTEGER NOT NULL, series INTEGER NOT NULL, created REAL NOT NULL,
            favorite INTEGER NOT NULL, status TEXT NOT NULL, rating INTEGER NOT NULL,
            note TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY(owner,series,created))""")
        sql = "SELECT * FROM series_preferences WHERE owner=?"
        rows = db.execute(sql, (owner,)) if sid is None else db.execute(sql + " AND series=?", (owner, sid))
        return {(r["series"], r["created"]): {**dict(r), "favorite": bool(r["favorite"])} for r in rows}


def preference(owner: int, sid: int, changes: dict | None = None) -> dict | None:
    """仅写入传入的偏好字段，收藏切换不会覆盖其他设备上的评分或笔记。"""
    with SessionFactory() as db:
        created = db.scalar(select(MangaSeries.created_at).where(MangaSeries.id == sid))
    if created is None:
        return None
    current = _preferences(owner, sid).get((sid, created), _DEFAULT)
    if changes:
        with _store() as db:
            db.execute("BEGIN IMMEDIATE")
            key = (owner, sid, created)
            row = db.execute("SELECT * FROM series_preferences WHERE owner=? AND series=? AND created=?", key).fetchone()
            current = {**(dict(row) if row else _DEFAULT), **changes}
            db.execute("INSERT OR REPLACE INTO series_preferences VALUES (?,?,?,?,?,?,?,?)",
                       (*key, int(current["favorite"]), current["status"], current["rating"], current["note"], time.time()))
    return {**{k: current[k] for k in _DEFAULT}, "favorite": bool(current["favorite"])}


def clear_history(owner: int, item_id: int | None = None, created: float | None = None) -> int:
    """只清除阅读器的页码进度，保留收藏、评分和书签。"""
    with _store() as db:
        if item_id is None:
            return db.execute("DELETE FROM progress WHERE owner=?", (owner,)).rowcount
        return db.execute("DELETE FROM progress WHERE owner=? AND item=? AND created=?", (owner, item_id, created)).rowcount


def _cover(path: str | None) -> str | None:
    """沿用现有本地封面接口。"""
    return f"/api/v1/manga/covers/{path}" if path else None


def history(owner: int, page: int, count: int) -> dict:
    """按最近打开时间分页，每卷一行；移出库的记录仍可清理。"""
    with _store() as store:
        total = store.execute("SELECT count(*) FROM progress WHERE owner=?", (owner,)).fetchone()[0]
        rows = store.execute("SELECT * FROM progress WHERE owner=? ORDER BY updated DESC,item DESC LIMIT ? OFFSET ?",
                             (owner, count, (page - 1) * count)).fetchall()
    result = []
    with SessionFactory() as db:
        stmt = (select(MangaItem, MangaSeries).outerjoin(MangaSeries, MangaSeries.id == MangaItem.series_id)
                .where(*_ACTIVE, MangaItem.id.in_([r["item"] for r in rows])))
        items = {(item.id, item.created_at): (item, series) for item, series in db.execute(stmt)}
        for row in rows:
            item, series = items.get((row["item"], row["created"]), (None, None))
            result.append({"id": row["item"], "created": row["created"], "available": item is not None,
                           "title": item.title if item else "已移出书库或暂不可读",
                           "series": (series.title_zh or series.title) if series else "",
                           "cover": _cover((item.cover_path if item else None) or (series.cover_path if series else None)),
                           "page": row["page"], "total": row["total"], "finished": bool(row["finished"]),
                           "updated": row["updated"]})
    return {"items": result, "total": total}


def _read_series(owner: int) -> dict[int, float]:
    """合并同系列历史，避免长篇仅凭卷数压过其他偏好。"""
    with _store() as store:
        rows = store.execute("SELECT item,created,finished FROM progress WHERE owner=?", (owner,)).fetchall()
    seen: dict[int, float] = {}
    with SessionFactory() as db:
        for start in range(0, len(rows), 500):
            batch = {(r["item"], r["created"]): r["finished"] for r in rows[start:start + 500]}
            stmt = select(MangaItem.id, MangaItem.created_at, MangaItem.series_id).where(
                MangaItem.id.in_([k[0] for k in batch]), MangaItem.series_id.is_not(None))
            for item, created, sid in db.execute(stmt):
                if (item, created) in batch:
                    seen[sid] = max(seen.get(sid, 0), 1 + batch[item, created])
    return seen


def _features(row: Any) -> list[tuple[str, str]]:
    """作者与标签使用独立命名空间。"""
    return [(kind, str(value).strip()) for kind, values in (("作者", row.authors), ("标签", row.tags))
            for value in dict.fromkeys(map(str, values or [])) if value.strip()]


def shelf(owner: int, view: str, page: int, count: int) -> dict:
    """从本地喜好及真实阅读记录提取作者、标签偏好，推荐未读在库漫画。"""
    prefs = _preferences(owner)
    recommend = view == "recommend"
    seen = _read_series(owner) if recommend else {}
    stmt = select(MangaSeries.id, MangaSeries.created_at, MangaSeries.title, MangaSeries.title_zh,
                  MangaSeries.cover_path, MangaSeries.authors, MangaSeries.tags, MangaSeries.rating, MangaSeries.updated_at)
    with SessionFactory() as db:
        if recommend:
            available = set(db.scalars(select(MangaItem.series_id).where(*_ACTIVE).distinct()))
            rows = db.execute(stmt).all()
        else:
            ids = [sid for sid, created in prefs]
            rows = [row for i in range(0, len(ids), 500) for row in db.execute(stmt.where(MangaSeries.id.in_(ids[i:i+500])))]
    profile: Counter = Counter()
    if recommend:
        for row in rows:
            pref = prefs.get((row.id, row.created_at), _DEFAULT)
            weight = seen.get(row.id, 0) + 4 * pref["favorite"] + {"want": 1, "read": 2, "dropped": -4}.get(pref["status"], 0)
            if pref["rating"]:
                weight += pref["rating"] - 6
            for key in _features(row):
                profile[key] += weight * (2 if key[0] == "作者" else 1)
    result = []
    for row in rows:
        pref = prefs.get((row.id, row.created_at), _DEFAULT)
        reason = ""
        if recommend:
            if row.id not in available or row.id in seen or pref["rating"] or pref["status"] not in ("none", "want"):
                continue
            features = _features(row)
            score = sum(profile[key] for key in features) + 3 * (pref["status"] == "want") + 2 * pref["favorite"]
            if score < 0:
                continue
            matches = sorted((key for key in features if profile[key] > 0), key=profile.get, reverse=True)
            reason = " · ".join(f"{k}：{v}" for k, v in matches[:2]) or (
                "来自想读清单" if pref["status"] == "want" else "收藏未读" if pref["favorite"] else "未读作品 · 按评分与更新排序")
            order = (score, row.rating or 0, row.updated_at, row.id)
        else:
            if not any(pref[k] != _DEFAULT[k] for k in _DEFAULT):
                continue
            if view != "all" and not (pref["favorite"] if view == "favorite" else pref["status"] == view):
                continue
            order = (pref["updated"], row.id)
        result.append((order, {"id": row.id, "title": row.title_zh or row.title, "authors": row.authors or [],
                               "cover": _cover(row.cover_path), "reason": reason, **{k: pref[k] for k in _DEFAULT}}))
    result.sort(key=lambda pair: pair[0], reverse=True)
    return {"total": len(result), "items": [data for _, data in result[(page - 1)*count:page*count]]}
