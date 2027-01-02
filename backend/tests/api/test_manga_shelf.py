"""
书架搜索和文件统计的隔离回归测试。
"""

from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def test_series_filters_and_totals(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """
    验证标题和数组字段同时命中，状态、问题筛选和分页仍生效。

    :param monkeypatch: 替换端点会话工厂并在用例结束后还原
    :param tmp_path: 临时运行配置目录
    """
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    from app.api.endpoints import manga

    engine = create_engine("sqlite://")
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(manga, "SessionFactory", factory)
    try:
        manga.MangaSeries.__table__.create(engine)
        manga.MangaItem.__table__.create(engine)
        with factory.begin() as session:
            session.add_all([
                manga.MangaSeries(id=1, title="海边", status="ongoing"),
                manga.MangaSeries(id=2, title="小路", authors=["海边"], tags=["冒险"], status="ongoing"),
                manga.MangaSeries(id=3, title="山谷", aliases=["海边"], tags=["冒险"], status="completed"),
            ])
            session.flush()
            for index, missing in enumerate((False, True)):
                session.add(manga.MangaItem(
                    series_id=2, title="小路", file_path=f"/books/{index}.zip", file_name=f"{index}.zip",
                    file_format="zip", file_size=2048, missing=missing, is_corrupt=True, is_duplicate=missing,
                ))

        result = manga.list_series(
            q="海边", status="ongoing", tag=None, author=None, only_issues=False, sort="title", page=1, count=1,
        ).data
        assert result and result["total"] == 2
        assert len(result["items"]) == 1
        issues = manga.list_series(
            q="海边", status="all", tag="冒险", author="海", only_issues=True, sort="title", page=1, count=10,
        ).data
        assert issues and issues["total"] == 1
        book = issues["items"][0]
        assert book["id"] == 2
        assert book["item_count"] == book["corrupt_count"] == 1
        assert book["duplicate_count"] == 0
        assert book["total_size"] == 2048
        filtered = manga.list_series(
            None, "all", None, None, False, "size", 1, 24,
            metadata="unmatched", file_format="zip", min_mb=0.001, max_mb=0.003, added_days=7,
        ).data
        assert filtered["total"] == 1 and filtered["items"][0]["id"] == 2
        with factory() as db:
            dashboard = manga._dashboard_stats(db)
        assert dashboard["formats"] == [{"format": "zip", "size": 2048, "count": 1}]
        assert dashboard["daily"][-1]["count"] == 1
        assert dashboard["ranking"][0]["size"] == 2048

        empty = manga.list_series(
            q="冒险", status="completed", tag=None, author=None, only_issues=True, sort="year", page=1, count=10,
        ).data
        assert empty and empty["total"] == 0
    finally:
        engine.dispose()


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    """
    隔离所有漫画业务会话、设置、缓存和后台线程，不接触真实书库或在线服务。
    """
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    from app.api.endpoints import manga as api
    from app.application.manga import archive, ingest, metadata, scanner, settings
    from app.db.models.manga import MangaHistory, MangaIngestRecord, MangaItem, MangaSeries, MangaTask
    from app.startup.composition import manga as tasks

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    factory = sessionmaker(bind=engine, autoflush=False)
    for model in (MangaSeries, MangaItem, MangaIngestRecord, MangaHistory, MangaTask):
        model.__table__.create(engine)
    library = tmp_path / "books"
    library.mkdir()
    cfg = settings.MangaSettings(library_dirs=[str(library)], extract_covers=False, auto_sync_comicinfo=False)
    for module in (api, tasks, ingest, metadata, scanner):
        monkeypatch.setattr(module, "SessionFactory", factory)
        monkeypatch.setattr(module, "load_manga_settings", lambda: cfg)
    for module in (api, archive, scanner):
        monkeypatch.setattr(module, "get_cover_cache_dir", lambda: tmp_path)
    for module, name in ((scanner, "_scan_state"), (metadata, "_scrape_state"), (ingest, "_ingest_state")):
        monkeypatch.setattr(module, name, dict(getattr(module, name)))
    # 隔离详情请求；测试中的 101 对应临时失败后重试的系列。
    monkeypatch.setattr(metadata, "get_metadata_candidate", lambda source, sid: {
        "source": source, "id": sid, "title": "Retry" if sid == "101" else "Book 0",
    })
    monkeypatch.setattr(tasks, "_stopping", False)
    try:
        yield api, factory, library, cfg
    finally:
        tasks.stop()
        engine.dispose()


def _book(path, pages=("001.png",), color="red", info=None):
    """
    在临时目录生成真实、可校验的图片页与可选 ComicInfo。
    """
    import io
    import zipfile

    from PIL import Image

    from app.application.manga.comicinfo import build_comicinfo_xml

    buffer = io.BytesIO()
    Image.new("RGB", (12, 16), color).save(buffer, format="PNG")
    with zipfile.ZipFile(path, "w") as zf:
        for page in pages:
            zf.writestr(page, buffer.getvalue())
        if info:
            zf.writestr("ComicInfo.xml", build_comicinfo_xml(info))
    return path


@pytest.mark.parametrize('files', [False, True])
def test_local_delete_series(shelf, files):
    """
    预览不写入，分开验证仅移除索引与永久删除；保留同目录无关文件。
    """
    from app.application.manga import scanner

    api, factory, root, _ = shelf
    path = _book(root / 'Atlas Vol.01.cbz')
    other = root / 'notes.txt'
    other.write_text('keep')
    assert scanner.run_shelf_scan()['added'] == 1
    with factory() as db:
        sid = db.query(api.MangaSeries).one().id
    req = api.LocalDeleteRequest(series_ids=[sid], files=files)
    preview = api.local_delete(req).data
    assert path.exists() and preview['count'] == int(files)
    req.token = preview['token']
    assert api.local_delete(req).data == {'removed': [sid], 'pending': []}
    assert path.exists() != files and other.exists()
    with factory() as db:
        assert not db.query(api.MangaItem).count() and not db.query(api.MangaSeries).count()


def test_delete_volume_rechecks_and_rolls_back(shelf, monkeypatch):
    """
    校验卷册选择、过期快照、事务失败恢复与 115 归档保护。
    """
    from fastapi import HTTPException

    from app.application.manga import scanner

    api, factory, root, _ = shelf
    path = _book(root / 'Atlas Vol.01.cbz')
    cloud = _book(root / 'Atlas Vol.02.cbz')
    assert scanner.run_shelf_scan()['added'] == 2
    with factory.begin() as db:
        item = db.query(api.MangaItem).filter_by(file_path=str(path)).one()
        archived = db.query(api.MangaItem).filter_by(file_path=str(cloud)).one()
        archived.availability = 'archived_115'
        sid, iid, cloud_id = item.series_id, item.id, archived.id
    with pytest.raises(HTTPException):
        api.local_delete(api.LocalDeleteRequest(item_ids=[cloud_id], files=True))
    req = api.LocalDeleteRequest(item_ids=[iid], files=True)
    req.token = api.local_delete(req).data['token']

    def fail_before_commit(*_):
        """
        模拟文件暂存后数据库更新失败。
        """
        assert not path.exists()
        raise RuntimeError('索引更新失败')

    with monkeypatch.context() as patch:
        patch.setattr(api, 'recompute_duplicates', fail_before_commit)
        with pytest.raises(RuntimeError, match='索引更新失败'):
            api.local_delete(req)
    assert path.exists() and cloud.exists()
    req.series_ids, req.item_ids = [sid], []
    with pytest.raises(HTTPException):
        api.local_delete(req)
    req.token = ''
    req.token = api.local_delete(req).data['token']
    assert api.local_delete(req).data['removed'] == []
    assert cloud.exists() and not path.exists()
    with factory() as db:
        assert db.query(api.MangaItem).one().id == cloud_id


@pytest.mark.parametrize('location', ['child', 'root', 'former'])
def test_delete_image_volume_respects_local_boundary(shelf, tmp_path, location):
    """
    先索引图片卷再更改扫描目录，保留卷目录、非图片、子目录及同级未入选漫画。
    """
    from fastapi import HTTPException

    from app.application.manga import scanner

    api, factory, root, cfg = shelf
    folder = root / 'Pages'
    folder.mkdir()
    (folder / 'keep.txt').touch()
    (folder / 'sub').mkdir()
    (folder / 'sub' / 'keep.txt').touch()
    (folder / 'sub' / 'cover.jpg').touch()
    for i in range(12):
        (folder / f'{i}.png').write_bytes(b'page')
    assert scanner.run_shelf_scan()['added'] == 1
    with factory() as db:
        iid = db.query(api.MangaItem).one().id
    if location == 'root':
        cfg.library_dirs = [str(folder)]
    elif location == 'former':
        cfg.library_dirs = []
    other = _book(root / 'Keep.cbz')
    req = api.LocalDeleteRequest(item_ids=[iid], files=True)
    preview = api.local_delete(req).data
    assert preview['count'] == 12
    assert set(preview['paths']) == {str(folder / f'{i}.png') for i in range(12)}
    req.token = preview['token']
    with factory.begin() as db:
        db.get(api.MangaItem, iid).file_path = str(tmp_path)
    with pytest.raises(HTTPException):
        api.local_delete(req)
    with factory.begin() as db:
        db.get(api.MangaItem, iid).file_path = str(folder)
    api.local_delete(req)
    assert not list(folder.glob('*.png'))
    assert (folder / 'keep.txt').exists() and (folder / 'sub' / 'keep.txt').exists()
    assert (folder / 'sub' / 'cover.jpg').exists() and other.exists()


def test_delete_former_library_book_requires_current_preview(shelf, tmp_path):
    """
    脱离当前扫描目录后，只可确认删除索引匹配的指定文件，拒绝自传路径、错误格式和过期快照。
    """
    from fastapi import HTTPException
    from pydantic import ValidationError

    from app.application.manga import scanner

    api, factory, root, cfg = shelf
    target = _book(root / 'Atlas Vol.01.cbz')
    other = _book(root / 'Atlas Vol.02.cbz')
    assert scanner.run_shelf_scan()['added'] == 2
    cfg.library_dirs = [str(tmp_path / 'new-library')]
    cfg.ingest_library_dir = ''
    with factory() as db:
        iid = db.query(api.MangaItem).filter_by(file_path=str(target)).one().id
    with pytest.raises(ValidationError):
        api.LocalDeleteRequest.model_validate({'item_ids': [iid], 'files': True, 'path': str(other)})
    req = api.LocalDeleteRequest(item_ids=[iid], files=True)
    with factory.begin() as db:
        db.get(api.MangaItem, iid).file_format = 'pdf'
    with pytest.raises(HTTPException) as wrong_type:
        api.local_delete(req)
    assert wrong_type.value.status_code == 409
    with factory.begin() as db:
        db.get(api.MangaItem, iid).file_format = 'cbz'
    preview = api.local_delete(req).data
    assert preview['paths'] == [str(target)] and target.is_file()
    req.token = preview['token']
    with target.open('ab') as stream:
        stream.write(b'changed')
    with pytest.raises(HTTPException) as stale:
        api.local_delete(req)
    assert stale.value.status_code == 409 and target.is_file() and other.is_file()
    assert not scanner.index_paths({target: root}, force=True)['failures']
    with pytest.raises(HTTPException) as old_preview:
        api.local_delete(req)
    assert old_preview.value.status_code == 409
    req.token = ''
    req.token = api.local_delete(req).data['token']
    assert api.local_delete(req).data['pending'] == []
    assert not target.exists() and other.is_file()
    with factory() as db:
        assert db.get(api.MangaItem, iid) is None
        assert db.query(api.MangaItem).one().file_path == str(other)


def test_quality_copy_and_isolation(shelf, monkeypatch, tmp_path):
    """在临时书库核验优化副本、重复证据、隔离与恢复，不接触下载器。"""
    import threading
    import zipfile

    from app.application.manga import scanner
    from app.db.adapters import manga_quality as repo

    api, factory, root, cfg = shelf
    quality = api.manga_quality
    for module in (repo, quality):
        monkeypatch.setattr(module, 'SessionFactory', factory)
        monkeypatch.setattr(module, 'load_manga_settings', lambda: cfg)
    monkeypatch.setattr(repo, 'get_manga_config_dir', lambda: tmp_path)
    monkeypatch.setattr(repo, '_get_qbittorrent_module', lambda: None)
    monkeypatch.setattr(quality, '_state', {})
    monkeypatch.setattr(quality, '_stop', threading.Event())
    first = _book(root / 'Atlas Vol.01.cbz', ('1.png', '2.png'))
    second = root / 'Atlas Vol.02.cbz'
    original = first.read_bytes()
    second.write_bytes(original)
    assert scanner.run_shelf_scan()['added'] == 2
    quality._run_books(quality.Job(action='scan'))
    duplicate, = quality.report('duplicates', 1).data['items']
    assert duplicate['kind'] == 'exact' and duplicate['repeat'] == 1
    source = Path(duplicate['path'])
    repo.recover('isolate', duplicate, lambda _: None, threading.Lock())
    assert not source.exists() and Path(duplicate['keeper']['path']).read_bytes() == original
    assert api.review_items('recycle', 1, 20).data['total'] == 0
    isolated, = quality.report('vault', 1).data['items']
    repo.recover('restore', isolated, lambda _: None, threading.Lock())
    assert source.read_bytes() == original
    quality._run_books(quality.Job(action='optimize', item_id=duplicate['id']))
    output, = quality.report('all', 1).data['items']
    with zipfile.ZipFile(output['output']) as archive:
        assert archive.namelist() == ['00001.webp', '00002.webp']
    assert first.read_bytes() == second.read_bytes() == original


def test_updates_and_preflight(shelf, monkeypatch, tmp_path):
    """在没有外部服务时，查重、追更提醒与日历仍可使用。"""
    from datetime import datetime, timedelta, timezone

    from app.startup.composition import manga_follow, manga_preflight, manga_updates

    api, factory, _, _ = shelf
    for module in (api.manga_updates, manga_preflight):
        monkeypatch.setattr(module, 'SessionFactory', factory)
    monkeypatch.setattr(manga_follow, '_read', lambda: {})
    monkeypatch.setattr(manga_updates, 'get_manga_config_dir', lambda: tmp_path)
    with factory.begin() as db:
        db.add(api.MangaSeries(id=1, title='Atlas'))
        db.flush()
        db.add(api.MangaItem(series_id=1, title='Atlas', file_name='Atlas.cbz', file_path='Atlas.cbz',
                             file_format='cbz', volume_no=1))
    resource = api.manga_updates.Resource(title='Atlas 第1卷')
    check, = manga_preflight.inspect_resources([resource], [])
    assert check['warning'] and '在库 1/1' in check['label']
    for _ in range(2):
        manga_updates.record(1, {'title': 'Atlas', 'created': 1}, {'rule': {'kind': 'volume'}}, {}, [2], {1})
    assert api.manga_updates.inbox(1).data['unread'] == 1
    month = datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m')
    assert {e['kind'] for e in api.manga_updates.calendar(month).data} == {'ingest', 'update'}


def test_ai_settings_and_probe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """
    验证配置落盘、换址保护、密钥脱敏以及固定样例，不连接真实模型。

    :param monkeypatch: 隔离运行设置与模型请求
    :param tmp_path: 测试专用配置目录
    """
    monkeypatch.setenv('CONFIG_DIR', str(tmp_path))
    from app.adapters.external import manga_identify
    from app.api.endpoints import manga_health as health
    from app.runtime import config

    for field in ('LLM_BASE_URL', 'LLM_API_KEY', 'LLM_MODEL'):
        monkeypatch.delenv(field, raising=False)
    path = tmp_path / 'app.env'
    monkeypatch.setattr(config, 'get_env_path', lambda: path)
    settings = config.Settings.model_construct(LLM_API_KEY=None)
    monkeypatch.setattr(health, 'get_runtime_setting', lambda key, default: getattr(settings, key, default))
    monkeypatch.setattr(manga_identify, 'get_runtime_setting', health.get_runtime_setting)
    payload = {'LLM_BASE_URL': 'https://example.org/v1', 'LLM_MODEL': 'sample', 'LLM_API_KEY': 'dummy-key'}
    result = settings.update_settings(payload)
    assert all(ok for ok, _ in result.values())
    assert 'dummy-key' in path.read_text(encoding='utf-8')
    assert health.ai_settings().data == {'base_url': payload['LLM_BASE_URL'], 'model': 'sample', 'has_key': True}
    assert manga_identify.model_config() == ('https://example.org/v1/chat/completions', 'sample', 'dummy-key')
    assert settings.update_setting('LLM_BASE_URL', 'https://other.example')[0] is False
    assert settings.update_settings({'LLM_MODEL': 'new'})['LLM_MODEL'][0]
    assert settings.LLM_API_KEY == 'dummy-key'
    monkeypatch.setattr(health, 'identify_names', lambda names: [{'index': 0, 'title': '星海'}] if names == ['星海 第02卷.cbz'] else [])
    assert health.test_ai_connection().success
    captured = {}

    class _FakeResp:
        status_code = 200

        def json(self):
            return {'data': [{'id': 'gpt-4o-mini'}, {'id': 'deepseek-chat'}, {'id': 'gpt-4o-mini'}]}

    class _FakeReq:
        def __init__(self, headers=None, **kwargs):
            captured['headers'] = headers

        def request(self, method, url, **kwargs):
            captured['method'] = method
            captured['url'] = url
            return _FakeResp()

    monkeypatch.setattr(manga_identify, 'RequestUtils', _FakeReq)
    assert health.ai_models(health.ModelListQuery(base_url='https://example.org/v1')).data == ['deepseek-chat', 'gpt-4o-mini']
    assert captured['url'] == 'https://example.org/v1/models'
    assert captured['headers']['Authorization'] == 'Bearer dummy-key'
    assert health.ai_models(health.ModelListQuery(base_url='http://other.example/v1')).success is False
    assert health.ai_models(health.ModelListQuery(base_url='http://other.example/v1', api_key='temp-key')).data == [
        'deepseek-chat', 'gpt-4o-mini'
    ]
    assert captured['url'] == 'http://other.example/v1/models'
    assert captured['headers']['Authorization'] == 'Bearer temp-key'
    assert settings.update_setting('LLM_API_KEY', None)[0]
    assert not health.ai_settings().data['has_key']
    assert 'dummy-key' not in path.read_text(encoding='utf-8')
    monkeypatch.setenv('LLM_BASE_URL', 'https://example.org/v1')
    settings.update_settings({'LLM_BASE_URL': 'https://other.example', 'LLM_API_KEY': 'other'})
    assert settings.LLM_API_KEY is None


def test_management_health_and_identification(shelf, monkeypatch):
    """检查未归属条目、AI 回退、确认归属和重复提交保护，不调用远程服务。"""
    from fastapi import HTTPException

    from app.api.endpoints import manga_health as health
    from app.application.manga import scanner

    api, factory, root, _ = shelf
    monkeypatch.setattr(health, 'SessionFactory', factory)
    monkeypatch.setattr(health, 'identify_names', lambda names: [{'index': 0, 'title': 'Atlas', 'volume': 2}])
    source = _book(root / 'Atlas Vol.02.cbz')
    assert scanner.run_shelf_scan()['added'] == 1
    with factory.begin() as db:
        item = db.get(api.MangaItem, 1)
        item.series_id = None
    assert health.health('unbound', 1).data['counts']['unbound'] == 1
    with pytest.raises(HTTPException):
        health.identify(health.Identify(ids=[1], engine='ai', confirmed_names=['other.cbz']))
    result = health.identify(health.Identify(ids=[1], engine='ai', confirmed_names=[source.name])).data[0]
    assert result['volume'] == 2 and result['ai']
    payload = health.Assignment.model_validate({**result, 'target': 1})
    assert health.assign(payload).data['series_id'] == 1
    assert health.health('empty', 1).data['counts']['empty'] == 0
    with pytest.raises(HTTPException) as stale:
        health.assign(payload)
    assert stale.value.status_code == 409 and source.is_file()


def test_personal_library_and_opds(shelf, monkeypatch, tmp_path):
    """验证收藏、阅读历史及 OPDS 目录的独立认证、权限和实际链接。"""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.endpoints import manga_social
    from app.application.manga import scanner
    from app.db.adapters import manga_reader
    from app.db.adapters import manga_social as social

    api, factory, root, cfg = shelf
    monkeypatch.setattr(manga_social, 'SessionFactory', factory)
    monkeypatch.setattr(manga_social, 'load_manga_settings', lambda: cfg)
    monkeypatch.setattr(social, 'SessionFactory', factory)
    monkeypatch.setattr(manga_reader, 'get_manga_config_dir', lambda: tmp_path)
    src = _book(root / 'Atlas.cbz')
    assert scanner.run_shelf_scan()['added'] == 1
    with factory() as db:
        created = db.get(api.MangaItem, 1).created_at
    assert social.preference(1, 1, {'favorite': True})['favorite']
    assert social.shelf(1, 'favorite', 1, 20)['total'] == 1
    assert social.shelf(1, 'recommend', 1, 20)['total'] == 1
    assert manga_reader.save((1, 1, created), 1, 1, True, 0)
    assert social.shelf(1, 'recommend', 1, 20)['total'] == 0
    assert social.history(1, 1, 20)['total'] == 1
    app = FastAPI()
    app.include_router(api.router, prefix='/manga')
    monkeypatch.setenv('MANGAPILOT_OPDS_TOKEN', 't' * 36)
    with TestClient(app) as client:
        path = '/manga/social/opds'
        assert client.get(path).status_code == 401
        assert client.get(path + '/download/1').status_code == 401
        client.headers['Authorization'] = 'Bearer ' + 't' * 36
        assert 'Atlas' in client.get(path).text
        assert '/download/1' in client.get(path + '/1').text
        assert client.get(path + '/download/1').content == src.read_bytes()


def test_no_clobber_and_conversion_receipt(shelf):
    """
    目标不同则改名，相同则复用；坏包不发布，转换接口仅索引最终目标。
    """
    from sqlalchemy import select

    from app.application.manga import archive, scanner
    api, factory, root, _ = shelf
    src = _book(root / "Saga.zip", ("1.png", "extra.png"))
    dest = _book(root / "Saga.cbz", color="blue")
    original = dest.read_bytes()
    assert scanner.run_shelf_scan()["added"] == 2
    with factory() as db:
        item_id = db.scalar(select(api.MangaItem.id).where(api.MangaItem.file_path == str(src)))
    for _ in range(2):
        response = api.api_convert_item_cbz(item_id)
        assert response.success, response.message
        assert response.data["dest"] == str(root / "Saga (2).cbz")
        assert response.data["page_count"] == 2
    assert len(list(root.glob("*.cbz"))) == 2
    assert dest.read_bytes() == original
    src.write_bytes(b"invalid zip")
    assert not archive.convert_to_cbz(src, dest)[0]
    assert dest.read_bytes() == original and not list(root.glob(".tocbz*"))


def test_scan_isolation_authors_and_unreachable(shelf, monkeypatch):
    """
    同目录异名、同名异作者不能合并，单文件失败继续扫描，断连不能推进清理。
    """
    from sqlalchemy import select

    from app.application.manga import scanner
    api, factory, root, _ = shelf
    for name in ("Alpha", "Bravo", "Broken", "Zulu"):
        _book(root / f"{name}.cbz")
    for author in ("A", "B"):
        _book(root / f"{author}.zip", info={"Series": "Same", "Writer": author})
    inspect = scanner.inspect_manga

    def flaky(path, **kwargs):
        """
        模拟一个检查器错误，后续条目仍需成功。
        """
        if path.stem == "Broken":
            raise ValueError("broken")
        return inspect(path, **kwargs)

    monkeypatch.setattr(scanner, "inspect_manga", flaky)
    status = scanner.run_shelf_scan()
    assert status["added"] == 5 and len(status["failures"]) == 1, status
    with factory() as db:
        assert sorted(db.scalars(select(api.MangaSeries.title))) == ["Alpha", "Bravo", "Same", "Same", "Zulu"]
    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", lambda self: (_ for _ in ()).throw(OSError("NAS offline")))
        assert scanner.run_shelf_scan()["error"]
        assert api.purge_missing().data["removed"] == 0
        with factory() as db:
            assert set(db.scalars(select(api.MangaItem.availability))) == {"unreachable"}


def test_missing_recheck_and_recycle(shelf):
    """
    文件不存在时立即标记缺失，清理前再次核对，软删除条目可重新发现。
    """
    from app.application.manga import scanner
    api, _, root, _ = shelf
    path = _book(root / "Alpha.zip")
    _book(root / "Bravo.zip")
    scanner.run_shelf_scan()
    for restored in (True, False):
        path.unlink()
        assert scanner.run_shelf_scan()["missing"] == 1
        if restored:
            _book(path)
        assert api.purge_missing().data["removed"] == int(not restored)
        if not restored:
            assert api.review_items("recycle", 1, 10).data["total"] == 1
            _book(path)
        assert scanner.run_shelf_scan()["updated"] == 1
    assert api.review_items("recycle", 1, 10).data["total"] == 0


def test_ingest_retry_and_unsupported(shelf, tmp_path, monkeypatch):
    """
    索引失败不能假成功；重试复用转换结果，强制重检不创建副本，非漫画移动模式保留源文件。
    """
    from app.application.manga import ingest
    api, _, root, cfg = shelf
    source = _book(tmp_path / "Atlas.zip")
    cfg.ingest_mode = "move"
    request = api.IngestRunRequest(source_path=str(source))
    with monkeypatch.context() as patch:
        patch.setattr(ingest, "index_paths", lambda *a, **k: {"failures": []})
        assert not api.api_ingest_run(request).success
    for force in (False, False, True):
        request.force = force
        result = api.api_ingest_run(request)
        assert result.success, result.message
        assert result.data["target_paths"] == [str(root / "Atlas" / "Atlas.cbz")]
    assert len(list(root.rglob("*.cbz"))) == 1
    request.create_copy = True
    assert api.api_ingest_run(request).success
    assert len(list(root.rglob("*.cbz"))) == 2
    text = tmp_path / "Hello.txt"
    text.write_text("hello")
    unsupported = api.api_ingest_run(api.IngestRunRequest(source_path=str(text)))
    assert not unsupported.success and unsupported.data["status"] == "skipped_unsupported" and text.exists()


def test_series_fts_migration_and_edits(shelf, monkeypatch):
    """
    旧库升级后能按中文标签、英文别名、短词和字面量检索，更新删除不遗留结果。

    :param shelf: 隔离数据库和漫画书架。
    :param monkeypatch: 绑定迁移到临时库。
    """
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration = import_module("database.versions.20261231_manga_fts")
    api, factory, _, _ = shelf
    with factory.begin() as db:
        db.add(api.MangaSeries(title="旧标题", tags=["冒险故事", "星空"], aliases=['A"BC%']))
    with factory.begin() as db:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(db.connection())))
        migration.upgrade()
        migration.upgrade()
        assert db.connection().exec_driver_sql("SELECT count(*) FROM mangaseries_fts").scalar() == 1
        db.add(api.MangaSeries(title="新增", authors=["江户川乱步"]))

    def hits(term):
        """
        调用书架分页查询并返回匹配总数。

        :param term: 字面检索词。
        """
        return api.list_series(term, "all", None, None, False, "title", 1, 20).data["total"]

    for term in ("旧标题", "险故事", "星空", 'a"bc%', "江户川", "%"):
        assert hits(term) == 1
    assert hits('" OR *') == 0
    with factory.begin() as db:
        db.get(api.MangaSeries, 1).tags = ["更新内容"]
        db.delete(db.get(api.MangaSeries, 2))
    assert hits("冒险故事") == hits("江户川") == 0
    assert hits("更新内容") == 1
    with factory.begin() as db:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(db.connection())))
        migration.downgrade()
    assert hits("更新内容") == 1


