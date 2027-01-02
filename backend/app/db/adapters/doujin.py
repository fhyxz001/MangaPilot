"""
内置同人志书架的独立 SQLite 索引，不写普通漫画系列表或原始文件。
"""

import json
import sqlite3
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import PurePosixPath
from typing import Any

from app.application.manga.parser import parse_doujin_name
from app.application.manga.settings import get_manga_config_dir
from app.db.adapters import doujin_search as search
from app.db.adapters import manga_reader

_SCHEMA = '''
CREATE TABLE IF NOT EXISTS works (
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, size INTEGER, stamp INTEGER,
    pages INTEGER, created REAL, present INTEGER NOT NULL DEFAULT 1);
CREATE TABLE metadata (
    work_id INTEGER PRIMARY KEY, title TEXT NOT NULL, title_source TEXT NOT NULL DEFAULT 'filename',
    author TEXT NOT NULL DEFAULT '', rating REAL, source_url TEXT NOT NULL DEFAULT '',
    page_count_hint INTEGER, scrape_status TEXT NOT NULL DEFAULT 'non-tag');
CREATE INDEX author_lookup ON metadata(author COLLATE NOCASE);
CREATE TABLE tags (
    work_id INTEGER, namespace TEXT, value TEXT, source TEXT NOT NULL,
    PRIMARY KEY(work_id, namespace, value));
CREATE INDEX tag_lookup ON tags(namespace, value COLLATE NOCASE, work_id);
CREATE TABLE aliases (namespace TEXT, alias TEXT, canonical TEXT, PRIMARY KEY(namespace,alias));
CREATE TABLE locks (work_id INTEGER, namespace TEXT, PRIMARY KEY(work_id,namespace));
CREATE TABLE favorites (owner INTEGER, work_id INTEGER, PRIMARY KEY(owner, work_id));
CREATE TABLE shelves (id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, name TEXT, q TEXT);
CREATE TABLE members (shelf_id INTEGER, work_id INTEGER, PRIMARY KEY(shelf_id, work_id));
CREATE TABLE rules (namespace TEXT, value TEXT, target_ns TEXT, target_value TEXT, PRIMARY KEY(namespace,value));
CREATE VIRTUAL TABLE work_fts USING fts5(content,tokenize='trigram');
'''


@contextmanager
def _index() -> Iterator[sqlite3.Connection]:
    """
    每次操作使用短连接；首次打开时在同一事务升级旧快照，保留编号及阅读关联。
    """
    path = get_manga_config_dir() / 'doujin-index.sqlite3'
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        if not db.execute('PRAGMA user_version').fetchone()[0]:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('PRAGMA user_version').fetchone()[0]:
                for statement in _SCHEMA.split(';'):
                    if statement.strip():
                        db.execute(statement)
                _parse_new(db)
                db.execute('PRAGMA user_version=1')
            db.commit()
        yield db


def _refresh(db: sqlite3.Connection, work_id: int) -> None:
    """
    原子更新作者分组和全文文档，原始相对路径始终可检索。

    :param db: 当前事务。
    :param work_id: 作品编号。
    """
    name, title = db.execute('SELECT name,title FROM works JOIN metadata ON id=work_id WHERE id=?',
                             (work_id,)).fetchone()
    tags = db.execute('SELECT namespace,value FROM tags WHERE work_id=? ORDER BY rowid', (work_id,)).fetchall()
    parts = PurePosixPath(name).parts
    fallback = parts[0] if len(parts) > 1 else '未分类'
    author = next((value for key, value in tags if key == 'artist'), fallback)
    db.execute('UPDATE metadata SET author=? WHERE work_id=?', (author, work_id))
    content = '\n'.join([title, name, author, *(value for _, value in tags)])
    db.execute('INSERT OR REPLACE INTO work_fts(rowid,content) VALUES (?,?)', (work_id, content))


