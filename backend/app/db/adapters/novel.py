"""
轻小说书架的独立 SQLite 索引与阅读记录，不写漫画数据表，也不修改原始文件。
"""

import json
import sqlite3
import time
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from typing import Any

from app.application.manga.parser import natural_sort_key
from app.application.manga.settings import get_manga_config_dir
from app.application.novel.library import ScannedBook

_SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, size INTEGER NOT NULL, stamp INTEGER NOT NULL,
    created REAL NOT NULL, present INTEGER NOT NULL DEFAULT 1, locked INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', series TEXT NOT NULL DEFAULT '', volume REAL,
    description TEXT NOT NULL DEFAULT '', publisher TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]', chapters INTEGER NOT NULL DEFAULT 0, characters INTEGER NOT NULL DEFAULT 0,
    cover INTEGER, error TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS book_series ON books(present, series);
CREATE TABLE IF NOT EXISTS aliases (source TEXT PRIMARY KEY, target TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS favorites (owner INTEGER, series TEXT, PRIMARY KEY(owner, series));
CREATE TABLE IF NOT EXISTS progress (
    owner INTEGER, book INTEGER, created REAL, chapter INTEGER, block INTEGER, percent REAL, finished INTEGER,
    revision INTEGER, updated REAL, PRIMARY KEY(owner, book, created));
CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY, owner INTEGER, book INTEGER, created REAL, chapter INTEGER, block INTEGER,
    excerpt TEXT NOT NULL, at REAL NOT NULL, UNIQUE(owner, book, created, chapter, block));
