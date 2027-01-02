"""115 云书架本地索引、防风控抓取、每日定时调度与零请求查询测试。"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.application.manga import u115_index
from app.application.manga.settings import MangaSettings, U115MangaDir
from app.schemas.file import FileItem


def _patch_env(monkeypatch, tmp_path, settings: MangaSettings, tree: dict[str, list[FileItem] | Exception]):
    """隔离 SQLite 配置目录、设置与虚拟 115 目录树。"""
    monkeypatch.setattr(u115_index, "get_manga_config_dir", lambda: tmp_path)
    monkeypatch.setattr(u115_index, "load_manga_settings", lambda: settings)
    monkeypatch.setattr(u115_index, "u115_account", lambda: ("u115", "acct-1"))
    sleeps: list[float] = []
    monkeypatch.setattr(u115_index, "_sleep_fn", lambda sec: sleeps.append(sec))

    chain = Mock()

    def fake_list(folder: FileItem):
        res = tree[str(folder.fileid)]
        if isinstance(res, Exception):
            raise res
        return res

    chain.list_files_strict.side_effect = fake_list
    monkeypatch.setattr(u115_index, "StorageChain", lambda: chain)
    return chain, sleeps


def test_index_groups_archives_categories_and_picture_volumes(monkeypatch, tmp_path):
    """支持平铺归档、分类子目录及多卷图片目录，并确保查询不触发 115 请求。"""
    settings = MangaSettings(
        u115_manga_dirs=[U115MangaDir(cid="100", name="我的漫画", path="/我的漫画")],
        u115_index_request_delay_ms=500,
        u115_index_max_depth=5,
        ingest_min_images=2,
    )
    tree = {
        "100": [
            FileItem(fileid="101", name="少年向", type="dir"),
            FileItem(fileid="102", name="[尾田] 海贼王", type="dir"),
            FileItem(fileid="103", name="星海 Vol.01.cbz", type="file", size=1000, modify_time=10.0),
        ],
        "101": [
            FileItem(fileid="201", name="进击的巨人", type="dir"),
        ],
        "201": [
            FileItem(fileid="301", name="001.cbz", type="file", size=500, modify_time=20.0),
            FileItem(fileid="302", name="002.cbz", type="file", size=600, modify_time=25.0),
        ],
        "102": [
            FileItem(fileid="401", name="Vol.01", type="dir"),
            FileItem(fileid="402", name="Vol.02", type="dir"),
        ],
        "401": [
            FileItem(fileid="501", name="01.jpg", type="file", size=100, modify_time=30.0),
            FileItem(fileid="502", name="02.jpg", type="file", size=100, modify_time=31.0),
        ],
        "402": [
            FileItem(fileid="503", name="01.jpg", type="file", size=120, modify_time=32.0),
            FileItem(fileid="504", name="02.jpg", type="file", size=120, modify_time=33.0),
        ],
    }
    chain, sleeps = _patch_env(monkeypatch, tmp_path, settings, tree)

    result = u115_index.run_index_sync(manual=True)
    assert result["status"] == "completed"
    assert result["series_count"] == 3
    assert result["book_count"] == 5
    assert result["requests"] == 6
    assert len(sleeps) >= 5  # 除首次请求外均有防风控间隔

    # 查询本地索引绝不调用 115 接口
    chain.list_files_strict.reset_mock()
    listing = u115_index.list_indexed_series("acct-1", sort="title")
    assert listing["total"] == 3
    titles = [item["title"] for item in listing["items"]]
    assert "星海" in titles
    assert "进击的巨人" in titles
    assert "海贼王" in titles
    chain.list_files_strict.assert_not_called()

    # 校验图片卷系列详情及直达阅读 ID 一致
    one_piece = next(item for item in listing["items"] if item["title"] == "海贼王")
    assert one_piece["book_count"] == 2
    assert one_piece["picture_count"] == 4
    detail = u115_index.get_indexed_series_detail("acct-1", one_piece["id"])
    assert detail is not None
    assert len(detail["items"]) == 2
    assert detail["items"][0]["id"] == u115_index.cloud_id("dir:401")
    assert detail["items"][0]["cid"] == "401"
    chain.list_files_strict.assert_not_called()


def test_failed_root_keeps_previous_index_and_circuit_breaks(monkeypatch, tmp_path):
    """目录读取失败时保留旧索引；连续失败 3 次触发熔断。"""
    settings = MangaSettings(
        u115_manga_dirs=[
            U115MangaDir(cid="10", name="好目录", path="/好目录"),
            U115MangaDir(cid="20", name="坏目录", path="/坏目录"),
        ],
        u115_index_request_delay_ms=300,
    )
    good_tree = {
        "10": [FileItem(fileid="11", name="好书 Vol.01.cbz", type="file", size=100)],
        "20": [FileItem(fileid="21", name="旧书 Vol.01.cbz", type="file", size=200)],
    }
    _patch_env(monkeypatch, tmp_path, settings, good_tree)
    assert u115_index.run_index_sync(manual=True)["series_count"] == 2

    bad_tree = {
        "10": [FileItem(fileid="11", name="好书 Vol.01.cbz", type="file", size=100)],
        "20": RuntimeError("rate limit"),
    }
    _patch_env(monkeypatch, tmp_path, settings, bad_tree)
    res = u115_index.run_index_sync(manual=True)
    assert res["status"] == "partial"
    assert res["error"] is None
    assert res["warning"]
    assert res["kept_old_roots"] == 1

    # 旧索引仍完整保留
    listing = u115_index.list_indexed_series("acct-1")
    assert listing["total"] == 2

    # 连续 3 次失败触发熔断
    all_bad_settings = MangaSettings(
        u115_manga_dirs=[U115MangaDir(cid=str(i), name=f"D{i}", path=f"/D{i}") for i in range(1, 6)],
        u115_index_request_delay_ms=300,
    )
    all_bad_tree = {str(i): RuntimeError("blocked") for i in range(1, 6)}
    chain, _ = _patch_env(monkeypatch, tmp_path, all_bad_settings, all_bad_tree)
    aborted = u115_index.run_index_sync(manual=True)
    assert aborted["status"] == "failed"
    assert aborted["requests"] == u115_index.MAX_CONSECUTIVE_ERRORS
    assert chain.list_files_strict.call_count == u115_index.MAX_CONSECUTIVE_ERRORS


def test_daily_schedule_runs_once_per_day(monkeypatch, tmp_path):
    """每天在设定时间后最多自动触发一次索引更新。"""
    settings = MangaSettings(
        u115_manga_dirs=[U115MangaDir(cid="10", name="漫画", path="/漫画")],
        u115_index_auto_enabled=True,
        u115_index_hour=4,
        u115_index_minute=30,
    )
    tree = {"10": [FileItem(fileid="11", name="Test Vol.01.cbz", type="file", size=100)]}
    _patch_env(monkeypatch, tmp_path, settings, tree)

    class EarlyDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 30, 3, 15)

    class DueDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 30, 5, 0)

    monkeypatch.setattr(u115_index, "datetime", EarlyDatetime)
    assert u115_index.is_daily_sync_due(settings) is False

    monkeypatch.setattr(u115_index, "datetime", DueDatetime)
    assert u115_index.is_daily_sync_due(settings) is True

    # 执行完成后当天不再重复触发
    u115_index.run_index_sync(manual=False)
    assert u115_index.is_daily_sync_due(settings) is False


def test_index_api_endpoints_and_prune(monkeypatch, tmp_path):
    """API 支持保存目录配置、清理已移除目录、查询本地索引并拦截未配置同步。"""
    from app.api.endpoints import manga_u115 as api

    saved_box = {"cfg": MangaSettings()}
    monkeypatch.setattr(u115_index, "get_manga_config_dir", lambda: tmp_path)
    monkeypatch.setattr(api, "_account", lambda: ("u115", "acct-1"))
    monkeypatch.setattr(api, "load_manga_settings", lambda: saved_box["cfg"])

    def fake_save(cfg: MangaSettings):
        saved_box["cfg"] = cfg
        return cfg

    monkeypatch.setattr(api, "save_manga_settings", fake_save)

    # 未配置目录时拒绝手动同步
    with pytest.raises(HTTPException) as exc:
        api.index_sync()
    assert exc.value.status_code == 400

    # 保存重复目录时自动去重
    resp = api.save_index_config(
        api.IndexConfigPayload(
            dirs=[
                U115MangaDir(cid="10", name="漫画A", path="/漫画A"),
                U115MangaDir(cid="10", name="重复A", path="/漫画A"),
                U115MangaDir(cid="20", name="漫画B", path="/漫画B"),
            ],
            auto_enabled=True,
            hour=6,
            minute=0,
            request_delay_ms=1500,
            max_depth=4,
        )
    )
    assert len(resp.data["dirs"]) == 2
    assert resp.data["hour"] == 6

    # 先写入两个目录的索引，再移除其中一个，验证旧索引同步清理
    monkeypatch.setattr(u115_index, "load_manga_settings", lambda: saved_box["cfg"])
    monkeypatch.setattr(u115_index, "u115_account", lambda: ("u115", "acct-1"))
    tree = {
        "10": [FileItem(fileid="11", name="A Vol.01.cbz", type="file", size=100)],
        "20": [FileItem(fileid="21", name="B Vol.01.cbz", type="file", size=200)],
    }
    _patch_env(monkeypatch, tmp_path, saved_box["cfg"], tree)
    u115_index.run_index_sync(manual=True)
    assert api.index_series(page=1, count=24).data["total"] == 2

    api.save_index_config(
        api.IndexConfigPayload(dirs=[U115MangaDir(cid="10", name="漫画A", path="/漫画A")])
    )
    remaining = api.index_series(page=1, count=24).data
    assert remaining["total"] == 1
    assert remaining["items"][0]["root_cid"] == "10"

    # disconnect 清理索引
    u115_index.clear_index("acct-1")
    assert api.index_series(page=1, count=24).data["total"] == 0


def test_index_shelf_filters_facets_recent_and_volumes_batch(monkeypatch, tmp_path):
    """
    验证 115 索引书架筛选、分面统计、负值用户继续阅读与真实卷册批量查询（无伪造缺卷）。
    """
    import json
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.endpoints import manga_u115 as api
    from app.db.adapters import manga_reader as reader_store

    settings = MangaSettings(
        u115_manga_dirs=[U115MangaDir(cid="10", name="漫画", path="/漫画")],
        u115_index_request_delay_ms=300,
    )
    tree = {
        "10": [
            FileItem(fileid="101", name="[恋爱] 纯爱物语", type="dir"),
            FileItem(fileid="102", name="[推理] 迷雾事件", type="dir"),
            FileItem(fileid="103", name="[奇幻] 勇者之路", type="dir"),
        ],
        "101": [
            FileItem(fileid="201", name="Vol.01.cbz", type="file", size=100, modify_time=10.0),
            FileItem(fileid="202", name="Vol.03.cbz", type="file", size=120, modify_time=11.0),
        ],
        "102": [
            FileItem(fileid="301", name="Vol.01.cbz", type="file", size=200, modify_time=20.0),
        ],
        "103": [
            FileItem(fileid="401", name="Vol.01.cbz", type="file", size=300, modify_time=30.0),
        ],
    }
    _patch_env(monkeypatch, tmp_path, settings, tree)
    monkeypatch.setattr(api, "_account", lambda: ("u115", "acct-1"))
    monkeypatch.setattr(reader_store, "get_manga_config_dir", lambda: tmp_path)
    monkeypatch.setattr(u115_index, "cached_cover_url", lambda path: "/api/v1/manga/covers/u115.jpg" if "迷雾事件" in str(path) else None)
    monkeypatch.setattr(u115_index, "cover_path", lambda scope, row: tmp_path / row["title"])

    assert u115_index.run_index_sync(manual=True)["series_count"] == 3
    all_series = u115_index.list_indexed_series("acct-1", sort="title")["items"]
    by_title = {item["title"]: item for item in all_series}
    s_love = by_title["纯爱物语"]["id"]
    s_myst = by_title["迷雾事件"]["id"]
    s_fant = by_title["勇者之路"]["id"]

    # 使用与 manga_u115._resolve 完全一致的负值隔离键写入真实进度
    owner = -u115_index.cloud_id("7:acct-1")
    b_love_1 = u115_index.cloud_id("file:201")
    b_myst_1 = u115_index.cloud_id("file:301")
    with reader_store._store() as rdb:
        # 纯爱物语读完第 1 卷，仍有第 3 卷未读
        rdb.execute("INSERT INTO progress VALUES (?, ?, 0.0, 20, 20, 1, 1, 100.0)", (owner, b_love_1))
        # 迷雾事件读完唯一 1 卷
        rdb.execute("INSERT INTO progress VALUES (?, ?, 0.0, 30, 30, 1, 1, 200.0)", (owner, b_myst_1))

    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.get_current_active_superuser] = lambda: SimpleNamespace(id=7)
    with TestClient(app) as client:
        resp = client.get("/115/index/series", params={"with_facets": "true", "default_bay": 0})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["facets"] == {
            "bays": [1, 0, 1, 1],
            "unscraped": 2,
            "reading": 1,
            "completed": 1,
            "unread": 1,
        }
        assert [r["id"] for r in client.get("/115/index/series?filter=reading").json()["data"]["items"]] == [s_love]
        assert [r["id"] for r in client.get("/115/index/series?filter=completed").json()["data"]["items"]] == [s_myst]
        assert [r["id"] for r in client.get("/115/index/series?filter=unread").json()["data"]["items"]] == [s_fant]
        assert {r["id"] for r in client.get("/115/index/series?filter=unscraped").json()["data"]["items"]} == {s_love, s_fant}
        assert [r["id"] for r in client.get("/115/index/series?category=2").json()["data"]["items"]] == [s_myst]
        custom = json.dumps(["占位", "", "", "纯爱"])
        assert [r["id"] for r in client.get("/115/index/series", params={"category": 3, "rules": custom}).json()["data"]["items"]] == [s_love]
        assert [r["id"] for r in client.get(f"/115/index/series?ids={s_myst},{s_fant}").json()["data"]["items"]] == [s_fant, s_myst]
        assert [r["id"] for r in client.get("/115/index/series?sort=last_read").json()["data"]["items"][:2]] == [s_myst, s_love]
        assert {r["id"] for r in client.get("/115/index/series?sort=random").json()["data"]["items"]} == {s_love, s_myst, s_fant}
        assert client.get("/115/index/series?ids=invalid").status_code == 422

        recent_resp = client.get("/115/index/recent?limit=24")
        assert recent_resp.status_code == 200
        recent_items = recent_resp.json()["data"]["items"]
        # 仅纯爱物语有后续未读卷 Vol.03；迷雾事件已全读完；勇者之路无进度
        assert [r["series_id"] for r in recent_items] == [s_love]
        assert recent_items[0]["next_item_id"] == u115_index.cloud_id("file:202")
        assert recent_items[0]["next_title"] == "Vol.03"

        batch_resp = client.post("/115/index/volumes-batch", json={"ids": [s_love, s_myst, 9999]})
        assert batch_resp.status_code == 200
        batch_items = batch_resp.json()["data"]["items"]
        assert set(batch_items) == {str(s_love), str(s_myst)}
        love_vols = batch_items[str(s_love)]
        # Vol.01 与 Vol.03 之间绝不构造伪造缺卷
        assert love_vols["gap_count"] == 0
        assert len(love_vols["volumes"]) == 2
        assert all(v["gap"] is False and v["disabled"] is False for v in love_vols["volumes"])
        assert love_vols["volumes"][0]["finished"] is True
        assert love_vols["volumes"][0]["progress"] == 1.0