def _clean_tags(db: sqlite3.Connection, tags: list) -> list[tuple[str, str]]:
    """
    按已确认的规则迁移或丢弃自动标签，循环规则最多遍历每个标签一次。

    :param db: 当前事务。
    :param tags: 来源标签列表。
    """
    rules = {(ns, value): (dest, new) for ns, value, dest, new in db.execute('SELECT * FROM rules')}
    cleaned = []
    for tag in tags:
        ns, value = (tag['namespace'], tag['value']) if isinstance(tag, dict) else tag
        pair = (ns.strip().lower(), value.strip())
        seen = set()
        while pair in rules and pair not in seen:
            seen.add(pair)
            pair = rules[pair]
        if all(pair):
            cleaned.append(pair)
    return cleaned


def _parse_new(db: sqlite3.Connection) -> None:
    """
    只补齐首次入库的作品，避免全量重扫覆盖手动和刮削结果。

    :param db: 当前事务。
    """
    for work_id, name in db.execute('SELECT id,name FROM works WHERE id NOT IN (SELECT work_id FROM metadata)'):
        title, tags = parse_doujin_name(name)
        db.execute('INSERT INTO metadata(work_id,title) VALUES (?,?)', (work_id, title))
        db.executemany("INSERT OR IGNORE INTO tags VALUES (?,?,?,'filename')",
                       ((work_id, *tag) for tag in _clean_tags(db, tags)))
        _refresh(db, work_id)


def known() -> dict[str, sqlite3.Row]:
    """
    读取文件指纹，未变化的作品无需再次打开压缩包。
    """
    with _index() as db:
        return {row['name']: row for row in db.execute('SELECT * FROM works')}


def publish(rows: list[tuple[str, int, int, int]]) -> None:
    """
    完整扫描后在同一事务发布快照，保留移出条目的编号和阅读关联。

    :param rows: 相对路径、字节数、纳秒时间戳与可读页数。
    """
    with _index() as db:
        db.execute('UPDATE works SET present=0 WHERE present=1')
        db.executemany('''INSERT INTO works(name,size,stamp,pages,created) VALUES(?,?,?,?,?)
            ON CONFLICT(name) DO UPDATE SET size=excluded.size, stamp=excluded.stamp,
            pages=excluded.pages, present=1''', ((*row, time.time()) for row in rows))
        _parse_new(db)
        db.execute('''UPDATE metadata SET scrape_status=CASE WHEN page_count_hint=works.pages THEN 'tagged'
                      ELSE 'pageDiff' END FROM works WHERE work_id=works.id AND page_count_hint>0
                      AND ((scrape_status='tagged' AND page_count_hint<>works.pages)
                      OR (scrape_status='pageDiff' AND page_count_hint=works.pages)) AND works.present=1''')


def _rows(db: sqlite3.Connection, sql: str, params: list[Any]) -> list[dict]:
    """
    分页后一次性提取命中作品的标签和锁，避免逐本查询。

    :param db: 已关联进度库的连接。
    :param sql: 过滤和排序条件。
    :param params: 占位符参数。
    """
    fields = '''SELECT w.*,m.title,m.title_source,m.author,m.rating,m.scrape_status,m.source_url,m.page_count_hint,
        f.work_id IS NOT NULL AS favorite,COALESCE(p.finished,0) AS finished,
        min(w.pages,COALESCE(p.page,0)) AS page,p.updated AS last_read_at'''
    rows = {r['id']: dict(r) for r in db.execute(fields + sql, params)}
    for row in rows.values():
        row.update(tags=[], title_locked=row['title_source'] == 'manual',
                   favorite=bool(row['favorite']), finished=bool(row['finished']))
    for work_id, ns, value, source, locked in db.execute('''SELECT t.*,l.work_id IS NOT NULL
        FROM tags t LEFT JOIN locks l USING(work_id,namespace)
        WHERE t.work_id IN (SELECT value FROM json_each(?)) ORDER BY t.namespace,t.value''', (json.dumps(list(rows)),)):
        rows[work_id]['tags'].append({'namespace': ns, 'value': value, 'source': source, 'locked': bool(locked)})
    return list(rows.values())