"""
_ORDER = {"created": "s.added DESC", "title": "s.name COLLATE NOCASE", "recent": "s.last_read DESC"}
_STATES = {
    "unread": " AND s.last_read IS NULL",
    "reading": " AND s.last_read IS NOT NULL AND s.finished<s.volumes",
    "finished": " AND s.finished=s.volumes",
}
_PROGRESS = ("LEFT JOIN progress p ON p.owner=? AND p.book=b.id AND p.created=b.created")


@contextmanager
def _store() -> Iterator[sqlite3.Connection]:
    """
    每次操作使用短连接并确保表结构存在。

    :yields: 覆盖单次事务的数据库连接
    """
    path = get_manga_config_dir() / "novel-library.sqlite3"
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)
        yield db


def known() -> dict[str, sqlite3.Row]:
    """
    读取文件指纹，未变化的书无需重新解析。

    :return: 以相对路径为键的索引记录
    """
    with _store() as db:
        return {row["name"]: row for row in db.execute("SELECT name, size, stamp, error FROM books")}


def publish(books: Iterable[ScannedBook]) -> None:
    """
    扫描全部完成后在同一事务更新索引，移除的书保留编号与阅读记录。

    :param books: 本次扫描到的全部文件
    """
    now = time.time()
    with _store() as db:
        aliases = dict(db.execute("SELECT source, target FROM aliases").fetchall())
        db.execute("UPDATE books SET present=0")
        for book in books:
            identity = book.identity
            if identity is None:
                db.execute("UPDATE books SET present=1 WHERE name=?", (book.name,))
                continue
            novel = book.novel
            metadata = novel.metadata if novel else None
            db.execute("INSERT OR IGNORE INTO books(name,size,stamp,created) VALUES (?,?,?,?)",
                       (book.name, book.size, book.stamp, now))
            db.execute(
                """UPDATE books SET present=1, size=?, stamp=?, description=?, publisher=?, language=?, tags=?,
                   chapters=?, characters=?, cover=?, error=? WHERE name=?""",
                (book.size, book.stamp, metadata.description if metadata else "",
                 metadata.publisher if metadata else "", metadata.language if metadata else "",
                 json.dumps(list(metadata.tags) if metadata else [], ensure_ascii=False),
                 len(novel.chapters) if novel else 0, sum(c.size for c in novel.chapters) if novel else 0,
                 novel.cover if novel else None, book.error, book.name))
            # 手动修改过的书名和归类不被重新扫描覆盖。
            db.execute("UPDATE books SET title=?, author=?, series=?, volume=? WHERE name=? AND locked=0",
                       (identity.title, identity.author, aliases.get(identity.series, identity.series),
                        identity.volume, book.name))


def _book(row: sqlite3.Row) -> dict[str, Any]:
    """
    转换单本记录，供详情和续读共用。

    :param row: 关联了当前读者进度的索引记录
    :return: 对外公开的字段
    """
    return {
        "id": row["id"], "title": row["title"], "author": row["author"], "series": row["series"],
        "volume": row["volume"], "file_path": row["name"], "file_size": row["size"], "chapters": row["chapters"],
        "characters": row["characters"], "error": row["error"], "locked": bool(row["locked"]),
        "cover_url": f"/api/v1/novel/covers/{row['id']}.jpg?v={row['stamp']}" if row["cover"] is not None else None,
        "percent": round(row["percent"] or 0, 1), "finished": bool(row["finished"]), "chapter": row["chapter"],
        "last_read_at": row["updated"],
    }


def _volume_key(book: dict[str, Any]) -> tuple:
    """
    按卷号排列，没有卷号的书按标题自然排序放在最后。

    :param book: 单本记录
    :return: 排序键
    """
    return book["volume"] is None, book["volume"] or 0.0, natural_sort_key(book["title"])


def _volumes(db: sqlite3.Connection, owner: int, names: list[str]) -> dict[str, list[dict[str, Any]]]:
    """
    一次取出多个系列的全部书籍，避免逐系列查询。

    :param db: 当前连接
    :param owner: 读者编号
    :param names: 系列名
    :return: 以系列名为键、按卷号排列的书籍
    """
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in db.execute(
            f"""SELECT b.*, p.chapter, p.percent, p.finished, p.updated FROM books b {_PROGRESS}
                WHERE b.present=1 AND b.series IN (SELECT value FROM json_each(?))""",
            (owner, json.dumps(names, ensure_ascii=False))):
        grouped[row["series"]].append(_book(row))
    return {name: sorted(books, key=_volume_key) for name, books in grouped.items()}


def _summary(name: str, books: list[dict[str, Any]], favorite: bool) -> dict[str, Any]:
    """
    汇总系列卡片所需的信息。

    :param name: 系列名
    :param books: 按卷号排列的书籍
    :param favorite: 是否收藏
    :return: 系列信息
    """
    return {
        "name": name, "favorite": favorite, "volumes": len(books),
        "finished": sum(book["finished"] for book in books),
        "author": next((book["author"] for book in books if book["author"]), ""),
        "cover_url": next((book["cover_url"] for book in books if book["cover_url"]), None),
        "characters": sum(book["characters"] for book in books),
        "broken": sum(bool(book["error"]) for book in books),
        "last_read_at": max((book["last_read_at"] for book in books if book["last_read_at"]), default=None),
    }


def listing(owner: int, page: int, count: int, *, q: str = "", state: str = "", favorite: bool = False,
            sort: str = "created") -> tuple[int, list[dict[str, Any]]]:
    """
    按系列分页查询书架。

    :param owner: 读者编号
    :param page: 从一开始的页码
    :param count: 每页条数
    :param q: 以空格分隔的关键词，匹配书名、系列、作者和标签
    :param state: ``unread``、``reading``、``finished`` 或空
    :param favorite: 是否只看收藏
    :param sort: 排序字段
    :return: 系列总数和当前页
    """
    sql = f"""FROM (SELECT b.series AS name, COUNT(*) AS volumes, MAX(b.created) AS added,
                 SUM(COALESCE(p.finished,0)) AS finished, MAX(p.updated) AS last_read
                 FROM books b {_PROGRESS} WHERE b.present=1 GROUP BY b.series) s
              LEFT JOIN favorites f ON f.owner=? AND f.series=s.name WHERE 1=1"""
    params: list[Any] = [owner, owner]
    for word in q.split():
        pattern = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += """ AND EXISTS (SELECT 1 FROM books k WHERE k.present=1 AND k.series=s.name
                   AND k.title||' '||k.series||' '||k.author||' '||k.tags LIKE ? ESCAPE '\\')"""
        params.append(f"%{pattern}%")
    sql += _STATES.get(state, "") + (" AND f.series IS NOT NULL" if favorite else "")
    order = _ORDER.get(sort, _ORDER["created"])
    with _store() as db:
        total = db.execute(f"SELECT COUNT(*) {sql}", params).fetchone()[0]
        rows = db.execute(f"SELECT s.name, f.series IS NOT NULL AS favorite {sql} ORDER BY {order}, s.name "
                          "LIMIT ? OFFSET ?", [*params, count, (page - 1) * count]).fetchall()
        books = _volumes(db, owner, [row["name"] for row in rows])
    return total, [_summary(row["name"], books[row["name"]], bool(row["favorite"])) for row in rows]


def series_detail(owner: int, name: str) -> dict[str, Any] | None:
    """
    读取系列及其全部书籍。

    :param owner: 读者编号
    :param name: 系列名
    :return: 系列信息、简介、标签与书籍；系列不存在时为 None
    """
    with _store() as db:
        books = _volumes(db, owner, [name]).get(name)
        if not books:
            return None
        favorite = db.execute("SELECT 1 FROM favorites WHERE owner=? AND series=?", (owner, name)).fetchone()
        rows = {row["id"]: row for row in db.execute(
            "SELECT id, description, publisher, tags FROM books WHERE present=1 AND series=?", (name,))}
    ordered = [rows[book["id"]] for book in books]
    tags = dict.fromkeys(tag for row in ordered for tag in json.loads(row["tags"]))
    return {
        **_summary(name, books, favorite is not None), "books": books, "tags": list(tags)[:30],
        "description": next((row["description"] for row in ordered if row["description"]), ""),
        "publisher": next((row["publisher"] for row in ordered if row["publisher"]), ""),
    }


def recent(owner: int, limit: int) -> list[dict[str, Any]]:
    """
    列出最近在读的书，每个系列只取最近打开的一本，已读完的不再出现。

    :param owner: 读者编号
    :param limit: 返回条数上限
    :return: 按最近阅读时间倒序的书籍
    """
    with _store() as db:
        rows = db.execute(f"""SELECT b.*, p.chapter, p.percent, p.finished, p.updated FROM books b {_PROGRESS}
                              WHERE b.present=1 AND p.updated IS NOT NULL ORDER BY p.updated DESC LIMIT 300""",
                          (owner,)).fetchall()
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        found.setdefault(row["series"], _book(row))
    return [book for book in found.values() if not book["finished"]][:limit]


def find(book_id: int) -> sqlite3.Row | None:
    """
    读取当前在库的书。

    :param book_id: 书籍编号
    :return: 索引记录；不存在时为 None
    """
    with _store() as db:
        return db.execute("SELECT * FROM books WHERE id=? AND present=1", (book_id,)).fetchone()


def edit(book_id: int, *, title: str, author: str, series: str, volume: float | None) -> bool:
    """
    手动修改书名与归类，之后重新扫描不再覆盖。

    :param book_id: 书籍编号
    :param title: 书名
    :param author: 作者
    :param series: 系列名
    :param volume: 卷号
    :return: 书籍存在时返回 True
    """
    with _store() as db:
        return db.execute("UPDATE books SET title=?, author=?, series=?, volume=?, locked=1 WHERE id=? AND present=1",
                          (title, author, series, volume, book_id)).rowcount == 1


def rename_series(name: str, target: str) -> bool:
    """
    重命名系列；目标已存在时两个系列合并，收藏随之迁移，以后扫描到的新卷也归入新名称。

    :param name: 原系列名
    :param target: 新系列名
    :return: 原系列存在时返回 True
    """
    with _store() as db:
        changed = db.execute("UPDATE books SET series=? WHERE series=?", (target, name)).rowcount
        if changed:
            db.execute("UPDATE OR REPLACE favorites SET series=? WHERE series=?", (target, name))
            db.execute("UPDATE aliases SET target=? WHERE target=?", (target, name))
            db.execute("INSERT OR REPLACE INTO aliases VALUES (?,?)", (name, target))
            db.execute("DELETE FROM aliases WHERE source=target")
        return changed > 0


def set_favorite(owner: int, name: str, enabled: bool) -> None:
    """
    收藏或取消收藏系列。

    :param owner: 读者编号
    :param name: 系列名
    :param enabled: 是否收藏
    """
    with _store() as db:
        if enabled:
            db.execute("INSERT OR IGNORE INTO favorites VALUES (?,?)", (owner, name))
        else:
            db.execute("DELETE FROM favorites WHERE owner=? AND series=?", (owner, name))


def state(key: tuple[int, int, float]) -> dict[str, Any]:
    """
    读取阅读位置，没有记录时从头开始。

    :param key: ``(owner, book, created)`` 隔离键
    :return: 章节、段落、百分比、读完标记和版本号
    """
    with _store() as db:
        row = db.execute("""SELECT chapter, block, percent, finished, revision FROM progress
                            WHERE owner=? AND book=? AND created=?""", key).fetchone()
    if row is None:
        return {"chapter": 1, "block": 0, "percent": 0.0, "finished": False, "revision": 0}
    return {**dict(row), "finished": bool(row["finished"])}


def save(key: tuple[int, int, float], *, chapter: int, block: int, percent: float, finished: bool,
         revision: int) -> bool:
    """
    仅允许基于最近版本提交，其他设备的新进度不会被旧页面覆盖。

    :param key: ``(owner, book, created)`` 隔离键
    :param chapter: 从一开始的章节序号
    :param block: 章节内的段落序号
    :param percent: 全书百分比
    :param finished: 是否已读完
    :param revision: 客户端持有的版本号
    :return: 成功写入时返回 True
    """
    values = (chapter, block, percent, int(finished))
    with _store() as db:
        if revision == 0:
            result = db.execute("INSERT OR IGNORE INTO progress VALUES (?,?,?,?,?,?,?,1,?)", (*key, *values, time.time()))
        else:
            result = db.execute(
                """UPDATE progress SET chapter=?, block=?, percent=?, finished=?, revision=revision+1, updated=?
                   WHERE owner=? AND book=? AND created=? AND revision=?""", (*values, time.time(), *key, revision))
        return result.rowcount == 1


def mark_finished(key: tuple[int, int, float], chapters: int, finished: bool) -> None:
    """
    从详情页直接标为已读或未读，版本号递增以便其他设备同步。

    :param key: ``(owner, book, created)`` 隔离键
    :param chapters: 章节总数
    :param finished: 是否已读完
    """
    # 未读时清除最近阅读时间，保留版本号以免旧设备覆盖本次重置。
    values = (max(1, chapters), 0, 100.0, 1) if finished else (1, 0, 0.0, 0)
    with _store() as db:
        db.execute("""INSERT INTO progress VALUES (?,?,?,?,?,?,?,1,?) ON CONFLICT(owner,book,created) DO UPDATE SET
                      chapter=excluded.chapter, block=excluded.block, percent=excluded.percent,
                      finished=excluded.finished, revision=progress.revision+1, updated=excluded.updated""",
                   (*key, *values, time.time() if finished else None))


def bookmarks(key: tuple[int, int, float]) -> list[dict[str, Any]]:
    """
    按阅读顺序列出书签。

    :param key: ``(owner, book, created)`` 隔离键
    :return: 书签编号、位置、摘录和创建时间
    """
    with _store() as db:
        return [dict(row) for row in db.execute(
            """SELECT id, chapter, block, excerpt, at FROM bookmarks WHERE owner=? AND book=? AND created=?
               ORDER BY chapter, block""", key)]


def add_bookmark(key: tuple[int, int, float], chapter: int, block: int, excerpt: str) -> None:
    """
    添加书签，同一位置只保留一条。

    :param key: ``(owner, book, created)`` 隔离键
    :param chapter: 章节序号
    :param block: 段落序号
    :param excerpt: 供列表辨认的原文摘录
    """
    with _store() as db:
        db.execute("""INSERT OR REPLACE INTO bookmarks(owner,book,created,chapter,block,excerpt,at)
                      VALUES (?,?,?,?,?,?,?)""", (*key, chapter, block, excerpt, time.time()))


def remove_bookmark(key: tuple[int, int, float], bookmark_id: int) -> None:
    """
    删除书签。

    :param key: ``(owner, book, created)`` 隔离键
    :param bookmark_id: 书签编号
    """
    with _store() as db:
        db.execute("DELETE FROM bookmarks WHERE id=? AND owner=? AND book=? AND created=?", (bookmark_id, *key))