def test_additional_metadata_sources(shelf, monkeypatch):
    """
    搜索与详情使用同一来源编号；五源部分失败时仍按可信度返回可用候选。

    :param shelf: 书架隔离环境。
    :param monkeypatch: 注入离线响应和独立限流状态。
    """
    from app.application.manga import metadata
    from app.application.manga import metadata_sources as sources

    updates = {"series_id": 51000000001, "title": "Ocean", "associated": [{"title": "海洋"}],
               "authors": [{"name": "Joe"}], "genres": [{"genre": "Adventure"}]}
    kitsu = {"id": "8", "attributes": {"canonicalTitle": "Open Sky", "titles": {"en": "Sky"},
                                         "averageRating": "86.2", "chapterCount": 42}}

    def transport(source, sid, payload):
        """
        模拟两种上游响应格式。

        :param source: 来源标识。
        :param sid: 详情编号。
        :param payload: 查询参数。
        """
        if source == "mangaupdates":
            assert sid or payload["search"] == "Ocean"
            return 200, updates if sid else {"results": [{"record": updates}]}, ""
        assert source == "kitsu" and (sid or payload["filter[text]"] == "Ocean")
        return 200, {"data": kitsu if sid else [kitsu]}, ""

    monkeypatch.setattr(sources, "_transport", transport)
    monkeypatch.setattr(sources, "_next", dict.fromkeys(sources.SOURCES, 0))
    monkeypatch.setattr(metadata, "cached_candidates", lambda *_args, **kw: _args[2]())
    rows, errors = metadata.search_metadata_candidates("Ocean", sources=["kitsu", "mangaupdates", "unknown"])
    assert list(errors) == ["unknown"]
    assert rows[0]["confidence"] == 1 > rows[1]["confidence"]
    assert rows[0]["id"] == "51000000001" and rows[0]["aliases"] == ["海洋"]
    details = sources.fetch_candidates("mangaupdates", sid=rows[0]["id"])[0]
    assert details["authors"] == ["Joe"] and details["tags"] == ["Adventure"]
    assert sources.fetch_candidates("kitsu", sid="8")[0]["chapters"] == 42
    assert rows[1]["rating"] == pytest.approx(8.62)
    with pytest.raises(sources.BangumiError):
        sources.normalize_id("mangaupdates", "../1")