def listing(
    page: int,
    count: int,
    q: str = '',
    sort: str = 'id',
    owner: int = 0,
    ids: list[int] | None = None,
) -> tuple[int, list[dict]]:
    """
    查询当前同人志快照的总数与分页结果。

    :param page: 页码，从一开始
    :param count: 每页条数
    :param q: 搜索表达式
    :param sort: 排序键
    :param owner: 读者编号
    :param ids: 可选的作品编号筛选列表
    :return: 匹配总数与当前页作品记录
    """
    with _index() as db:
        search.connect_reader(db, get_manga_config_dir() / 'doujin-reader.sqlite3')
        db.execute('BEGIN')
        sql, params = search.where(q, owner, work_ids=ids)
        total = db.execute('SELECT COUNT(*)' + sql, params).fetchone()[0]
        order = search.ORDER.get(sort, 'w.id')
        return total, _rows(db, f'{sql} ORDER BY {order} LIMIT ? OFFSET ?', [*params, count, (page - 1) * count])


def recent(owner: int, limit: int = 24) -> list[dict]:
    """
    仅返回当前读者存在阅读进度记录的同人志作品。

    未读完的作品排在前面，同组内按最近阅读时间倒序排列。

    :param owner: 读者编号
    :param limit: 最大返回条数，限制在 1 至 50
    :return: 有阅读记录的作品列表
    """
    safe_limit = max(1, min(50, int(limit)))
    with _index() as db:
        search.connect_reader(db, get_manga_config_dir() / 'doujin-reader.sqlite3')
        sql, params = search.where('', owner)
        return _rows(
            db,
            f'{sql} AND p.updated IS NOT NULL ORDER BY COALESCE(p.finished,0) ASC, p.updated DESC, w.id DESC LIMIT ?',
            [*params, safe_limit],
        )


def authors(q: str, owner: int) -> list[dict]:
    """
    聚合当前条件下各作者的作品数量，不返回全库作品。

    :param q: 搜索条件。
    :param owner: 读者编号。
    """
    with _index() as db:
        search.connect_reader(db, get_manga_config_dir() / 'doujin-reader.sqlite3')
        sql, params = search.where(q, owner)
        return [dict(row) for row in db.execute('SELECT m.author,count(*) AS count' + sql +
                                                ' GROUP BY m.author COLLATE NOCASE ORDER BY m.author COLLATE NOCASE', params)]


def detail(work_id: int, owner: int = 0) -> dict | None:
    """
    返回作品元数据与当前读者信息。

    :param work_id: 作品编号。
    :param owner: 读者编号。
    """
    with _index() as db:
        search.connect_reader(db, get_manga_config_dir() / 'doujin-reader.sqlite3')
        rows = _rows(db, *search.where('', owner, work_id))
        return rows[0] if rows else None


def find(item_id: int) -> sqlite3.Row | None:
    """
    仅返回当前快照中的作品。

    :param item_id: 同人志索引编号。
    """
    with _index() as db:
        return db.execute('''SELECT w.*,m.title FROM works w JOIN metadata m ON w.id=m.work_id
                          WHERE present=1 AND id=?''', (item_id,)).fetchone()


def set_scrape_status(work_id: int, status: str) -> None:
    """
    更新刮削状态但不改动已有元数据。

    :param work_id: 作品编号。
    :param status: 刮削状态。
    """
    with _index() as db:
        db.execute('UPDATE metadata SET scrape_status=? WHERE work_id=?', (status, work_id))


