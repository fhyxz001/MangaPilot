"""
同人志元数据迁移、字段锁、搜索与个人书架测试，仅使用临时 SQLite。
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def test_doujin_global_visibility(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    同人志入口默认可见，管理端修改后重新加载配置仍按布尔值返回，且可覆盖同名环境变量。

    :param tmp_path: 隔离配置文件及运行目录。
    :param monkeypatch: 隔离进程环境与配置服务。
    """
    key = 'DOUJIN_GLOBAL_ENABLED'
    monkeypatch.setenv('CONFIG_DIR', str(tmp_path))
    monkeypatch.delenv(key, raising=False)
    from app.api.endpoints import system
    from app.application.configuration import RuntimeSettingsService
    from app.runtime import config

    env_file = tmp_path / 'app.env'
    monkeypatch.setattr(config, 'get_env_path', lambda: env_file)
    runtime = RuntimeSettingsService(config.Settings(_env_file=env_file, _secrets_dir=None))
    monkeypatch.setattr(system, 'get_runtime_settings', lambda: runtime)
    assert system.get_global_setting('mangapilot').data[key] is True
    for enabled in (False, True):
        assert runtime.update_many({key: enabled})[key][0] is True
        assert system.get_global_setting('mangapilot').data[key] is enabled
        runtime = RuntimeSettingsService(config.Settings(_env_file=env_file, _secrets_dir=None))
        monkeypatch.setattr(system, 'get_runtime_settings', lambda: runtime)
        assert runtime.snapshot(include={key}) == {key: enabled}

    # 进程已设置环境变量时：未写入 app.env 前沿用环境变量且不自动写盘，网页修改后写入并优先于环境变量生效。
    env_file.unlink(missing_ok=True)
    monkeypatch.setenv(key, '0')
    runtime = RuntimeSettingsService(config.Settings(_env_file=env_file, _secrets_dir=None))
    monkeypatch.setattr(system, 'get_runtime_settings', lambda: runtime)
    assert system.get_global_setting('mangapilot').data[key] is False
    assert not env_file.exists()
    for env_value, enabled in (('0', True), ('true', False)):
        monkeypatch.setenv(key, env_value)
        assert runtime.update_many({key: enabled})[key][0] is True
        assert system.get_global_setting('mangapilot').data[key] is enabled
        runtime = RuntimeSettingsService(config.Settings(_env_file=env_file, _secrets_dir=None))
        monkeypatch.setattr(system, 'get_runtime_settings', lambda: runtime)
        assert runtime.snapshot(include={key}) == {key: enabled}


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    从旧版索引升级，保留原始作品编号和建档时间。

    :param tmp_path: 临时配置根。
    :param monkeypatch: 隔离配置和阅读记录。
    """
    monkeypatch.setenv('CONFIG_DIR', str(tmp_path))
    from app.db.adapters import doujin, manga_reader

    monkeypatch.setattr(doujin, 'get_manga_config_dir', lambda: tmp_path)
    monkeypatch.setattr(manga_reader, 'get_manga_config_dir', lambda: tmp_path)
    with closing(sqlite3.connect(tmp_path / 'doujin-index.sqlite3')) as db, db:
        db.execute('''CREATE TABLE works(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, size INTEGER,
                    stamp INTEGER, pages INTEGER, created REAL, present INTEGER NOT NULL DEFAULT 1)''')
        db.execute('INSERT INTO works VALUES (12, ?, 20, 3, 25, 42, 1)',
                   ('目录/(C102) [星 (小 王)] 午后阳光 (原作) [汉化] [Digital].cb7',))
    return doujin


def test_migration_and_manual_fields(library):
    """
    修改一类标签后保留该字段和手动标题，其他字段仍可刮削。

    :param library: 旧版索引。
    """
    row = library.detail(12)
    assert row['title'] == '午后阳光' and row['author'] == '小 王'
    tags = {(tag['namespace'], tag['value']) for tag in row['tags']}
    assert {('group', '星'), ('artist', '小 王'), ('parody', '原作'), ('event', 'C102'), ('language', 'chinese')} <= tags
    library.edit(12, 4, title='新版标题', tags=[tag for tag in row['tags'] if tag['namespace'] != 'group'])
    library.publish([(row['name'], 21, 4, 25)])
    library.apply_scrape(12, title='错误标题', tags=[('group', 'bad'), ('artist', 'ABC')],
                         page_count=29, rating=4.5, source_url='https://e-hentai.org/g/1/0123456789/')
    row = library.detail(12)
    assert row['created'] == 42 and row['title'] == '新版标题' and row['title_locked']
    assert row['author'] == 'ABC' and row['scrape_status'] == 'pageDiff'
    assert not any(tag['namespace'] == 'group' for tag in row['tags'])
    assert library.listing(1, 20, '新版标 artist:abc$ -group:bad status:pageDiff')[0] == 1
    library.publish([])
    assert library.listing(1, 20, '新版标')[0] == 0


def test_search_and_preferences(library):
    """
    验证中文短词、三元索引、排除、引号、进度和收藏的用户隔离。

    :param library: 旧版索引。
    """
    row = library.detail(12)
    library.publish([(row['name'], 20, 3, 25), ('目录/午后阳光 2', 4, 5, 0)])
    assert library.listing(1, 1, '午后阳')[0] == 2
    assert library.listing(1, 2, '午后 -"阳光 2" pages:>20 artist:"小 王"$')[0] == 1
    assert library.listing(1, 2, 'artist:小$')[0] == 0
    assert library.authors('pages:>0', 1) == [{'author': '小 王', 'count': 1}]
    library.edit(12, 1, finished=True, favorite=True)
    assert library.listing(1, 5, 'is:read is:favorite author:"小 王"$', 'recent', 1)[1][0]['page'] == 25
    assert library.listing(1, 5, 'is:favorite', 'recent', 2)[0] == 0
    assert library.listing(1, 5, 'is:unread', 'recent', 2)[0] == 2
    author = '甲 "乙" \\ 丙'
    library.edit(12, 1, tags=[{'namespace': 'artist', 'value': author}])
    assert library.listing(1, 5, f'author:{json.dumps(author)}$ pages:>0')[0] == 1
    assert library.listing(1, 5, 'artist:"小 王"$')[0] == 0
    assert library.listing(1, 5, '"甲 \\"乙\\""')[0] == 1
    library.apply_scrape(12, title='新作品', tags=[('artist', '丙')], page_count=25, rating=3, source_url='')
    assert library.detail(12)['author'] == author


def test_library_api(library, tmp_path, monkeypatch):
    """
    验证本地原作跳转、合集、动态筛选、标签迁移预览和黑名单。

    :param library: 临时旧版索引。
    :param tmp_path: 临时主库位置。
    :param monkeypatch: 替换会话工厂。
    """
    from app.api.endpoints import doujin_library as api

    engine = create_engine(f'sqlite:///{tmp_path / "local.db"}')
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(api, 'SessionFactory', factory)
    api.MangaSeries.__table__.create(engine)
    with factory.begin() as session:
        session.add(api.MangaSeries(title='书名', aliases=['原作'], metadata_source='bangumi', metadata_id='22'))
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.get_current_active_superuser] = lambda: SimpleNamespace(id=3)
    try:
        with TestClient(app) as client:
            row = client.get('/items/12').json()['data']
            assert row['page_count'] == 25 and row['cover_url'] and row['file_path'].startswith('/doujin/')
            assert row['originals'][0]['url'] == 'https://bgm.tv/subject/22'
            assert client.post('/items/12', json={'favorite': True}).json()['data']['favorite']
            assert client.get('/authors?q=pages:>0').json()['data']['authors'][0]['count'] == 1
            collection = client.post('/groups', json={'name': '星', 'ids': [12]}).json()['data']['collections'][0]
            assert collection['tags'] and collection['ids'] == [12]
            assert library.listing(1, 2, f'collection:{collection["id"]}', owner=3)[0] == 1
            assert library.listing(1, 2, f'collection:{collection["id"]}', owner=1)[0] == 0
            assert client.post('/groups', json={'name': '未读', 'q': 'is:unread'}).json()['data']['filters']
            assert client.delete(f'/groups/{collection["id"]}').json()['data']['collections'] == []
            rule = {'namespace': 'group', 'value': '星', 'target': {'namespace': 'custom', 'value': '夜空'}}
            assert client.post('/rules', json=rule).json()['data']['count'] == 1
            assert library.listing(1, 2, 'group:星')[0] == 1
            assert client.post('/rules', json={**rule, 'apply': True}).json()['data']['ids'] == [12]
            assert library.listing(1, 2, 'custom:夜空')[0] == 1
            assert client.post('/rules', json={**rule['target'], 'apply': True}).json()['data']['count'] == 1
            assert library.listing(1, 2, 'custom:夜空')[0] == 0
    finally:
        engine.dispose()


def test_doujin_ids_is_reading_and_recent(library, tmp_path, monkeypatch):
    """
    验证 /doujin/items 的 ids、is:reading/is:started、last_read_at 以及 /doujin/recent 排序。
    """
    from app.api.endpoints import doujin as api
    from app.db.adapters import manga_reader

    monkeypatch.setattr(api, 'index', library)
    monkeypatch.setattr(api, 'store', manga_reader)
    row = library.detail(12)
    library.publish([
        (row['name'], 20, 3, 25),
        ('目录/在读作品.cbz', 10, 4, 20),
        ('目录/已读作品.cbz', 15, 5, 30),
    ])
    all_rows = {r['title']: r for r in library.listing(1, 20, owner=5)[1]}
    reading_id = all_rows['在读作品']['id']
    done_id = all_rows['已读作品']['id']

    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.get_current_active_superuser] = lambda: SimpleNamespace(id=5)
    with TestClient(app) as client:
        # 阅读库尚不存在时返回空列表且不创建空文件
        empty_recent = client.get('/recent?limit=24')
        assert empty_recent.status_code == 200 and empty_recent.json()['data']['items'] == []
        assert not (tmp_path / 'doujin-reader.sqlite3').exists()

        # 保存进度：在读（第 5/20 页）与已读（第 30/30 页，更新时间更晚）
        reading_created = all_rows['在读作品']['created']
        done_created = all_rows['已读作品']['created']
        assert manga_reader.save((5, reading_id, reading_created), 5, 20, False, 0, doujin=True)
        assert manga_reader.save((5, done_id, done_created), 30, 30, True, 0, doujin=True)
        with manga_reader._store(doujin=True) as rdb:
            rdb.execute('UPDATE progress SET updated=100.0 WHERE item=?', (reading_id,))
            rdb.execute('UPDATE progress SET updated=300.0 WHERE item=?', (done_id,))

        assert [r['id'] for r in client.get('/items?q=is:reading').json()['data']['items']] == [reading_id]
        assert [r['id'] for r in client.get('/items?q=is:started').json()['data']['items']] == [reading_id]
        ids_data = client.get(f'/items?ids=12,{reading_id}').json()['data']
        assert ids_data['total'] == 2
        assert {r['id'] for r in ids_data['items']} == {12, reading_id}
        by_id = {r['id']: r for r in ids_data['items']}
        assert by_id[12]['last_read_at'] is None
        assert by_id[reading_id]['last_read_at'] == 100.0
        assert client.get('/items?ids=0').status_code == 422

        recent_resp = client.get('/recent?limit=24')
        assert recent_resp.status_code == 200
        recent_items = recent_resp.json()['data']['items']
        # 仅返回有进度的作品，未读完优先
        assert [r['id'] for r in recent_items] == [reading_id, done_id]
        assert recent_items[0]['last_read_at'] == 100.0
        assert recent_items[1]['last_read_at'] == 300.0
        assert recent_resp.json()['data']['items'][0]['file_path'].startswith('/doujin/')