def test_auto_scrape_only_fills_missing_metadata(shelf, monkeypatch):
    """
    自动补全只追加标签、作者和空字段，不覆盖已有本地数据及封面。

    :param shelf: 临时书架。
    :param monkeypatch: 注入无网络的详情响应。
    """
    from app.application.manga import metadata

    api, factory, _, _ = shelf
    with factory.begin() as db:
        db.add(api.MangaSeries(title="Ocean", title_zh="海", authors=["作者"], tags=["自定义"],
                               summary="原文", status="ongoing", cover_path="local.jpg"))
    candidate = {"id": "7", "source": "kitsu", "title": "Ocean", "title_zh": "大海", "title_en": "Ocean",
                 "summary": "新简介", "authors": ["Joe"], "tags": ["Sea"], "status": "completed", "cover_url": "url"}
    monkeypatch.setattr(metadata, "get_metadata_candidate", lambda *_: candidate)
    monkeypatch.setattr(metadata, "download_cover_to_cache", lambda *_a, **_kw: pytest.fail("不得替换本地封面"))
    metadata.apply_candidate_to_series(1, candidate, lock=False, sync_comicinfo=False)
    with factory() as db:
        row = db.get(api.MangaSeries, 1)
        assert row.title_zh == "海" and row.title_en == "Ocean" and row.status == "ongoing"
        assert row.summary == "原文" and row.authors == ["作者", "Joe"] and row.tags == ["自定义", "Sea"]
        assert row.metadata_source == "kitsu" and row.metadata_id == "7"


