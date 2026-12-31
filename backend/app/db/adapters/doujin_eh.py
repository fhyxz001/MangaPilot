"""EH 任务、翻译和本地设置仅保存在独立的同人志索引。"""

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager

from app.db.adapters import doujin


@contextmanager
def _store() -> Iterator[sqlite3.Connection]:
    """
    每次操作独立提交，不跨网络请求持有写锁。
    """
    with doujin._index() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS eh_jobs (
            id INTEGER PRIMARY KEY, state TEXT, updated REAL, url TEXT,
            reason TEXT DEFAULT '', candidates TEXT DEFAULT '[]')''')
        db.execute('''CREATE TABLE IF NOT EXISTS eh_config (
            id INTEGER PRIMARY KEY, paused INTEGER DEFAULT 0,
            cookie TEXT DEFAULT '', language TEXT DEFAULT 'both', dictionary TEXT DEFAULT '{}')''')
        if not db.execute('SELECT 1 FROM eh_config WHERE id=1').fetchone():
            db.execute('INSERT OR IGNORE INTO eh_config(id) VALUES (1)')
            db.commit()
        yield db


def settings() -> dict:
    """
    读取公开配置，凭据不回传。
    """
    with _store() as db:
        row = db.execute("SELECT language, cookie != '' AS configured, dictionary FROM eh_config WHERE id=1").fetchone()
        return {'language': row['language'], 'configured': bool(row['configured']),
                'dictionary': json.loads(row['dictionary'])}


def configure(language: str, cookie: str | None, dictionary: dict | None) -> None:
    """
    未传凭据或词典时保留旧值；传空字符串清除凭据。

    :param language: 显示语言。
    :param cookie: 站点凭据。
    :param dictionary: 名称翻译，不写回作品。
    """
    with _store() as db:
        db.execute('''UPDATE eh_config SET language=?,cookie=COALESCE(?,cookie),
                   dictionary=COALESCE(?,dictionary) WHERE id=1''',
                   (language, cookie, json.dumps(dictionary, ensure_ascii=False) if dictionary else None))


def schedule(ids: list[int] | None, url: str = '') -> dict:
    """
    幂等加入队列。仅重试已失败且仍在书架的作品，保留上次指定链接。

    :param ids: 指定作品，None 表示所有失败任务。
    :param url: 单本手动纠错链接。
    """
    with _store() as db:
        db.execute('BEGIN IMMEDIATE')
        if ids is None:
            queued = [r[0] for r in db.execute('''UPDATE eh_jobs SET state='pending', reason='', updated=?
                WHERE state='failed' AND id IN (SELECT id FROM works WHERE present=1) RETURNING id''', (time.time(),))]
        else:
            queued = []
            for work_id in dict.fromkeys(ids):
                result = db.execute('''INSERT INTO eh_jobs(id,state,updated,url)
                    SELECT id,'pending',?,? FROM works WHERE present=1 AND id=?
                    ON CONFLICT(id) DO UPDATE SET state='pending', updated=excluded.updated,
                    url=excluded.url, reason='', candidates='[]' WHERE state NOT IN ('running','pending')''',
                                    (time.time(), url, work_id))
                if result.rowcount:
                    queued.append(work_id)
        return {'queued': len(queued), 'ids': queued}


def pause(value: bool) -> None:
    """
    暂停只影响下一本，已在处理的请求正常结束。

    :param value: 是否暂停。
    """
    with _store() as db:
        db.execute('UPDATE eh_config SET paused=? WHERE id=1', (value,))


def take() -> sqlite3.Row | None:
    """
    仅在没有其他进程工作时认领最早任务；恢复意外退出后超过五分钟的任务。
    """
    with _store() as db:
        db.execute('BEGIN IMMEDIATE')
        config = db.execute('SELECT paused,cookie FROM eh_config WHERE id=1').fetchone()
        if config['paused']:
            return None
        db.execute("UPDATE eh_jobs SET state='pending' WHERE state='running' AND updated<?", (time.time() - 300,))
        return db.execute('''UPDATE eh_jobs SET state='running',updated=? WHERE id=(
            SELECT id FROM eh_jobs WHERE state='pending' ORDER BY updated,id LIMIT 1)
            AND NOT EXISTS(SELECT 1 FROM eh_jobs WHERE state='running')
            RETURNING id,url,? AS cookie''', (time.time(), config['cookie'])).fetchone()


def finish(work_id: int, state: str, reason: str = '', candidates: list[dict] | None = None) -> None:
    """
    只公开人工审核所需的最小候选信息。

    :param work_id: 作品编号。
    :param state: 任务状态。
    :param reason: 可公开的失败原因。
    :param candidates: 待确认的候选画廊。
    """
    options = [{k: entry[k] for k in ('title', 'source_url', 'page_count')} for entry in candidates or []]
    with _store() as db:
        db.execute('UPDATE eh_jobs SET state=?,updated=?,reason=?,candidates=? WHERE id=?',
                   (state, time.time(), reason, json.dumps(options), work_id))


def status(page: int = 1) -> dict:
    """
    返回任务统计、失败摘要与待处理列表，仅读取当前书架中的记录。

    :param page: 待处理列表页码。
    """
    with _store() as db:
        paused = db.execute('SELECT paused FROM eh_config WHERE id=1').fetchone()[0]
        counts = dict.fromkeys(('pending', 'running', 'failed', 'review', 'done'), 0)
        counts.update(db.execute('''SELECT state,count(*) FROM eh_jobs JOIN works USING(id)
            WHERE present=1 GROUP BY state'''))
        rows = db.execute('''SELECT id,name,state,reason,candidates FROM eh_jobs JOIN works USING(id)
            WHERE present=1 AND state IN ('failed','review') ORDER BY updated DESC,id LIMIT 20 OFFSET ?''',
                          ((page - 1) * 20,))
        failures = db.execute('''SELECT id,reason FROM eh_jobs JOIN works USING(id)
            WHERE present=1 AND state='failed' ORDER BY updated DESC LIMIT 100''')
        return {'paused': bool(paused), 'counts': counts, 'failures': [dict(row) for row in failures],
                'items': [{**row, 'candidates': json.loads(row['candidates'])} for row in rows]}
