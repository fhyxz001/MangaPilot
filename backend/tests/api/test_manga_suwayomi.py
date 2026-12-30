"""Suwayomi-Server GraphQL 客户端与 REST 端点测试。"""

from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.endpoints import manga as manga_api
from app.application.manga import suwayomi


def _make_settings(**overrides):
    data = {
        "enabled": True,
        "base_url": "http://suwayomi.local:4567",
        "auth_mode": "bearer",
        "token": "secret-token",
        "timeout": 10.0,
    }
    data.update(overrides)
    return suwayomi.SuwayomiSettings.model_validate(data)


def _capture_client_kwargs(base_url: str) -> dict:
    real_client = httpx.Client
    captured = {}

    def factory(**kwargs):
        captured.update(kwargs)
        return real_client(transport=httpx.MockTransport(lambda request: httpx.Response(200)), **kwargs)

    with (
        patch.object(suwayomi, "get_runtime_setting", return_value="http://proxy.local:7890"),
        patch.object(suwayomi.httpx, "Client", side_effect=factory),
    ):
        with suwayomi.SuwayomiClient(_make_settings(base_url=base_url, auth_mode="none", token="")):
            pass
    return captured


@pytest.mark.parametrize(
    "base_url",
    [
        "http://127.0.0.1:4567",
        "http://localhost:4567",
        "http://[::1]:4567",
        "http://192.168.1.10:4567",
        "http://host.docker.internal:4567",
    ],
)
def test_local_targets_bypass_proxy_and_environment(base_url):
    kwargs = _capture_client_kwargs(base_url)

    assert "proxy" not in kwargs
    assert kwargs["trust_env"] is False


def test_remote_target_keeps_system_proxy():
    kwargs = _capture_client_kwargs("https://suwayomi.example.com")

    assert kwargs["proxy"] == "http://proxy.local:7890"
    assert kwargs.get("trust_env", True) is True


def test_normalize_and_secret_preservation(monkeypatch):
    assert suwayomi.normalize_suwayomi_url("127.0.0.1:4567/") == "http://127.0.0.1:4567"
    assert suwayomi.normalize_suwayomi_url("https://bgm.example.com/suwayomi/") == "https://bgm.example.com/suwayomi"
    assert suwayomi.normalize_suwayomi_url("") == ""

    store = {}

    class FakeOper:
        def get(self, key):
            return store.get(key)

        def set(self, key, value):
            store[key] = value

    monkeypatch.setattr(suwayomi, "SystemConfigOper", FakeOper)
    saved = suwayomi.save_suwayomi_settings({
        "enabled": True,
        "base_url": "127.0.0.1:4567",
        "auth_mode": "basic",
        "username": "alice",
        "password": "pw1",
        "token": "",
    })
    assert saved.base_url == "http://127.0.0.1:4567"
    assert saved.password == "pw1"
    public = saved.to_public_dict()
    assert public["password_configured"] is True
    assert "password" not in public

    # 更新时不填密码应保留原值
    updated = suwayomi.save_suwayomi_settings({
        "enabled": True,
        "base_url": "127.0.0.1:4567",
        "auth_mode": "basic",
        "username": "alice",
        "password": "",
        "token": "",
    })
    assert updated.password == "pw1"