def test_scrape_lock_threshold_and_fairness(shelf, monkeypatch):
    """
    首批全部未命中时优先处理第 21 个系列；相近候选、低分、写入前人工锁定均不覆盖。
    """
    from app.application.manga import metadata
    api, factory, _, _ = shelf
    with factory.begin() as db:
        db.add_all(api.MangaSeries(title=f"Book {index}") for index in range(21))
    calls = []
    monkeypatch.setattr(metadata, "search_metadata_candidates", lambda q, **kw: (calls.append(q) or [], {}))
    assert metadata.scrape_unmatched_series()["missed"] == 20
    assert metadata.scrape_unmatched_series()["missed"] == 1
    assert len(set(calls)) == 21
    for titles, status in [(["Other"], "low_confidence"), (["Book 0", "Book 0"], "ambiguous")]:
        candidates = [{"title": t, "id": str(i)} for i, t in enumerate(titles)]
        monkeypatch.setattr(metadata, "search_metadata_candidates", lambda *a, **k: (candidates, {}))
        result = metadata.scrape_unmatched_series(force=True, series_id=1)
        assert result["details"][0]["status"] == status
    with factory.begin() as db:
        row = db.get(api.MangaSeries, 1)
        row.metadata_locked, row.title_zh = True, "Manual"
    assert metadata.apply_candidate_to_series(1, {"title": "Book 0", "title_zh": "Other"}, lock=False)["skipped"]
    with factory() as db:
        row = db.get(api.MangaSeries, 1)
        assert row.metadata_locked and row.title_zh == "Manual" and row.next_retry_at


def test_organize_history_gaps_and_comicinfo(shelf, tmp_path):
    """
    验证分卷调整、缺卷区间、人工归属、元数据撤销、保种回写和完整指纹更新。
    """
    import os

    from app.application.manga import archive, metadata, scanner
    from app.application.manga.comicinfo import read_comicinfo
    api, factory, root, cfg = shelf
    first = _book(root / "Atlas Vol.1.cbz", info={"Translator": "小组甲"})
    _book(root / "Atlas Vol.3.cbz", color="blue")
    link = tmp_path / "download.cbz"
    os.link(first, link)
    assert scanner.run_shelf_scan()["added"] == 2
    detail = api.get_series_detail(1).data
    assert detail["gaps"]["volumes"] == ["2"]
    api.update_series(1, api.SeriesUpdateRequest(title_zh="编辑", sync_comicinfo=False))
    api.restore_history(1, api.history(1).data[0]["id"])
    assert not api.get_series_detail(1).data["series"]["title_zh"]
    new_id = api.organize(api.BindRequest(item_ids=[2], title="独立作品")).data["series_id"]
    scanner.run_shelf_scan(force=True)
    assert len(api.get_series_detail(new_id).data["items"]) == 1
    api.organize(api.BindRequest(source_id=new_id, target_id=1))
    assert len(api.get_series_detail(1).data["items"]) == 2
    cfg.storage_policy = "seed"
    metadata.write_item_comicinfo(1, {"Summary": "独立"})
    assert first.samefile(link) and read_comicinfo(first)["Translator"] == "小组甲"
    cfg.storage_policy = "standard"
    metadata.write_item_comicinfo(2, {"Summary": "嵌入"})
    with factory() as db:
        item = db.get(api.MangaItem, 2)
        assert item.content_hash == archive.compute_fast_hash(Path(item.file_path))
        assert item.full_hash == archive.compute_full_hash(Path(item.file_path))


