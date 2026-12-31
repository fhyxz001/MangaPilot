"""漫画内网 MCP 的真实令牌、协议、权限与任务白名单回归。"""

from functools import partial

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def server(monkeypatch, tmp_path):
    """
    隔离配置、数据库、审计、限流，禁止访问实际书库或联网。
    """
    monkeypatch.setenv('CONFIG_DIR', str(tmp_path))
    from app.api.endpoints import manga, manga_reader
    from app.api.endpoints import manga_mcp as api
    from app.api.endpoints import manga_mcp_tools as tools
    from app.application.security.mcpaudit import McpAuditStore
    from app.application.security.mcpkey import McpKeyAuthService, McpKeyRateLimiter
    from app.db.adapters.mcpkey import mcp_key_scope
    from app.db.models.mcpkey import McpApiKey

    engine = create_engine(f"sqlite:///{tmp_path / 'db.sqlite'}")
    factory = sessionmaker(bind=engine)
    for model in [McpApiKey, manga.MangaSeries, manga.MangaItem, manga.MangaTask]:
        model.__table__.create(engine)
    for module in [tools, manga, manga_reader]:
        monkeypatch.setattr(module, 'SessionFactory', factory)
    monkeypatch.setattr(api, 'SystemConfigOper', lambda: config)
    monkeypatch.setattr(api, 'audit', McpAuditStore(log_path=tmp_path / 'audit.jsonl'))
    monkeypatch.setattr(api, 'limiter', McpKeyRateLimiter())
    config = type('Config', (), {'get': {}.get})()
    values = {}
    config.get, config.set = values.get, values.__setitem__
    app = FastAPI()
    app.dependency_overrides[api.get_mcp_key_service] = lambda: McpKeyAuthService(partial(mcp_key_scope, factory))
    app.include_router(api.router, prefix='/mcp')
    try:
        with TestClient(app, client=('192.168.0.9', 1234), headers={'X-MangaPilot-Settings': '1'}) as client:
            yield client, tools, factory
    finally:
        engine.dispose()


def issue(client, read_only=True):
    """
    通过管理接口开通并签发凭据。
    """
    assert client.put('/mcp/settings', json={'enabled': True}).is_success
    response = client.post('/mcp/tokens', json={'name': '书架测试', 'read_only': read_only})
    assert 'no-store' in response.headers['cache-control']
    token = response.json()['data']
    return {'Authorization': f"Bearer {token['secret']}"}, token['key_id']


def rpc(client, headers, method, **params):
    """
    发送一条带请求编号的协议消息。
    """
    return client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})


def test_private_streamable_http_and_revocation(server, tmp_path):
    """
    默认关闭、无状态协商、权限收敛、审计脱敏和即时吊销。
    """
    client, _, _ = server
    assert rpc(client, {}, 'tools/list').status_code == 404
    headers, key = issue(client)
    assert rpc(client, {}, 'tools/list').status_code == 401
    assert client.get('/mcp/settings', headers=headers).status_code == 403
    for bad in [{'Origin': 'https://invalid.example'}, {'X-Forwarded-For': '8.8.8.8, 192.168.0.9'},
                {'X-Real-IP': '203.0.113.1'}, {'Sec-Fetch-Site': 'cross-site'}]:
        assert client.get('/mcp/settings', headers=bad).status_code == 403
        assert rpc(client, headers | bad, 'tools/list').status_code == 403
    init = rpc(client, headers, 'initialize', protocolVersion='2025-03-26').json()
    assert init['result']['protocolVersion'] == '2025-03-26'
    notification = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    assert notification.status_code == 202 and not notification.content
    assert client.get('/mcp', headers=headers).status_code == 405
    names = {t['name'] for t in rpc(client, headers, 'tools/list').json()['result']['tools']}
    assert names == {'search_library', 'follow_status', 'system_status'}
    denied = rpc(client, headers, 'tools/call', name='scan_library', arguments={'library': 'doujin'})
    assert denied.json()['error']['code'] == -32003
    assert client.delete(f'/mcp/tokens/{key}').is_success
    assert rpc(client, headers, 'tools/list').status_code == 401
    log = client.get('/mcp/audit').json()['data']
    assert any(row['outcome'] == 'denied_read_only' and row['tool_name'] == 'scan_library' for row in log)
    assert headers['Authorization'].split()[1].encode() not in (tmp_path / 'audit.jsonl').read_bytes()


def test_tool_scope_and_reader_progress(server, monkeypatch):
    """
    书库搜索返回真实阅读记录；不会重放改写文件的任务或接受任意目录。
    """
    client, tools, factory = server
    from app.db.adapters import manga_reader
    from app.db.models.manga import MangaItem, MangaSeries, MangaTask

    with factory.begin() as db:
        db.add(MangaSeries(id=3, title='夏日旅途', authors=['小鸟']))
        db.flush()
        db.add(MangaItem(id=5, series_id=3, title='一', file_path='/private/1.zip', file_name='1.zip',
                         file_format='zip', page_count=10, created_at=20))
        db.add(MangaTask(id=10, kind='ingest', status='failed', payload={'source_path': '/private/foo'}))
    manga_reader.save((1, 5, 20), 4, 10, False, 0)
    calls = []
    monkeypatch.setattr(tools, 'submit', lambda kind, payload: calls.append((kind, payload)) or {'task_id': 7})
    headers, _ = issue(client, False)
    search = rpc(client, headers, 'tools/call', name='search_library', arguments={'query': '小鸟', 'library': 'manga'})
    assert '/private' not in search.text
    book = search.json()['result']['structuredContent']['manga']['items'][0]
    assert book['item_count'] == 1 and book['progress']['latest']['page'] == 4
    for name, params in [('retry_task', {'task_id': 10}), ('scan_library', {'library': 'manga', 'roots': ['/']}),
                         ('scrape', {'library': 'manga', 'ids': [3], 'sync': True})]:
        data = rpc(client, headers, 'tools/call', name=name, arguments=params).json()
        assert 'error' in data or data['result']['isError']
    assert not calls
    result = rpc(client, headers, 'tools/call', name='scrape', arguments={'library': 'manga', 'ids': [3, 3]})
    assert result.json()['result']['structuredContent']['ids'] == [3]
    assert len(calls) == 1 and calls[0][0] == 'scrape' and calls[0][1]['sync'] is False
    assert client.put('/mcp/settings', json={'enabled': False}).is_success
    assert rpc(client, headers, 'tools/list').status_code == 404
