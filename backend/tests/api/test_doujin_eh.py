"""离线模拟站点，验证同人志刮削闭环，不访问真实目录或网络。"""

from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from fastapi import BackgroundTasks, HTTPException

URL = 'https://e-hentai.org/g/12345/0123456789/'
RECORD = {'gid': 12345, 'token': '0123456789', 'title': 'Book', 'filecount': '5',
          'tags': ['artist:sample', 'language:english'], 'category': 'Doujinshi', 'rating': '4.2'}


@pytest.fixture
def client(monkeypatch, tmp_path):
    """
    隔离数据库、文件路径、请求与冷却时钟。

    :param monkeypatch: 用例后恢复模块状态。
    :param tmp_path: 临时书架根目录。
    """
    monkeypatch.setenv('CONFIG_DIR', str(tmp_path))
    from app.api.endpoints import doujin_eh as api
    from app.db.adapters import manga_reader

    monkeypatch.setattr(api.index, 'get_manga_config_dir', lambda: tmp_path)
    monkeypatch.setattr(manga_reader, 'get_manga_config_dir', lambda: tmp_path)
    monkeypatch.setattr(api.doujin, 'DOUJIN_ROOT', tmp_path)
    monkeypatch.setattr(api.doujin, '_item', api.index.find)
    monkeypatch.setattr(api.doujin, '_page', lambda *_: (b'cover', 'image/jpeg'))
    calls = []
    waits = []

    def request(_self, method, target, **kwargs):
        """
        回放唯一标题命中，但不返回封面匹配。
        """
        calls.append((method, target, kwargs))
        assert kwargs['allow_redirects'] is False
        text = '' if 'f_shash' in kwargs.get('params', {}) else URL
        return SimpleNamespace(text=text, status_code=200, json=lambda: {'gmetadata': [RECORD]})

    monkeypatch.setattr(api.eh.RequestUtils, 'request', request)
    monkeypatch.setattr(api.eh, '_next', 0)
    monkeypatch.setattr(api.eh, 'time', SimpleNamespace(monotonic=lambda: 1, sleep=waits.append))
    api.index.publish([('a/Test.zip', 10, 1, 3), ('a/Test2.zip', 10, 2, 5)])
    return api, calls, waits


def test_review_and_confirm(client):
    """
    单条文本结果也必须人工确认；手改字段、页数和重扫状态保留。

    :param client: 隔离的同人志端点和请求记录。
    """
    api, calls, waits = client
    api.index.edit(1, 0, title='保留', tags=[{'namespace': 'artist', 'value': 'local'}])
    tasks = BackgroundTasks()
    assert api.enqueue([1, 1, 404], tasks) == {'queued': 1, 'ids': [1]}
    assert not api.enqueue([1], tasks)['queued']
    api.control('pause', tasks)
    api._run()
    assert not calls and api.queue_status()['counts']['pending'] == 1
    api.control('resume', tasks)
    api._run()
    assert len(calls[0][2]['params']['f_shash']) == 40
    assert 'artist:"local$"' in calls[1][2]['params']['f_search']
    assert waits == [4, 4]
    assert api.queue_status()['counts']['review'] == 1
    assert api.index.detail(1)['source_url'] == ''
    option = api.status(1).data['items'][0]['candidates'][0]
    assert option['source_url'] == URL
    api.enqueue([1], tasks, URL)
    api._run()
    work = api.index.detail(1)
    assert work['title'] == '保留' and work['scrape_status'] == 'pageDiff'
    assert work['rating'] == 4.2 and work['pages'] == 3 and work['source_url'] == URL
    assert {tag['value'] for tag in work['tags']} == {'local', 'english', 'Doujinshi'}
    assert api.queue_status()['counts']['done'] == 1
    assert [call[0] for call in calls] == ['GET', 'GET', 'POST', 'POST']


def test_settings_failures_and_retry(client, monkeypatch):
    """
    验证凭据、异常脱敏、批量重试、拒绝任意链接及触发限流暂停。

    :param client: 隔离端点。
    :param monkeypatch: 替换站点响应。
    """
    api, _, _ = client
    tasks = BackgroundTasks()
    for url in [URL.replace('.org', '.org.invalid'), 'file:///tmp/test', URL + '?x=1']:
        with pytest.raises(HTTPException):
            api.enqueue([1], tasks, url)
    api.configure(api.Options(language='zh', cookie='sample=redacted', dictionary={'artist:test': '测试'}))
    data = api.configure(api.Options(language='both')).data
    assert data == {'configured': True, 'language': 'both', 'dictionary': {'artist:test': '测试'}}
    api.enqueue([1, 2], tasks)
    with monkeypatch.context() as patch:
        patch.setattr(api.eh.RequestUtils, 'request', lambda *_args, **_kwargs: SimpleNamespace(status_code=429))
        api._run()
    result = api.queue_status()
    assert result['paused'] and result['counts']['pending'] == result['counts']['failed'] == 1
    assert 'redacted' not in str(result)
    assert api.retry(tasks)['queued'] == 1
    assert api.configure(api.Options(language='en', cookie='')).data['configured'] is False
    api.control('resume', tasks)
    api._run()
    assert api.queue_status()['counts']['review'] == 2


def test_comicinfo_and_hash(client, tmp_path, monkeypatch):
    """
    优先使用包内来源；唯一首图匹配须验证页数。

    :param client: 隔离端点。
    :param tmp_path: 书架根目录。
    :param monkeypatch: 替换反搜结果。
    """
    api, calls, _ = client
    (tmp_path / 'a').mkdir()
    with ZipFile(tmp_path / 'a/Test.zip', 'w') as archive:
        archive.writestr('ComicInfo.xml', f'<ComicInfo><Web>{URL}</Web></ComicInfo>')
    api.enqueue([1], BackgroundTasks())
    api._run()
    assert len(calls) == 1 and calls[0][0] == 'POST'
    monkeypatch.setattr(api.eh, '_search', lambda *_args, **_kwargs: [api.eh.gallery(URL)])
    api.enqueue([2], BackgroundTasks())
    api._run()
    assert api.index.detail(2)['scrape_status'] == 'tagged'
    assert api.queue_status()['counts']['done'] == 2