def test_incremental_full_hash_confirmation_and_mass_loss(shelf, monkeypatch):
    """
    快速指纹碰撞不能确认完全重复；无变化不加载条目，批量消失不能误清理。
    """
    from sqlalchemy import select

    from app.application.manga import archive, scanner
    api, factory, root, _ = shelf
    monkeypatch.setattr(archive, "compute_fast_hash", lambda path: "same")
    for num in range(6):
        _book(root / f"Manga{chr(65 + num)}.zip", color=(num, 0, 0))
    assert scanner.run_shelf_scan()["duplicates"] == 0
    loaded = []
    with event_context(api.MangaItem, "load", lambda obj, ctx: loaded.append(obj.id)):
        assert scanner.run_shelf_scan()["skipped"] == 6
    assert not loaded
    for path in root.glob("*.zip"):
        path.unlink()
    status = scanner.run_shelf_scan()
    assert not status["error"]
    assert status["missing"] == 6
    with factory() as db:
        assert set(db.scalars(select(api.MangaItem.availability))) == {"missing"}
    assert api.purge_missing().data["removed"] == 6


@contextmanager
def event_context(target, name, handler):
    """
    临时安装 ORM 观察器，离开用例时撤销。
    """
    from sqlalchemy import event
    event.listen(target, name, handler)
    try:
        yield
    finally:
        event.remove(target, name, handler)


