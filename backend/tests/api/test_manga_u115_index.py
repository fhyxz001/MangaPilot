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