def apply_scrape(work_id: int, *, title: str, tags: list, page_count: int | None,
                 rating: float | None, source_url: str) -> None:
    """
    原子合并已确认的刮削结果。用户清空的命名空间仍受锁保护，页数不替换本地实际值。

    :param work_id: 作品编号。
    :param title: 刮削标题。
    :param tags: 来源标签。
    :param page_count: 元数据页数。
    :param rating: 评分。
    :param source_url: 来源地址。
    """
    with _index() as db:
        db.execute('BEGIN IMMEDIATE')
        item = db.execute('SELECT pages FROM works WHERE id=? AND present=1', (work_id,)).fetchone()
        if not item:
            raise LookupError('同人志不存在')
        status = 'pageDiff' if page_count and page_count != item['pages'] else 'tagged'
        db.execute('UPDATE metadata SET scrape_status=?,rating=?,page_count_hint=?,source_url=? WHERE work_id=?',
                   (status, rating, page_count, source_url, work_id))
        if title:
            db.execute("UPDATE metadata SET title=?,title_source='scrape' WHERE work_id=? AND title_source!='manual'",
                       (title, work_id))
        locked = {r[0] for r in db.execute('SELECT namespace FROM locks WHERE work_id=?', (work_id,))}
        cleaned = [(ns, value) for ns, value in _clean_tags(db, tags) if ns not in locked]
        db.execute("DELETE FROM tags WHERE work_id=? AND source='scrape'", (work_id,))
        db.executemany('DELETE FROM tags WHERE work_id=? AND namespace=?', ((work_id, ns) for ns in {t[0] for t in cleaned}))
        db.executemany("INSERT OR IGNORE INTO tags VALUES (?,?,?,'scrape')", ((work_id, *tag) for tag in cleaned))
        _refresh(db, work_id)


def _edit_tags(db: sqlite3.Connection, work_id: int, tags: list[dict]) -> None:
    """
    只锁定发生增删的命名空间，保留其他标签的来源。

    :param db: 当前事务。
    :param work_id: 作品编号。
    :param tags: 修改后的完整标签列表。
    """
    old, new = defaultdict(set), defaultdict(set)
    for ns, value in db.execute('SELECT namespace,value FROM tags WHERE work_id=?', (work_id,)):
        old[ns].add(value)
    for tag in tags:
        new[tag['namespace'].lower()].add(tag['value'])
    for ns in old.keys() | new.keys():
        if old[ns] == new[ns]:
            continue
        db.execute('INSERT OR IGNORE INTO locks VALUES (?,?)', (work_id, ns))
        db.execute('DELETE FROM tags WHERE work_id=? AND namespace=?', (work_id, ns))
        db.executemany("INSERT INTO tags VALUES (?,?,?,'manual')", ((work_id, ns, val) for val in sorted(new[ns])))


def edit(work_id: int, owner: int, *, title: str | None = None, tags: list[dict] | None = None,
         favorite: bool | None = None, finished: bool | None = None, source_url: str | None = None) -> None:
    """
    修改元数据、收藏和阅读标记；进度通过原有版本机制更新，冲突时拒绝覆盖。

    :param work_id: 作品编号。
    :param owner: 读者编号。
    :param title: 手动标题。
    :param tags: 手动标签。
    :param favorite: 收藏开关。
    :param finished: 阅读完成标记。
    :param source_url: 用户指定的来源链接。
    """
    with _index() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM works WHERE id=? AND present=1', (work_id,)).fetchone()
        if not row:
            raise LookupError('同人志不存在')
        if title is not None:
            db.execute("UPDATE metadata SET title=?,title_source='manual' WHERE work_id=?", (title, work_id))
        if source_url is not None:
            db.execute('UPDATE metadata SET source_url=? WHERE work_id=?', (source_url, work_id))
        if tags is not None:
            _edit_tags(db, work_id, tags)
        if title is not None or tags is not None:
            _refresh(db, work_id)
        if favorite is not None:
            sql = 'INSERT OR IGNORE INTO favorites VALUES (?,?)' if favorite else 'DELETE FROM favorites WHERE owner=? AND work_id=?'
            db.execute(sql, (owner, work_id))
        if finished is not None:
            key = (owner, work_id, row['created'])
            state = manga_reader.state(key, doujin=True)
            if not row['pages'] or not manga_reader.save(key, row['pages'] if finished else 1, row['pages'],
                                                        finished, state['revision'], doujin=True):
                raise ValueError('无法更新阅读进度，请刷新后重试')
