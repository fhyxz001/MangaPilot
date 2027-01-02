"""
同人志字段化搜索。SQL 片段只来自固定字段和运算符，用户输入全部走绑定参数。
"""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

ORDER = {
    'id': 'w.id', 'created': 'w.created DESC, w.id DESC', 'title': 'm.title COLLATE NOCASE, w.id',
    'pages': 'w.pages DESC, w.id', 'rating': 'm.rating DESC, w.id', 'recent': 'p.updated DESC, w.id',
}
_TOKEN = re.compile(r'(?:[^\s"]+|"(?:[^"\\]|\\.)*")+')
_JOIN = ''' FROM works w JOIN metadata m ON m.work_id=w.id
    LEFT JOIN favorites f ON f.work_id=w.id AND f.owner=?
    LEFT JOIN reader.progress p ON p.owner=? AND p.item=w.id AND p.created=w.created
    WHERE w.present=1'''


def connect_reader(db: sqlite3.Connection, path: Path) -> None:
    """
    复用独立阅读库的版本和时间戳；未读过任何作品时用空视图，不写阅读库。

    :param db: 当前索引连接。
    :param path: 进度库路径。
    """
    if path.exists():
        db.execute('ATTACH DATABASE ? AS reader', (str(path),))
        if db.execute("SELECT 1 FROM reader.sqlite_master WHERE name='progress'").fetchone():
            return
        db.execute('DETACH DATABASE reader')
    db.execute("ATTACH DATABASE ':memory:' AS reader")
    db.execute('CREATE TABLE reader.progress(owner,item,created,page,finished,updated)')


def _decode(value: str) -> str:
    """
    解码带双引号的短语，支持作者名中的引号、反斜线和空格。

    :param value: 值或 JSON 字符串。
    """
    if value.startswith('"') and value.endswith('"'):
        try:
            return json.loads(value).encode('utf-8', errors='replace').decode('utf-8')
        except ValueError:
            return value[1:-1]
    return value


def _term(token: str, owner: int) -> tuple[str, list[Any]]:
    """
    编译单个搜索条件；不足三个字符时以子串查询补足 trigram 的长度限制。

    :param token: 不带排除前缀的条件。
    :param owner: 当前读者。
    """
    key, sep, value = token.partition(':')
    if not sep or token.startswith('"'):
        key, value = '', token
    key = key.lower()
    exact = value.endswith('$')
    value = _decode(value.removesuffix('$'))
    if key == 'pages' and (match := re.fullmatch(r'(>=|<=|>|<|=)?([0-9]{1,9})', value)):
        return f'w.pages {match[1] or "="} ?', [int(match[2])]
    if key == 'collection':
        return ('w.id IN (SELECT work_id FROM members JOIN shelves ON shelves.id=members.shelf_id '
                'WHERE shelf_id=? AND owner=?)', [value, owner])
    if key == 'status':
        return 'm.scrape_status=?', [value]
    if key == 'is':
        return {
            'favorite': 'f.work_id IS NOT NULL',
            'read': 'COALESCE(p.finished,0)=1',
            'unread': 'COALESCE(p.finished,0)=0',
            'reading': 'COALESCE(p.page,0)>0 AND COALESCE(p.finished,0)=0',
            'started': 'COALESCE(p.page,0)>0 AND COALESCE(p.finished,0)=0',
        }.get(value.lower(), '0'), []
    if key in ('title', 'author'):
        column = 'm.title' if key == 'title' else 'm.author'
        return (f'{column}=? COLLATE NOCASE' if exact else f'instr(lower({column}),lower(?))>0'), [value]
    if key:
        test = 't.value=? COLLATE NOCASE' if exact else 'instr(lower(t.value),lower(?))>0'
        return f'w.id IN (SELECT t.work_id FROM tags t WHERE t.namespace=? AND {test})', [key, value]
    if len(value) >= 3 and '\x00' not in value:
        return 'w.id IN (SELECT rowid FROM work_fts WHERE work_fts MATCH ?)', ['"' + value.replace('"', '""') + '"']
    return 'w.id IN (SELECT rowid FROM work_fts WHERE instr(lower(content),lower(?))>0)', [value]


def where(
    q: str,
    owner: int,
    work_id: int | None = None,
    work_ids: list[int] | None = None,
) -> tuple[str, list[Any]]:
    """
    将读者、快照和搜索条件组合成列表、计数及作者聚合共用的查询。

    :param q: 多个条件以空格连接
    :param owner: 当前读者
    :param work_id: 详情查询指定作品
    :param work_ids: 可选的作品编号白名单；空列表表示不匹配任何作品
    :return: SQL 条件片段与绑定参数列表
    """
    sql = _JOIN
    params: list[Any] = [owner, owner]
    if work_id is not None:
        return sql + ' AND w.id=?', [*params, work_id]
    if work_ids is not None:
        if not work_ids:
            return sql + ' AND 0', params
        sql += ' AND w.id IN (SELECT value FROM json_each(?))'
        params.append(json.dumps(work_ids))
    for token in _TOKEN.findall(q[:500]):
        condition, args = _term(token.removeprefix('-'), owner)
        negate = 'NOT ' if token.startswith('-') else ''
        sql += f' AND {negate}({condition})'
        params.extend(args)
    return sql, params
