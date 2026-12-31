"""
虚拟合集、动态分类和标签清洗；不修改目录结构和原文件。
"""

import json

from app.db.adapters import doujin


def groups(owner: int) -> dict:
    """
    读取当前用户的合集成员、汇总标签和保存的搜索谓词。

    :param owner: 读者编号。
    """
    with doujin._index() as db:
        filters = []
        collections = {}
        for row in db.execute('SELECT id,name,q FROM shelves WHERE owner=? ORDER BY id', (owner,)):
            if row['q'] is not None:
                filters.append(dict(row))
            else:
                collections[row['id']] = {'id': row['id'], 'name': row['name'], 'ids': [], 'tags': []}
        for shelf_id, work_id in db.execute('''SELECT m.shelf_id,m.work_id FROM members m
            JOIN shelves s ON s.id=m.shelf_id JOIN works w ON w.id=m.work_id
            WHERE s.owner=? AND w.present=1 ORDER BY m.rowid''', (owner,)):
            collections[shelf_id]['ids'].append(work_id)
        for shelf_id, ns, value in db.execute('''SELECT DISTINCT m.shelf_id,t.namespace,t.value FROM members m
            JOIN shelves s ON s.id=m.shelf_id JOIN works w ON w.id=m.work_id JOIN tags t ON t.work_id=m.work_id
            WHERE s.owner=? AND w.present=1 ORDER BY t.namespace,t.value''', (owner,)):
            collections[shelf_id]['tags'].append({'namespace': ns, 'value': value})
        return {'collections': list(collections.values()), 'filters': filters}


def save(owner: int, shelf_id: int | None, name: str, ids: list[int] | None, q: str | None) -> None:
    """
    原子替换当前用户的虚拟成员或筛选表达式，不改作品的阅读位置。

    :param owner: 读者编号。
    :param shelf_id: 已有分类编号，创建时为空。
    :param name: 分类名。
    :param ids: 静态合集成员。
    :param q: 动态筛选表达式。
    """
    with doujin._index() as db:
        if shelf_id is None:
            shelf_id = db.execute('INSERT INTO shelves(owner,name,q) VALUES (?,?,?)', (owner, name, q)).lastrowid
        elif not db.execute('UPDATE shelves SET name=?,q=? WHERE id=? AND owner=?', (name, q, shelf_id, owner)).rowcount:
            raise LookupError('分类不存在')
        db.execute('DELETE FROM members WHERE shelf_id=?', (shelf_id,))
        if ids:
            result = db.execute('''INSERT OR IGNORE INTO members SELECT ?,j.value FROM json_each(?) j
                JOIN works w ON w.id=j.value WHERE w.present=1 ORDER BY j.key''', (shelf_id, json.dumps(ids)))
            if result.rowcount != len(set(ids)):
                raise LookupError('选择的作品已不在书架上')


def remove(owner: int, shelf_id: int) -> None:
    """
    删除当前用户的分类定义，不删除任何作品。

    :param owner: 读者编号。
    :param shelf_id: 分类编号。
    """
    with doujin._index() as db:
        if not db.execute('DELETE FROM shelves WHERE id=? AND owner=?', (shelf_id, owner)).rowcount:
            raise LookupError('分类不存在')
        db.execute('DELETE FROM members WHERE shelf_id=?', (shelf_id,))


def rule(namespace: str, value: str, target: dict | None, apply: bool) -> dict:
    """
    默认仅预览。明确应用才记录规则、更新命中作品，跳过手工锁定的源或目标字段。

    :param namespace: 源命名空间。
    :param value: 源标签值。
    :param target: 迁移或改名目标；空表示黑名单。
    :param apply: 是否提交。
    """
    dest = target['namespace'].lower() if target else None
    new = target['value'] if target else None
    with doujin._index() as db:
        db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        ids = [r[0] for r in db.execute('''SELECT t.work_id FROM tags t
            WHERE t.namespace=? AND t.value=? AND NOT EXISTS (
                SELECT 1 FROM locks l WHERE l.work_id=t.work_id AND l.namespace IN (?,?))
            ORDER BY t.work_id''', (namespace, value, namespace, dest))]
        if apply:
            db.execute('INSERT OR REPLACE INTO rules VALUES (?,?,?,?)', (namespace, value, dest, new))
            for work_id in ids:
                if target:
                    db.execute('''INSERT OR IGNORE INTO tags SELECT work_id,?,?,source FROM tags
                        WHERE work_id=? AND namespace=? AND value=?''', (dest, new, work_id, namespace, value))
                db.execute('DELETE FROM tags WHERE work_id=? AND namespace=? AND value=?', (work_id, namespace, value))
                doujin._refresh(db, work_id)
        return {'count': len(ids), 'ids': ids}
