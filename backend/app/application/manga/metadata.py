"""
漫画元数据刮削服务：支持 Bangumi / MangaDex / AniList 多源检索、
中日英别名/作者/社团/标签/连载状态归一化、手动纠错匹配以及 ComicInfo.xml 回写。
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import httpx
from sqlalchemy import select

from app.application.manga.comicinfo import (
    comicinfo_from_series_and_item,
    read_comicinfo,
    write_comicinfo,
)
from app.application.manga.settings import load_manga_settings
from app.db.models.manga import MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.runtime.log import logger

_USER_AGENT = "MangaPilot/1.0 (https://github.com/fhyxz001/MangaPilot)"
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_BANGUMI_VOLUME_SUFFIX_RE = re.compile(r"(?:\s*\(\d+\)|\s+第?\s*\d+\s*[卷册冊話话]|\s+(?:vol\.?|volume)\s*\d+)\s*$", re.I)


def _strip_html(text: Optional[str]) -> str:
    if not text:
        return ""
    return _HTML_TAG_RE.sub("", text).strip()


def _normalize_status(raw: Optional[str]) -> str:
    if not raw:
        return "unknown"
    text = str(raw).strip().lower()
    if text in {"ongoing", "releasing", "serializing", "连载中", "連載中"}:
        return "ongoing"
    if text in {"completed", "finished", "complete", "完结", "完結", "已完结"}:
        return "completed"
    if text in {"hiatus", "on hiatus", "休刊", "暂停"}:
        return "hiatus"
    if text in {"cancelled", "canceled", "discontinued", "腰斩", "停刊"}:
        return "cancelled"
    return "unknown"


def _extract_year(date_str: Optional[str]) -> Optional[int]:
    if not date_str:
        return None
    m = re.search(r"(19\d{2}|20\d{2})", str(date_str))
    return int(m.group(1)) if m else None


def _search_bangumi(query: str, *, limit: int = 8, token: str = "") -> list[dict[str, Any]]:
    headers = {"User-Agent": _USER_AGENT, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    results: list[dict[str, Any]] = []
    with httpx.Client(timeout=15.0, headers=headers, follow_redirects=True) as client:
        resp = client.post(
            "https://api.bgm.tv/v0/search/subjects",
            json={"keyword": query, "filter": {"type": [1]}},  # type 1 = Book/Manga
            params={"limit": min(max(limit * 3, 12), 20)},
        )
        resp.raise_for_status()
        items = (resp.json() or {}).get("data") or []
        for item in items:
            sid = item.get("id")
            name_ja = item.get("name") or ""
            name_zh = item.get("name_cn") or ""
            aliases: list[str] = []
            authors: list[str] = []
            circles: list[str] = []
            publisher = ""
            status = "unknown"
            for box in item.get("infobox") or []:
                key = str(box.get("key") or "")
                val = box.get("value")
                vals = [v.get("v") if isinstance(v, dict) else str(v) for v in val] if isinstance(val, list) else [str(val)]
                vals = [v.strip() for v in vals if v and str(v).strip()]
                if key in {"别名", "別名", "英文名"}:
                    aliases.extend(vals)
                elif key in {"作者", "作画", "原作", "著者"}:
                    authors.extend(vals)
                elif key in {"社团", "社團", "制作"}:
                    circles.extend(vals)
                elif key in {"出版社", "连载杂志", "連載雜誌"} and not publisher and vals:
                    publisher = vals[0]
                elif key in {"连载状态", "状态", "发售日"}:
                    st = _normalize_status(" ".join(vals))
                    if st != "unknown":
                        status = st
            tags = [t.get("name") for t in (item.get("tags") or []) if t.get("name")][:20]
            rating_obj = item.get("rating") or {}
            rating = rating_obj.get("score")
            results.append({
                "source": "bangumi",
                "id": str(sid),
                "title": name_zh or name_ja,
                "title_zh": name_zh or None,
                "title_ja": name_ja or None,
                "title_en": None,
                "aliases": list(dict.fromkeys([a for a in [name_zh, name_ja, *aliases] if a])),
                "authors": list(dict.fromkeys(authors)),
                "circles": list(dict.fromkeys(circles)),
                "tags": tags,
                "status": status,
                "publisher": publisher or None,
                "year": _extract_year(item.get("date")),
                "summary": item.get("summary") or "",
                "rating": float(rating) if rating else None,
                "cover_url": ((item.get("images") or {}).get("large") or (item.get("images") or {}).get("common")),
                "language": "ja",
            })
    # 优先将系列条目（无单行本卷号后缀、或标题更贴合查询）排在单卷之前
    q_lower = query.strip().lower()
    results.sort(
        key=lambda r: (
            1 if _BANGUMI_VOLUME_SUFFIX_RE.search(r.get("title_ja") or r.get("title") or "") else 0,
            0 if q_lower in (r.get("title_zh") or "").lower() or q_lower in (r.get("title_ja") or "").lower() else 1,
            len(r.get("title") or ""),
        )
    )
    return results[:limit]


def _search_mangadex(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    headers = {"User-Agent": _USER_AGENT}
    results: list[dict[str, Any]] = []
    with httpx.Client(timeout=15.0, headers=headers, follow_redirects=True) as client:
        resp = client.get(
            "https://api.mangadex.org/manga",
            params={
                "title": query,
                "limit": limit,
                "includes[]": ["author", "artist", "cover_art"],
                "contentRating[]": ["safe", "suggestive", "erotica"],
            },
        )
        resp.raise_for_status()
        for item in (resp.json() or {}).get("data") or []:
            attr = item.get("attributes") or {}
            titles = attr.get("title") or {}
            title_en = titles.get("en") or titles.get("ja-ro")
            title_ja = titles.get("ja")
            title_zh = titles.get("zh") or titles.get("zh-hk") or titles.get("zh-ro")
            aliases: list[str] = []
            for alt in attr.get("altTitles") or []:
                for lang, val in alt.items():
                    if not val:
                        continue
                    aliases.append(val)
                    if lang in {"zh", "zh-hk", "zh-hans", "zh-hant"} and not title_zh:
                        title_zh = val
                    elif lang == "ja" and not title_ja:
                        title_ja = val
                    elif lang == "en" and not title_en:
                        title_en = val
            authors: list[str] = []
            cover_file = None
            for rel in item.get("relationships") or []:
                rtype = rel.get("type")
                rattr = rel.get("attributes") or {}
                if rtype in {"author", "artist"} and rattr.get("name"):
                    authors.append(rattr["name"])
                elif rtype == "cover_art" and rattr.get("fileName"):
                    cover_file = rattr["fileName"]
            desc = attr.get("description") or {}
            summary = desc.get("zh") or desc.get("zh-hk") or desc.get("en") or desc.get("ja") or ""
            tags = [
                ((t.get("attributes") or {}).get("name") or {}).get("en")
                for t in (attr.get("tags") or [])
            ]
            tags = [t for t in tags if t][:20]
            cover_url = (
                f"/api/v1/manga/proxy-image?url={quote(f'https://uploads.mangadex.org/covers/{item['id']}/{cover_file}.256.jpg', safe='')}"
                if cover_file
                else None
            )
            results.append({
                "source": "mangadex",
                "id": str(item.get("id")),
                "title": title_zh or title_en or title_ja or query,
                "title_zh": title_zh or None,
                "title_ja": title_ja or None,
                "title_en": title_en or None,
                "aliases": list(dict.fromkeys([a for a in [title_zh, title_ja, title_en, *aliases] if a])),
                "authors": list(dict.fromkeys(authors)),
                "circles": [],
                "tags": tags,
                "status": _normalize_status(attr.get("status")),
                "publisher": None,
                "year": attr.get("year"),
                "summary": summary,
                "rating": None,
                "cover_url": cover_url,
                "language": attr.get("originalLanguage") or "ja",
            })
    return results


def _search_anilist(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    gql = """
    query ($search: String, $perPage: Int) {
      Page(perPage: $perPage) {
        media(search: $search, type: MANGA) {
          id
          title { romaji english native }
          synonyms
          status
          description(asHtml: false)
          genres
          tags { name }
          averageScore
          startDate { year }
          coverImage { large medium }
          staff(perPage: 10) {
            nodes { name { full native } }
          }
        }
      }
    }
    """
    headers = {"User-Agent": _USER_AGENT, "Content-Type": "application/json"}
    results: list[dict[str, Any]] = []
    with httpx.Client(timeout=15.0, headers=headers, follow_redirects=True) as client:
        resp = client.post(
            "https://graphql.anilist.co",
            json={"query": gql, "variables": {"search": query, "perPage": limit}},
        )
        resp.raise_for_status()
        media_list = (((resp.json() or {}).get("data") or {}).get("Page") or {}).get("media") or []
        for m in media_list:
            t = m.get("title") or {}
            title_en = t.get("english") or t.get("romaji")
            title_ja = t.get("native")
            syns = m.get("synonyms") or []
            authors = []
            for node in (m.get("staff") or {}).get("nodes") or []:
                nm = (node.get("name") or {}).get("native") or (node.get("name") or {}).get("full")
                if nm:
                    authors.append(nm)
            tags = list(dict.fromkeys([
                *(m.get("genres") or []),
                *[tg.get("name") for tg in (m.get("tags") or []) if tg.get("name")],
            ]))[:20]
            score = m.get("averageScore")
            results.append({
                "source": "anilist",
                "id": str(m.get("id")),
                "title": title_en or title_ja or query,
                "title_zh": None,
                "title_ja": title_ja or None,
                "title_en": title_en or None,
                "aliases": list(dict.fromkeys([a for a in [t.get("romaji"), title_en, title_ja, *syns] if a])),
                "authors": list(dict.fromkeys(authors)),
                "circles": [],
                "tags": tags,
                "status": _normalize_status(m.get("status")),
                "publisher": None,
                "year": (m.get("startDate") or {}).get("year"),
                "summary": _strip_html(m.get("description")),
                "rating": round(float(score) / 10.0, 2) if score else None,
                "cover_url": ((m.get("coverImage") or {}).get("large") or (m.get("coverImage") or {}).get("medium")),
                "language": "ja",
            })
    # 优先将系列条目（无单行本卷号后缀、或标题更贴合查询）排在单卷之前
    q_lower = query.strip().lower()
    results.sort(
        key=lambda r: (
            1 if _BANGUMI_VOLUME_SUFFIX_RE.search(r.get("title_ja") or r.get("title") or "") else 0,
            0 if q_lower in (r.get("title_zh") or "").lower() or q_lower in (r.get("title_ja") or "").lower() else 1,
            len(r.get("title") or ""),
        )
    )
    return results[:limit]


def search_metadata_candidates(
    query: str,
    *,
    sources: Optional[list[str]] = None,
    limit_per_source: int = 6,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """
    从多个公开漫画元数据源并发/顺序检索候选结果。
    返回 (candidates, errors_by_source)。
    """
    settings = load_manga_settings()
    selected = sources or settings.preferred_sources or ["bangumi", "mangadex", "anilist"]
    candidates: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    for source in selected:
        key = source.strip().lower()
        try:
            if key == "bangumi":
                candidates.extend(_search_bangumi(query, limit=limit_per_source, token=settings.bangumi_token))
            elif key == "mangadex":
                candidates.extend(_search_mangadex(query, limit=limit_per_source))
            elif key == "anilist":
                candidates.extend(_search_anilist(query, limit=limit_per_source))
        except Exception as error:
            logger.warning(f"刮削源 {key} 查询 '{query}' 失败：{error}")
            errors[key] = str(error)
    return candidates, errors


def apply_candidate_to_series(
    series_id: int,
    candidate: dict[str, Any],
    *,
    lock: bool = True,
    sync_comicinfo: bool = True,
) -> dict[str, Any]:
    """将选中的元数据源候选应用到系列记录，并可选批量回写 ComicInfo.xml。"""
    session = SessionFactory()
    try:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise ValueError(f"未找到系列 ID={series_id}")

        if candidate.get("title_zh"):
            series.title_zh = str(candidate["title_zh"])
        if candidate.get("title_ja"):
            series.title_ja = str(candidate["title_ja"])
        if candidate.get("title_en"):
            series.title_en = str(candidate["title_en"])
        if candidate.get("aliases"):
            series.aliases = list(dict.fromkeys([
                *(series.aliases or []),
                *[str(a) for a in candidate["aliases"] if a],
            ]))
        if candidate.get("authors"):
            series.authors = list(dict.fromkeys([str(a) for a in candidate["authors"] if a]))
        if candidate.get("circles"):
            series.circles = list(dict.fromkeys([str(c) for c in candidate["circles"] if c]))
        if candidate.get("tags"):
            series.tags = list(dict.fromkeys([str(t) for t in candidate["tags"] if t]))
        status = _normalize_status(candidate.get("status"))
        if status != "unknown":
            series.status = status
        if candidate.get("publisher"):
            series.publisher = str(candidate["publisher"])
        if candidate.get("year"):
            try:
                series.year = int(candidate["year"])
            except (TypeError, ValueError):
                pass
        if candidate.get("summary"):
            series.summary = str(candidate["summary"])
        if candidate.get("rating") is not None:
            try:
                series.rating = float(candidate["rating"])
            except (TypeError, ValueError):
                pass
        if candidate.get("language"):
            series.language = str(candidate["language"])
        if candidate.get("source"):
            series.metadata_source = str(candidate["source"])
        if candidate.get("id"):
            series.metadata_id = str(candidate["id"])
        series.metadata_locked = bool(lock)
        series.metadata_updated_at = time.time()
        series.updated_at = time.time()
        session.commit()
    finally:
        session.close()

    sync_result = sync_series_comicinfo(series_id) if sync_comicinfo else None
    return {"series_id": series_id, "synced": sync_result}


def sync_series_comicinfo(series_id: int) -> dict[str, Any]:
    """将系列的当前元数据批量写入该系列所有非缺失条目的 ComicInfo.xml。"""
    session = SessionFactory()
    ok_count = 0
    fail_count = 0
    messages: list[str] = []
    try:
        series = session.get(MangaSeries, series_id)
        if series is None:
            raise ValueError(f"未找到系列 ID={series_id}")
        items = session.execute(
            select(MangaItem).where(
                MangaItem.series_id == series_id,
                MangaItem.missing.is_(False),
                MangaItem.is_corrupt.is_(False),
            )
        ).scalars().all()
        for item in items:
            path = Path(item.file_path)
            if not path.exists():
                fail_count += 1
                messages.append(f"{item.file_name}: 文件不存在")
                continue
            info = comicinfo_from_series_and_item(series, item)
            ok, msg = write_comicinfo(path, info)
            if ok:
                ok_count += 1
                item.has_comicinfo = True
                item.comicinfo_json = info
                # 同步刷新 mtime_ns，避免下次增量扫描误判为外部变更
                try:
                    st = path.stat()
                    item.mtime_ns = int(st.st_mtime_ns)
                    item.file_size = 0 if path.is_dir() else int(st.st_size)
                except OSError:
                    pass
                item.updated_at = time.time()
            else:
                fail_count += 1
                messages.append(f"{item.file_name}: {msg}")
        session.commit()
    finally:
        session.close()
    return {"ok": ok_count, "failed": fail_count, "messages": messages[:20]}


def scrape_unmatched_series(*, limit: int = 20) -> dict[str, Any]:
    """批量自动刮削未锁定且缺少外部 metadata_id 的系列。"""
    settings = load_manga_settings()
    session = SessionFactory()
    try:
        rows = session.execute(
            select(MangaSeries)
            .where(MangaSeries.metadata_locked.is_(False))
            .limit(max(1, min(limit, 200)))
        ).scalars().all()
        targets = [
            (r.id, r.title)
            for r in rows
            if not r.metadata_id or r.metadata_source in {None, "comicinfo"}
        ]
    finally:
        session.close()

    matched = 0
    missed = 0
    details: list[dict[str, Any]] = []
    for sid, title in targets:
        candidates, errors = search_metadata_candidates(title, limit_per_source=2)
        if not candidates:
            missed += 1
            details.append({"series_id": sid, "title": title, "status": "missed", "errors": errors})
            continue
        best = candidates[0]
        try:
            apply_candidate_to_series(
                sid,
                best,
                lock=False,
                sync_comicinfo=settings.auto_sync_comicinfo,
            )
            matched += 1
            details.append({
                "series_id": sid,
                "title": title,
                "status": "matched",
                "source": best.get("source"),
                "matched_title": best.get("title"),
            })
        except Exception as error:
            missed += 1
            details.append({"series_id": sid, "title": title, "status": "error", "message": str(error)})
    return {"processed": len(targets), "matched": matched, "missed": missed, "details": details}


def read_item_comicinfo(item_id: int) -> dict[str, Any]:
    """读取条目当前磁盘上的 ComicInfo.xml（若无则回退生成建议模板）。"""
    session = SessionFactory()
    try:
        item = session.get(MangaItem, item_id)
        if item is None:
            raise ValueError(f"未找到条目 ID={item_id}")
        live = read_comicinfo(Path(item.file_path))
        series = session.get(MangaSeries, item.series_id) if item.series_id else None
        suggested = comicinfo_from_series_and_item(series, item) if series else {}
        return {
            "item_id": item.id,
            "file_name": item.file_name,
            "file_format": item.file_format,
            "has_comicinfo": live is not None,
            "comicinfo": live if live is not None else suggested,
        }
    finally:
        session.close()


def write_item_comicinfo(item_id: int, info: dict[str, Any]) -> dict[str, Any]:
    """写入自定义 ComicInfo.xml 到指定条目并刷新索引。"""
    session = SessionFactory()
    try:
        item = session.get(MangaItem, item_id)
        if item is None:
            raise ValueError(f"未找到条目 ID={item_id}")
        path = Path(item.file_path)
        ok, msg = write_comicinfo(path, info)
        if not ok:
            raise RuntimeError(msg)
        item.has_comicinfo = True
        item.comicinfo_json = info
        try:
            st = path.stat()
            item.mtime_ns = int(st.st_mtime_ns)
            item.file_size = 0 if path.is_dir() else int(st.st_size)
        except OSError:
            pass
        item.updated_at = time.time()
        session.commit()
        return {"ok": True, "message": msg}
    finally:
        session.close()
