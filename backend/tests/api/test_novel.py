"""
轻小说扫描、章节渲染与多设备阅读状态的接口回归。
"""

import io
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    用隔离的书库和数据库挂载轻小说路由，不启动其他后台服务。

    :param tmp_path: 临时配置目录
    :param monkeypatch: 用例结束后恢复扫描状态和路径
    :yields: 路由客户端与书库路径
    """
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    from app.api.endpoints import novel

    root = tmp_path / "books"
    root.mkdir()
    monkeypatch.setattr(novel, "novel_root", lambda: root)
    monkeypatch.setattr(novel.store, "get_manga_config_dir", lambda: tmp_path)
    monkeypatch.setattr(novel, "_status", dict(novel._status))
    app = FastAPI()
    app.include_router(novel.router)
    with TestClient(app) as client:
        yield client, root


def test_text_progress_and_rescan(library) -> None:
    """
    归类、重扫与未读重置不丢书签；旧设备不能覆盖新进度。

    :param library: 轻小说接口与临时书库
    """
    client, root = library
    text = "第一章 出发\n清晨的车站。\n第二章 抵达\n纸条写着 <晴天>。"
    (root / "星河 01.txt").write_text(text, encoding="gb18030")
    (root / "星河 02.txt").write_text(text, encoding="utf-8-sig")
    assert client.post("/scan").is_success
    report = client.get("/scan/status").json()["data"]
    assert report["scanned"] == 2 and not report["error"] and not report["broken"]
    detail = client.get("/series/detail", params={"name": "星河"}).json()["data"]
    assert [book["volume"] for book in detail["books"]] == [1, 2]
    url = f"/books/{detail['books'][0]['id']}"
    assert "&lt;晴天&gt;" in client.get(f"{url}/chapters/2").json()["data"]["html"]
    position = {"chapter": 2, "block": 1, "percent": 80, "revision": 0}
    assert client.post(f"{url}/progress", json=position).json()["data"] == {"saved": True, "revision": 1}
    stale = client.post(f"{url}/progress", json={**position, "chapter": 1}).json()["data"]
    assert not stale["saved"] and stale["chapter"] == 2 and stale["revision"] == 1
    mark = {"chapter": 2, "block": 1, "excerpt": "纸条"}
    for _ in range(2):
        assert len(client.post(f"{url}/bookmarks", json=mark).json()["data"]) == 1
    assert client.post("/series/favorite", json={"name": "星河", "enabled": True}).is_success
    assert client.post("/series/rename", json={"name": "星河", "target": "旅途"}).is_success
    (root / "星河 03.txt").write_text(text, encoding="utf-8")
    assert client.post("/scan").is_success
    found = client.get("/series", params={"state": "reading", "favorite": True}).json()["data"]
    assert found["total"] == 1 and found["items"][0]["name"] == "旅途" and found["items"][0]["volumes"] == 3
    book = client.get(url).json()["data"]
    assert book["position"]["block"] == 1 and book["bookmarks"][0]["excerpt"] == "纸条"
    assert client.post(f"{url}/finished", json={"finished": True}).is_success
    assert client.post(f"{url}/finished", json={"finished": False}).is_success
    assert client.get("/recent").json()["data"] == []
    assert client.get("/series?state=unread").json()["data"]["total"] == 1
    assert client.get(url).json()["data"]["position"]["revision"] == 3
    assert not client.post(f"{url}/progress", json=position).json()["data"]["saved"]


def test_epub_reader(library) -> None:
    """
    验证 EPUB 按书脊顺序阅读、目录与插图定位正确，单个损坏文件不影响其余书籍。

    :param library: 轻小说接口与临时书库
    """
    client, root = library
    picture = io.BytesIO()
    Image.new("RGB", (12, 18), "blue").save(picture, "PNG")
    path = root / "未命名.epub"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfile full-path="OPS/main.opf"/></container>')
        archive.writestr("OPS/main.opf", """<package xmlns:dc="http://purl.org/dc/elements/1.1/">
            <metadata><dc:title>夜航</dc:title><dc:creator>阿青</dc:creator><dc:subject>旅行</dc:subject>
            <meta name="calibre:series" content="群岛"/><meta name="calibre:series_index" content="2.5"/></metadata>
            <manifest><item id="nav" properties="nav" href="nav.xhtml"/>
            <item id="cover" properties="cover-image" href="cover.png" media-type="image/png"/>
            <item id="b" href="b.xhtml"/><item id="a" href="a.xhtml"/></manifest>
            <spine><itemref idref="a"/><itemref idref="b"/></spine></package>""")
        archive.writestr("OPS/nav.xhtml", '<html><nav><ol><li><a href="a.xhtml">离港</a></li>'
                         '<li><a href="b.xhtml#arrival">靠岸</a></li></ol></nav></html>')
        archive.writestr("OPS/b.xhtml", '<html><body><p id="arrival">初见灯塔。</p></body></html>')
        archive.writestr("OPS/a.xhtml", '<html><body><p>从港口出发。</p><img src="cover.png"/>'
                         '<a href="b.xhtml#arrival">下章</a><style>p{color:blue}</style></body></html>')
        archive.writestr("OPS/cover.png", picture.getvalue())
    (root / "损坏.epub").write_bytes(b"not an ebook")
    assert client.post("/scan").is_success
    assert client.get("/scan/status").json()["data"]["broken"] == 1
    found = client.get("/series", params={"q": "阿青 旅行"}).json()["data"]
    assert found["total"] == 1 and found["items"][0]["name"] == "群岛"
    detail = client.get("/series/detail", params={"name": "群岛"}).json()["data"]
    volume, = detail["books"]
    assert volume["title"] == "夜航" and volume["volume"] == 2.5
    url = f"/books/{volume['id']}"
    book = client.get(url).json()["data"]
    assert [entry["title"] for entry in book["toc"]] == ["离港", "靠岸"]
    html = client.get(f"{url}/chapters/1").json()["data"]["html"]
    assert "从港口出发" in html and "<style" not in html and 'data-chapter="2"' in html
    assert book["toc"][1]["anchor"] in html and f"{url}/images/" in html
    assert client.get(f"/covers/{volume['id']}.jpg").headers["content-type"] == "image/jpeg"
    hit, = client.get(f"{url}/search", params={"q": "灯塔"}).json()["data"]["items"]
    assert hit["chapter"] == 2 and hit["ordinal"] == 0
    path.write_bytes(b"replaced")
    assert client.get(url).status_code == 409