def test_graphql_operations_and_auth_header():
    real_client = httpx.Client
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("authorization") == "Bearer secret-token"
        body = req.content.decode("utf-8")
        calls.append((str(req.url), body))
        if "AboutServer" in body:
            return httpx.Response(200, json={"data": {"aboutServer": {"name": "Suwayomi", "version": "v2.0"}}})
        if "FetchSourceManga" in body:
            return httpx.Response(200, json={
                "data": {
                    "fetchSourceManga": {
                        "hasNextPage": True,
                        "mangas": [{
                            "id": 42,
                            "title": "Sample Manga",
                            "thumbnailUrl": "/api/v1/manga/42/thumbnail",
                            "inLibrary": False,
                            "sourceId": "123",
                        }],
                    }
                }
            })
        if "FetchChapterPages" in body:
            return httpx.Response(200, json={
                "data": {"fetchChapterPages": {"pages": ["/api/v1/manga/42/chapter/1/page/0"]}}
            })
        if "UpdateChapter" in body:
            return httpx.Response(200, json={
                "data": {"updateChapter": {"chapter": {"id": 9, "isRead": True, "lastPageRead": 5, "isBookmarked": False}}}
            })
        return httpx.Response(400, json={"errors": [{"message": "unexpected"}]})

    with patch("app.application.manga.suwayomi.httpx.Client",
               side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)):
        with suwayomi.SuwayomiClient(_make_settings()) as client:
            assert client.health()["version"] == "v2.0"
            search = client.search_source("123", query="sample", page=1)
            assert search["has_next_page"] is True
            assert search["items"][0]["id"] == 42
            assert search["items"][0]["thumbnail_url"].startswith("/api/v1/manga/suwayomi/image?path=")
            pages = client.fetch_chapter_pages(9)
            assert pages["page_count"] == 1
            assert pages["pages"][0]["url"].startswith("/api/v1/manga/suwayomi/image?path=")
            prog = client.update_chapter_progress(9, is_read=True, last_page_read=5)
            assert prog["is_read"] is True and prog["last_page_read"] == 5

    assert len(calls) == 4


@pytest.mark.parametrize(('category', 'running'), [(None, True), (0, False), (7, True)])
def test_library_update_jobs_info(category, running):
    """
    全库及指定分类均从任务信息读取真实状态，不重复发送更新请求。
    """
    payload = {'updateLibrary': {'updateStatus': {'jobsInfo': {'isRunning': running}}}}
    with patch.object(suwayomi.SuwayomiClient, '_graphql', return_value=payload) as graphql:
        with suwayomi.SuwayomiClient(_make_settings()) as client:
            assert client.trigger_library_update(category_id=category) == {'is_running': running}
    graphql.assert_called_once()
    query, variables = graphql.call_args.args
    assert 'updateStatus { jobsInfo { isRunning } }' in ' '.join(query.split())
    assert variables == ({} if category is None else {'categoryIds': [category]})


@pytest.mark.parametrize('jobs', [None, {}, {'isRunning': 'false'}])
def test_library_update_rejects_unknown_status(jobs):
    """
    拒绝把状态缺失或类型错误当成更新正在运行。
    """
    payload = {'updateLibrary': {'updateStatus': {'jobsInfo': jobs}}}
    with patch.object(suwayomi.SuwayomiClient, '_graphql', return_value=payload):
        with suwayomi.SuwayomiClient(_make_settings()) as client:
            with pytest.raises(suwayomi.SuwayomiError, match='书架更新状态'):
                client.trigger_library_update()


def test_image_proxy_blocks_cross_origin_and_redirect():
    real_client = httpx.Client

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example.com/secret.png"})

    with patch("app.application.manga.suwayomi.httpx.Client",
               side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)):
        with suwayomi.SuwayomiClient(_make_settings()) as client:
            with pytest.raises(suwayomi.SuwayomiError, match="不属于已配置"):
                client.fetch_image("https://evil.example.com/a.png")
            with pytest.raises(suwayomi.SuwayomiError, match="不属于已配置"):
                client.fetch_image("/api/v1/manga/1/thumbnail")


def test_suwayomi_endpoint_mounted():
    from app.api.endpoints import manga_suwayomi

    suwayomi_paths = {route.path for route in manga_suwayomi.router.routes}
    assert "/suwayomi/settings" in suwayomi_paths
    assert "/suwayomi/search" in suwayomi_paths
    assert "/suwayomi/library" in suwayomi_paths
    assert "/suwayomi/chapters/{chapter_id}/pages" in suwayomi_paths
    assert "/suwayomi/image" in suwayomi_paths
    assert any(
        getattr(route, "original_router", None) is manga_suwayomi.router
        for route in manga_api.router.routes
    )
    assert TestClient is not None