def test_doujin_module(shelf, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """
    通过主进程路由验证单容器扫描、封面、阅读和同编号进度隔离。

    :param shelf: 普通书库测试环境。
    :param monkeypatch: 隔离挂载、状态及配置路径。
    :param tmp_path: 专用临时目录。
    """
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.endpoints import doujin
    from app.api.routers import API_V1_ROUTER_SPECS
    from app.application.manga import scanner

    api, factory, ordinary, _ = shelf
    root = tmp_path / 'Doujinshi'
    monkeypatch.setattr(doujin, 'DOUJIN_ROOT', root)
    monkeypatch.setattr(scanner, 'DOUJIN_ROOT', root)
    monkeypatch.setattr(doujin.index, 'get_manga_config_dir', lambda: tmp_path)
    monkeypatch.setattr(doujin.store, 'get_manga_config_dir', lambda: tmp_path)
    monkeypatch.setattr(doujin, '_status', dict(doujin._status))
    spec = next(s for s in API_V1_ROUTER_SPECS if s.prefix == '/doujin')
    app = FastAPI()
    app.include_router(spec.router, prefix=spec.prefix)
    app.dependency_overrides[doujin.get_current_active_superuser] = lambda: SimpleNamespace(id=1)
    _book(ordinary / '春.zip')
    assert scanner.run_shelf_scan()['added'] == 1
    with TestClient(app) as client:
        client.post('/doujin/scan', json={})
        assert '/doujin' in client.get('/doujin/scan/status').json()['data']['error']
        author = root / '星野'
        author.mkdir(parents=True)
        _book(root / '散本.zip')
        _book(author / '春.zip', pages=('1.png', '2.png'), color='blue')
        assert scanner.run_shelf_scan(roots=[str(root)])['error']
        assert client.post('/doujin/scan', json={}).json()['success']
        assert not client.get('/doujin/scan/status').json()['data']['running']
        data = client.get('/doujin/items?page=1&count=200').json()['data']
        assert data['total'] == 1
        row = data['items'][0]
        assert row['file_path'] == '/doujin/星野/春.zip'
        assert client.get(row['cover_url'].removeprefix('/api/v1')).content.startswith(b'\xff\xd8')
        url = '/doujin/reader/1'
        assert client.get(url).json()['data']['total'] == 2
        assert client.get(url + '/pages/2').content.startswith(b'\x89PNG')
        assert client.post(url + '/progress', json={'page': 2, 'revision': 0}).json()['data']['saved']
        assert not client.post(url + '/progress', json={'page': 1, 'revision': 0}).json()['data']['saved']
        assert client.post(url + '/bookmark', json={'page': 2, 'enabled': True}).json()['data']['bookmarks'] == [2]
        client.post('/doujin/scan')
        assert client.get(url).json()['data']['page'] == 2
        assert not doujin.store.recent(1)
        with factory() as db:
            assert db.query(api.MangaItem).count() == 1
        (author / '春.zip').unlink()
        client.post('/doujin/scan')
        assert client.get('/doujin/items').json()['data']['total'] == 0
        assert client.get(url).status_code == 404


def test_reader_series_progress(shelf, monkeypatch, tmp_path):
    """
    HTTP 验证批量读取、可读卷口径、用户和建档隔离，以及非法编号拒绝。
    """
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.endpoints import manga_reader as reader

    api, factory, _, _ = shelf
    monkeypatch.setattr(reader, "SessionFactory", factory)
    monkeypatch.setattr(reader.store, "get_manga_config_dir", lambda: tmp_path)
    user = SimpleNamespace(id=1)
    app = FastAPI()
    app.include_router(reader.router)
    app.dependency_overrides[reader.get_current_active_superuser] = lambda: user
    with factory.begin() as db:
        db.add_all(api.MangaSeries(id=n, title=str(n)) for n in (1, 2, 3))
        db.flush()
        flags = {4: {"missing": True}, 5: {"is_corrupt": True}, 6: {"removed_at": 1.0},
                 7: {"availability": "archived_115"}}
        for n in range(1, 10):
            db.add(api.MangaItem(
                id=n, series_id={8: 2, 9: 3}.get(n, 1), created_at=10.0, title=str(n),
                file_name=f"{n}.zip", file_path=f"/books/{n}.zip", file_format="zip", **flags.get(n, {}),
            ))
    for n in (1, 2, 4, 5, 6, 7, 9):
        assert reader.store.save((1, n, 10.0), n, 20, n == 2, 0)
    assert reader.store.save((1, 8, 9.0), 2, 20, False, 0)
    assert reader.store.save((2, 8, 10.0), 7, 20, False, 0)
    with reader.store._store() as store:
        store.execute("UPDATE progress SET updated=item * 10")
    statements = []
    with TestClient(app) as client:
        with event_context(factory.kw["bind"], "before_cursor_execute", lambda *args: statements.append(args[2])):
            response = client.get("/reader/progress", params={"ids": ",".join(map(str, range(1, 201)))})
        assert response.status_code == 200 and response.json()["success"]
        assert len(statements) == 1
        data = response.json()["data"]
        assert set(data) == {"1", "3"}
        assert data["3"]["latest"]["id"] == 9
        current = data["1"]
        assert current["readable_count"] == 3 and current["finished_count"] == 1
        assert [v["id"] for v in current["volumes"]] == [2, 1]
        assert current["latest"] == current["volumes"][0] == {
            "id": 2, "page": 2, "total": 20, "finished": True, "updated": 20.0,
        }
        assert client.get("/reader/progress?ids=2,2").json()["data"] == {}
        user.id = 2
        assert set(client.get("/reader/progress?ids=1,2,3").json()["data"]) == {"2"}
        for invalid in ("", "0", "1,,2", "1,-2", "1.5", "a", str(2**63), "1," * 200 + "1"):
            assert client.get("/reader/progress", params={"ids": invalid}).status_code == 422


def test_dashboard_new_series(shelf):
    """
    看板新入库和最近更新排序独立，限定十二部并保留中文名、封面与有效条目数。
    """
    api, factory, _, _ = shelf
    with factory.begin() as db:
        db.add_all(api.MangaSeries(
            id=n, title=str(n), title_zh=f"作品{n}", cover_path=f"{n}.jpg", created_at=n // 2, updated_at=20 - n,
        ) for n in range(1, 14))
        db.flush()
        for n in range(3):
            db.add(api.MangaItem(
                series_id=13, title=str(n), file_name=f"{n}.zip", file_path=f"/books/{n}.zip", file_format="zip",
                missing=n == 1, removed_at=1.0 if n == 2 else None,
            ))
    assert "new_series" not in api.get_stats(dashboard=False).data
    data = api.get_stats(dashboard=True).data
    assert [s["id"] for s in data["recent_series"]] == list(range(1, 13))
    assert [s["id"] for s in data["new_series"]] == list(range(13, 1, -1))
    new = data["new_series"][0]
    assert new.keys() == data["recent_series"][0].keys()
    assert new["item_count"] == 1 and new["title"] == "作品13" and new["cover_url"] == "/api/v1/manga/covers/13.jpg"


def test_shelf_sql_page_budget(shelf):
    """
    万级数据下仅实例化当前页，同时确认搜索转义、总数和分页边界。
    """
    from statistics import median
    from time import perf_counter

    from sqlalchemy import insert
    api, factory, _, _ = shelf
    with factory.begin() as db:
        db.execute(insert(api.MangaSeries), [{"title": f"Book {n}", "id": n} for n in range(1, 10001)])
        db.execute(insert(api.MangaItem), [{"series_id": n, "file_path": f"/books/{n}.zip", "file_format": "zip",
                                            "title": f"Book {n}", "file_name": f"{n}.zip"} for n in range(1, 10001)])
    loads = []
    timings = []
    with event_context(api.MangaSeries, "load", lambda obj, ctx: loads.append(obj.id)):
        for _ in range(4):
            start = perf_counter()
            result = api.list_series(None, "all", None, None, False, "updated_at", 1, 24).data
            timings.append((perf_counter() - start) * 1000)
            assert result["total"] == 10000 and len(result["items"]) == 24
    assert len(loads) == 96
    print(f"10000 series, 24 rows, median: {median(timings[1:]):.2f} ms")
    assert api.list_series("%", "all", None, None, False, "title", 1, 24).data["total"] == 0
    result = api.list_items(None, None, None, False, None, None, 417, 24).data
    assert result["total"] == 10000 and len(result["items"]) == 16


def test_migration_existing_and_fresh_schema(tmp_path, monkeypatch):
    """
    在未标记版本的旧表上升级，模拟启动期已建新表后重复执行也不会丢数据。
    """
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    revision = import_module("database.versions.20261230_manga_shelf")
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE mangaitem(id integer primary key, missing boolean, is_corrupt boolean, updated_at float)"))
            conn.execute(text("INSERT INTO mangaitem VALUES (1, true, false, 1)"))
            conn.execute(text("CREATE TABLE mangaseries(id integer primary key, updated_at float)"))
            conn.execute(text("CREATE TABLE mangaingestrecord(id integer primary key)"))
            with Operations.context(MigrationContext.configure(conn)):
                revision.upgrade()
                revision.upgrade()
            assert conn.execute(text("SELECT missing,availability,missing_scans FROM mangaitem")).one() == (0, "pending_verify", 0)
            assert {"mangatask", "mangahistory"} <= set(inspect(conn).get_table_names())
    finally:
        engine.dispose()


def test_queue_recovery_pause_cancel_retry(shelf, monkeypatch):
    """
    重启不丢失排队任务；主动暂停不会阻塞下一个任务，取消和重试保留历史。
    """
    import threading

    from app.startup.composition import manga as tasks
    api, factory, _, _ = shelf
    entered, release = threading.Event(), threading.Event()
    seen = []

    def work(kind, payload):
        """
        用事件固定安全检查点到达时间。
        """
        seen.append(kind)
        entered.set()
        assert release.wait(timeout=10)
        tasks.checkpoint(processed=1)
        return {"processed": 1}

    monkeypatch.setattr(tasks, "_dispatch", work)
    with factory.begin() as db:
        db.add(api.MangaTask(kind="scan", status="running", payload={}))
    tasks.recover()
    try:
        assert entered.wait(timeout=10)
        tasks.control(1, "pause")
        second = tasks.submit("cover", {})["task_id"]
        tasks.control(second, "cancel")
    finally:
        release.set()
    tasks.submit("duplicate", {}, wait=True)
    assert seen == ["scan", "duplicate"]
    with factory() as db:
        assert db.get(api.MangaTask, 1).status == "paused"
        assert db.get(api.MangaTask, second).status == "cancelled"
    tasks.control(1, "resume")
    tasks.control(second, "retry")
    tasks.submit("duplicate", {}, wait=True)
    assert seen == ["scan", "duplicate", "scan", "cover", "duplicate"]
    assert api.list_tasks(1, 10).data["total"] == 5


def test_targeted_ingest_lock_and_delayed_retry(shelf, tmp_path, monkeypatch):
    """
    自动入库不能检索或覆盖锁定系列。临时错误仅在到期后重试，成功后退出队列。
    """
    from app.application.manga import metadata
    api, factory, _, cfg = shelf
    cfg.ingest_auto_scrape = True
    calls = []
    monkeypatch.setattr(metadata, "search_metadata_candidates", lambda q, **kw: (calls.append(q) or [], {"bangumi": "断网"}))
    with factory.begin() as db:
        db.add(api.MangaSeries(title="Atlas", title_zh="人工校对", metadata_locked=True))
    result = api.api_ingest_run(api.IngestRunRequest(source_path=str(_book(tmp_path / "Atlas.zip"))))
    assert result.success and not calls
    assert api.get_stats().data["item_count"] == 1
    with factory.begin() as db:
        assert db.get(api.MangaSeries, 1).title_zh == "人工校对"
        db.add(api.MangaSeries(title="Retry"))
    assert metadata.scrape_unmatched_series()["missed"] == 1
    assert not metadata.has_due_retries()
    with factory.begin() as db:
        db.get(api.MangaSeries, 2).next_retry_at = 1
    assert metadata.has_due_retries()
    monkeypatch.setattr(metadata, "search_metadata_candidates", lambda *a, **kw: ([{"title": "Retry", "id": "101"}], {}))
    assert metadata.scrape_unmatched_series(retry_only=True)["matched"] == 1
    assert not metadata.has_due_retries()


def test_incremental_slot_groups_and_legacy_xml(shelf):
    """
    不同版本与完全重复分开标注，变更后撤销旧分组；回写保留未知扩展和页索引。
    """
    import zipfile

    from app.application.manga import metadata, scanner
    api, _, root, _ = shelf
    first = _book(root / "Book Vol.1.zip")
    with zipfile.ZipFile(first, "a") as archive:
        archive.writestr("ComicInfo.xml", '<ComicInfo><Pages><Page Image="0" /></Pages><Translator>team</Translator></ComicInfo>')
    second = _book(root / "Book Vol.1.cbz", color="blue")
    assert scanner.run_shelf_scan()["duplicates"] == 2
    assert api.list_duplicates().data[0]["group"].startswith("slot:")
    second.write_bytes(first.read_bytes())
    scanner.run_shelf_scan(force=True)
    group = api.list_duplicates().data[0]
    assert group["group"].startswith("hash:")
    item_id = next(row["id"] for row in group["items"] if row["file_path"] == str(first))
    metadata.write_item_comicinfo(item_id, {"Title": "new"})
    with zipfile.ZipFile(first) as archive:
        xml = archive.read("ComicInfo.xml")
        assert b'<Page Image="0"' in xml and b"team" in xml
    assert api.list_duplicates().data[0]["group"].startswith("slot:")
    second.unlink()
    scanner.run_shelf_scan()
    scanner.run_shelf_scan()
    assert not api.list_duplicates().data


def test_localized_scan_and_queue_outcomes(shelf):
    """
    局部目录核验不影响其他系列；维护任务确实执行并保留进度。
    """
    from app.application.manga import scanner
    from app.startup.composition import manga as tasks
    api, _, root, _ = shelf
    folder = root / "Single"
    folder.mkdir()
    _book(folder / "01.cbz")
    other = _book(root / "Other.cbz")
    scanner.run_shelf_scan()
    other.unlink()
    for _ in range(2):
        assert not scanner.run_shelf_scan(roots=[str(folder)])["missing"]
    assert api.get_stats().data["missing_count"] == 0
    assert tasks.submit("duplicate", {}, wait=True)["task_status"] == "completed"
    assert tasks.submit("cover", {}, wait=True)["scanned"] == 1
    assert api.list_tasks(1, 20).data["total"] == 2


def test_shelf_matching_rules_gaps_and_explore() -> None:
    """
    验证分区规则解析、关键词加权分类、缺卷缺话计算与探索匹配纯逻辑。
    """
    import json

    from app.application.manga import shelf_matching as sm

    defaults = sm.parse_bay_rules(None)
    assert len(defaults) == 4 and "恋爱" in defaults[0]
    custom = sm.parse_bay_rules(json.dumps([" 校园， 纯爱 ,校园 ", "", "推理", 123]))
    assert custom[0] == ["校园", "纯爱"]
    assert custom[1] == list(sm.DEFAULT_BAY_KEYWORDS[1])
    assert custom[2] == ["推理"]
    assert custom[3] == list(sm.DEFAULT_BAY_KEYWORDS[3])
    assert sm.parse_bay_rules("{invalid") == defaults

    # 标签权重 3 高于两次标题/简介命中（1+1=2）；无命中严格落回 default_bay
    assert sm.classify_bay(["奇幻"], "校园恋爱物语", "", "", rules=defaults, default_bay=1) == 3
    assert sm.classify_bay([], "完全无关的书名", "", "没有关键词", rules=defaults, default_bay=2) == 2
    assert sm.classify_bay([], "完全无关的书名", "", "", rules=defaults, default_bay=9) == 3

    items = [
        {"volume_no": 1.0, "chapter_no": None, "missing": False, "removed_at": None},
        {"volume_no": 2.5, "chapter_no": None, "missing": False, "removed_at": None},
        {"volume_no": 5.0, "chapter_no": None, "missing": False, "removed_at": None},
        {"volume_no": 3.0, "chapter_no": None, "missing": True, "removed_at": None},
        {"volume_no": None, "chapter_no": 2.0, "missing": False, "removed_at": None},
    ]
    gaps = sm.compute_number_gaps(items)
    assert gaps == {"volumes": ["2–4"], "chapters": ["1"]}
    assert sm.count_gaps(gaps) == 4
    assert sm.missing_integer_numbers(items, "volume_no") == [2, 3, 4]

    assert sm.normalize_match_text("Ｂｏｏｋ：Vol.1！") == "bookvol1"
    local = [
        {"id": 1, "title": "星海", "title_zh": "星海", "aliases": ["Star Sea"], "authors": ["甲"]},
        {"id": 2, "title": "星海", "title_zh": "星海", "aliases": [], "authors": ["乙"]},
        {"id": 3, "title": "孤舟", "title_zh": "孤舟", "aliases": [], "authors": ["丙"]},
        {"id": 4, "title": "白雾", "title_zh": "白雾", "aliases": [], "authors": []},
    ]
    matched = sm.match_explore_candidates(
        [
            {"comic_id": "c1", "title": "星 海", "authors": ["乙"]},
            {"comic_id": "c2", "title": "星海", "authors": []},
            {"comic_id": "c3", "title": "星海", "authors": ["未知"]},
            {"comic_id": "c4", "title": "孤舟", "authors": []},
            {"comic_id": "c5", "title": "孤舟", "authors": ["丁"]},
            {"comic_id": "c6", "title": "白雾", "authors": ["戊"]},
        ],
        local,
    )
    assert matched == {
        "c1": (2, "exact_title_author"),
        "c4": (3, "exact_title_unique"),
        "c6": (4, "exact_title_unique"),
    }


def test_series_shelf_filters_facets_enrichment_and_sorts(shelf, monkeypatch, tmp_path):
    """
    HTTP 验证 /series 的 ids、filter、category、rules、default_bay、with_facets、
    favorite_at、random、无上限 last_read 以及伴随库缺失时的安全降级。
    """
    import json
    import sqlite3
    from contextlib import closing
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db.adapters import manga_reader as reader_store

    api, factory, _, _ = shelf
    monkeypatch.setattr(reader_store, "get_manga_config_dir", lambda: tmp_path)
    user = SimpleNamespace(id=1)
    app = FastAPI()
    app.include_router(api.router, prefix="/manga")
    app.dependency_overrides[api.get_current_active_superuser] = lambda: user

    with factory.begin() as db:
        db.add_all([
            # 1: 已刮削恋爱（bay 0），未读（验证默认 reading_status='reading' 不误判），有缺卷，有未读更新，后收藏
            api.MangaSeries(
                id=1, title="Alpha", tags=["恋爱"], metadata_source="bangumi",
                reading_status="reading", created_at=10.0, updated_at=100.0,
            ),
            # 2: 已刮削推理（bay 2），在读（page 5/20），先收藏
            api.MangaSeries(
                id=2, title="Beta", tags=["推理"], metadata_source="bangumi",
                reading_status="reading", created_at=20.0, updated_at=90.0,
            ),
            # 3: 已刮削无匹配 -> 落入 default_bay，已读完（全部可读卷 finished=True）
            api.MangaSeries(
                id=3, title="Gamma", tags=[], metadata_source="manual",
                reading_status="reading", created_at=30.0, updated_at=80.0,
            ),
            # 4: 未刮削（metadata_source 和 metadata_updated_at 均为空）
            api.MangaSeries(
                id=4, title="Delta", tags=["奇幻"], metadata_source=None, metadata_updated_at=None,
                reading_status="reading", created_at=40.0, updated_at=70.0,
            ),
        ])
        db.flush()
        db.add_all([
            # 系列 1：缺第 2 卷
            api.MangaItem(id=101, series_id=1, title="Vol 1", kind="volume", volume_no=1.0,
                          file_path="/m/1-1.cbz", file_name="1-1.cbz", file_format="cbz", created_at=10.0),
            api.MangaItem(id=102, series_id=1, title="Vol 3", kind="volume", volume_no=3.0,
                          file_path="/m/1-3.cbz", file_name="1-3.cbz", file_format="cbz", created_at=10.0),
            # 系列 2：2 卷
            api.MangaItem(id=201, series_id=2, title="Vol 1", kind="volume", volume_no=1.0,
                          file_path="/m/2-1.cbz", file_name="2-1.cbz", file_format="cbz", created_at=20.0),
            api.MangaItem(id=202, series_id=2, title="Vol 2", kind="volume", volume_no=2.0,
                          file_path="/m/2-2.cbz", file_name="2-2.cbz", file_format="cbz", created_at=20.0),
            # 系列 3：1 卷已完读
            api.MangaItem(id=301, series_id=3, title="Vol 1", kind="volume", volume_no=1.0,
                          file_path="/m/3-1.cbz", file_name="3-1.cbz", file_format="cbz", created_at=30.0),
        ])

    with TestClient(app) as client:
        # 伴随 SQLite 不存在时不报错且不创建空文件
        missing_resp = client.get("/manga/series?with_facets=true")
        assert missing_resp.status_code == 200
        missing_data = missing_resp.json()["data"]
        assert missing_data["total"] == 4
        assert not (tmp_path / "manga-reader.sqlite3").exists()
        assert not (tmp_path / "manga-updates.sqlite3").exists()
        by_id = {row["id"]: row for row in missing_data["items"]}
        assert by_id[1]["favorite"] is False and by_id[1]["social_status"] == "none"
        assert by_id[1]["has_updates"] is False and by_id[1]["last_read_at"] is None
        assert by_id[1]["gap_count"] == 1
        assert missing_data["facets"]["unread"] == 4
        assert missing_data["facets"]["unscraped"] == 1

        # 写入收藏、更新和超过 200 条的进度记录
        from app.db.adapters import manga_social as social_store

        monkeypatch.setattr(social_store, "SessionFactory", factory)
        social_store.preference(1, 2, {"favorite": True, "status": "reading"})
        social_store.preference(1, 1, {"favorite": True, "status": "want"})
        with reader_store._store() as rdb:
            rdb.execute("UPDATE series_preferences SET updated=200.0 WHERE series=2")
            rdb.execute("UPDATE series_preferences SET updated=500.0 WHERE series=1")
            # 塞入 210 条更新时间戳更高的噪声进度，确保系列 3 位于第 200 名之外
            rdb.executemany(
                "INSERT INTO progress VALUES (1, ?, 1.0, 1, 10, 0, 1, ?)",
                [(9000 + i, 1000.0 + i) for i in range(210)],
            )
            rdb.execute("INSERT INTO progress VALUES (1, 201, 20.0, 5, 20, 0, 1, 800.0)")
            rdb.execute("INSERT INTO progress VALUES (1, 301, 30.0, 20, 20, 1, 1, 50.0)")
        with closing(sqlite3.connect(tmp_path / "manga-updates.sqlite3")) as udb, udb:
            udb.execute(
                """CREATE TABLE notices (
                    id INTEGER PRIMARY KEY, sid INTEGER NOT NULL, created REAL NOT NULL,
                    title TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL,
                    at REAL NOT NULL, seen INTEGER NOT NULL DEFAULT 0)"""
            )
            udb.execute("INSERT INTO notices VALUES (1, 1, 10.0, 'Alpha', 'update', '发现新卷', 1.0, 0)")
            udb.execute("INSERT INTO notices VALUES (2, 2, 20.0, 'Beta', 'update', '已读通知', 2.0, 1)")
            udb.execute("INSERT INTO notices VALUES (3, 3, 30.0, 'Gamma', 'filled', '已补入', 3.0, 0)")

        res = client.get("/manga/series", params={"with_facets": "true", "default_bay": 1})
        assert res.status_code == 200
        data = res.json()["data"]
        assert data["facets"] == {
            "bays": [1, 1, 1, 0],
            "unscraped": 1,
            "reading": 1,
            "completed": 1,
            "unread": 2,
            "favorite": 2,
            "has_updates": 1,
            "has_gaps": 1,
        }
        # category=0 与 filter 并存时，facets 仍基于过滤前基础集合
        cat_res = client.get("/manga/series", params={"category": 0, "default_bay": 1, "with_facets": "true"}).json()["data"]
        assert [r["id"] for r in cat_res["items"]] == [1]
        assert cat_res["facets"]["unscraped"] == 1
        assert [r["id"] for r in client.get("/manga/series?filter=unscraped").json()["data"]["items"]] == [4]
        assert [r["id"] for r in client.get("/manga/series?filter=unread").json()["data"]["items"]] == [1, 4]
        assert [r["id"] for r in client.get("/manga/series?filter=reading").json()["data"]["items"]] == [2]
        assert [r["id"] for r in client.get("/manga/series?filter=completed").json()["data"]["items"]] == [3]
        assert [r["id"] for r in client.get("/manga/series?filter=favorite").json()["data"]["items"]] == [1, 2]
        assert [r["id"] for r in client.get("/manga/series?filter=has_updates").json()["data"]["items"]] == [1]
        assert [r["id"] for r in client.get("/manga/series?filter=has_gaps").json()["data"]["items"]] == [1]

        # 自定义规则覆盖 bay 3（显式覆盖 bay 2 以免与默认关键词“推理”平分）
        rules = json.dumps(["", "", "占位", "推理"])
        rule_res = client.get("/manga/series", params={"category": 3, "rules": rules}).json()["data"]
        assert [r["id"] for r in rule_res["items"]] == [2]

        # favorite_at 按收藏时间倒序；last_read 不受 200 条限制
        fav_sorted = client.get("/manga/series?sort=favorite_at").json()["data"]["items"]
        assert [r["id"] for r in fav_sorted[:2]] == [1, 2]
        read_sorted = client.get("/manga/series?sort=last_read").json()["data"]["items"]
        assert [r["id"] for r in read_sorted[:2]] == [2, 3]
        assert read_sorted[1]["last_read_at"] == 50.0
        rand_sorted = client.get("/manga/series?sort=random").json()["data"]["items"]
        assert {r["id"] for r in rand_sorted} == {1, 2, 3, 4}

        # ids 白名单与非法参数校验
        ids_res = client.get("/manga/series?ids=1,3&with_facets=true").json()["data"]
        assert {r["id"] for r in ids_res["items"]} == {1, 3}
        assert sum(ids_res["facets"]["bays"]) + ids_res["facets"]["unscraped"] == 2
        assert client.get("/manga/series?ids=bad").status_code == 422
        assert client.get("/manga/series?filter=invalid").status_code == 422
        assert client.get("/manga/series?category=4").status_code == 422


def test_series_volumes_batch_and_explore_match(shelf, monkeypatch, tmp_path):
    """
    HTTP 验证批量真实卷册（含缺卷/缺话占位、不造尾卷）及探索元数据保守匹配。
    """
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db.adapters import manga_reader as reader_store

    api, factory, _, _ = shelf
    monkeypatch.setattr(reader_store, "get_manga_config_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(api.router, prefix="/manga")
    app.dependency_overrides[api.get_current_active_superuser] = lambda: SimpleNamespace(id=1)

    with factory.begin() as db:
        db.add_all([
            api.MangaSeries(id=1, title="Atlas", title_zh="星图", authors=["甲"], metadata_source="bangumi"),
            api.MangaSeries(id=2, title="Solo", authors=["乙"], metadata_source="bangumi"),
            api.MangaSeries(id=3, title="Dup", authors=["A"]),
            api.MangaSeries(id=4, title="Dup", authors=["B"]),
        ])
        db.flush()
        db.add_all([
            api.MangaItem(id=11, series_id=1, title="V1", kind="volume", volume_no=1.0, number_label="Vol.1",
                          file_path="/v/1.cbz", file_name="1.cbz", file_format="cbz", created_at=10.0),
            api.MangaItem(id=12, series_id=1, title="V3", kind="volume", volume_no=3.0, number_label="Vol.3",
                          file_path="/v/3.cbz", file_name="3.cbz", file_format="cbz", is_corrupt=True, created_at=10.0),
            api.MangaItem(id=21, series_id=2, title="C1", kind="chapter", chapter_no=1.0,
                          file_path="/c/1.cbz", file_name="1.cbz", file_format="cbz", created_at=20.0),
            api.MangaItem(id=22, series_id=2, title="C3", kind="chapter", chapter_no=3.0,
                          file_path="/c/3.cbz", file_name="3.cbz", file_format="cbz", created_at=20.0),
        ])
    assert reader_store.save((1, 11, 10.0), 5, 20, False, 0)

    with TestClient(app) as client:
        vol_resp = client.post("/manga/series/volumes-batch", json={"ids": [1, 2, 99]})
        assert vol_resp.status_code == 200
        items = vol_resp.json()["data"]["items"]
        assert set(items) == {"1", "2"}
        s1 = items["1"]
        assert s1["gap_count"] == 1
        assert [(v["number"], v["gap"], v["disabled"]) for v in s1["volumes"]] == [
            (1.0, False, False),
            (2.0, True, True),
            (3.0, False, True),
        ]
        assert s1["volumes"][0]["progress"] == 0.25
        assert s1["volumes"][1]["issue"] == "缺卷"
        assert s1["volumes"][2]["issue"] == "损坏"
        s2 = items["2"]
        assert s2["gap_count"] == 1
        assert s2["volumes"][1]["gap"] is True and s2["volumes"][1]["issue"] == "缺话"
        assert client.post("/manga/series/volumes-batch", json={"ids": [0]}).status_code == 422
        assert client.post("/manga/series/volumes-batch", json={"ids": list(range(1, 102))}).status_code == 422

        match_resp = client.post(
            "/manga/explore/match",
            json={
                "items": [
                    {"comic_id": "k1", "title": "星图", "authors": ["甲"]},
                    {"comic_id": "k2", "title": "Solo", "authors": []},
                    {"comic_id": "k3", "title": "Dup", "authors": []},
                ]
            },
        )
        assert match_resp.status_code == 200
        matches = match_resp.json()["data"]["matches"]
        assert set(matches) == {"k1", "k2"}
        assert matches["k1"]["matched_by"] == "exact_title_author"
        assert matches["k1"]["series"]["id"] == 1
        assert matches["k1"]["gap_count"] == 1
        assert matches["k1"]["progress"]["progress"] == 0.25
        assert matches["k2"]["matched_by"] == "exact_title_unique"


def test_reader_recent_uncapped_and_include_next(shelf, monkeypatch, tmp_path):
    """
    验证 /reader/recent 不受 200 条记录截断影响，并核验 include_next 续读下一卷排序与字段。
    """
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.endpoints import manga_reader as reader

    api, factory, _, _ = shelf
    monkeypatch.setattr(reader, "SessionFactory", factory)
    monkeypatch.setattr(reader.store, "get_manga_config_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(reader.router)
    app.dependency_overrides[reader.get_current_active_superuser] = lambda: SimpleNamespace(id=1)

    with factory.begin() as db:
        db.add_all([
            api.MangaSeries(id=1, title="OngoingRead"),
            api.MangaSeries(id=2, title="NextReady"),
            api.MangaSeries(id=3, title="AllDone"),
        ])
        db.flush()
        db.add_all([
            api.MangaItem(id=1, series_id=1, title="V1", volume_no=1.0, created_at=10.0,
                          file_name="1.cbz", file_path="/r/1.cbz", file_format="cbz"),
            api.MangaItem(id=2, series_id=2, title="V1", volume_no=1.0, created_at=10.0,
                          file_name="2.cbz", file_path="/r/2.cbz", file_format="cbz"),
            api.MangaItem(id=3, series_id=2, title="V2", volume_no=2.0, created_at=10.0,
                          file_name="3.cbz", file_path="/r/3.cbz", file_format="cbz"),
            api.MangaItem(id=4, series_id=3, title="V1", volume_no=1.0, created_at=10.0,
                          file_name="4.cbz", file_path="/r/4.cbz", file_format="cbz"),
        ])

    with reader.store._store() as rdb:
        # 写入 210 条更新时间戳更高的噪声记录，确保系列 1/2/3 均在 LIMIT 200 之外
        rdb.executemany(
            "INSERT INTO progress VALUES (1, ?, 1.0, 1, 10, 0, 1, ?)",
            [(5000 + i, 5000.0 + i) for i in range(210)],
        )
        rdb.execute("INSERT INTO progress VALUES (1, 1, 10.0, 5, 20, 0, 1, 100.0)")
        rdb.execute("INSERT INTO progress VALUES (1, 2, 10.0, 20, 20, 1, 1, 300.0)")
        rdb.execute("INSERT INTO progress VALUES (1, 4, 10.0, 15, 15, 1, 1, 400.0)")

    with TestClient(app) as client:
        default_data = client.get("/reader/recent").json()["data"]
        assert [row["id"] for row in default_data] == [1]
        assert "next_item_id" not in default_data[0]

        ext_data = client.get("/reader/recent?limit=10&include_next=true").json()["data"]
        # 未读完的系列 1 排在已完读但有下一卷的系列 2 之前；全完读的系列 3 不出现
        assert [row["series_id"] for row in ext_data] == [1, 2]
        assert ext_data[0]["finished"] is False and ext_data[0]["progress"] == 0.25
        assert ext_data[0]["finished_count"] == 0 and ext_data[0]["readable_count"] == 1
        assert ext_data[1]["finished"] is True
        assert ext_data[1]["next_item_id"] == 3 and ext_data[1]["next_title"] == "V2"
        assert ext_data[1]["finished_count"] == 1 and ext_data[1]["readable_count"] == 2
        assert client.get("/reader/recent?limit=51").status_code == 422
