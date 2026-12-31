"""通过真实 Atom 链接和临时压缩包核验 OPDS-PSE 接入。"""

import io
import secrets
import zipfile
from xml.etree import ElementTree as ET

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    """
    构建与用户书库无关的卷册目录和客户端。

    :param tmp_path: 临时配置、数据库和漫画目录。
    :param monkeypatch: 测试结束时还原服务依赖及凭证。
    """
    monkeypatch.setenv('CONFIG_DIR', str(tmp_path))
    from app.api.endpoints import manga_social as social
    from app.application.manga.settings import MangaSettings

    root = tmp_path / 'library'
    root.mkdir()
    book = root / 'A&B.cbz'
    with zipfile.ZipFile(book, 'w') as archive:
        for name, color in [('10.png', 'blue'), ('2.png', 'red')]:
            data = io.BytesIO()
            Image.new('RGBA', (40, 60), color).save(data, 'PNG')
            archive.writestr(name, data.getvalue())
    engine = create_engine(f'sqlite:///{tmp_path / "opds.db"}')
    factory = sessionmaker(bind=engine)
    social.MangaSeries.__table__.create(engine)
    social.MangaItem.__table__.create(engine)
    with factory.begin() as db:
        db.add(social.MangaSeries(id=1, title='A&B'))
        db.add(social.MangaItem(id=1, series_id=1, title='A&B', file_name=book.name, file_path=str(book),
                                file_format='cbz', page_count=2, file_size=book.stat().st_size))
    monkeypatch.setattr(social, 'SessionFactory', factory)
    cfg = MangaSettings(library_dirs=[str(root)])
    monkeypatch.setattr(social, 'load_manga_settings', lambda: cfg)
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv('MANGAPILOT_OPDS_TOKEN', token)
    app = FastAPI()
    app.include_router(social.router, prefix='/api/v1/manga')
    try:
        with TestClient(app) as client:
            yield client, token, factory, social.MangaItem, book
    finally:
        engine.dispose()


_BASE = '/api/v1/manga/social/opds'
_STREAM = _BASE + '/stream/1?page=0'


def test_pse_reader(catalog):
    """
    模拟阅读器从系列目录打开真实卷册并依次读取首尾页。

    :param catalog: 独立书库与 OPDS 凭证。
    """
    client, token, _, _, book = catalog
    client.auth = ('manga', token)
    root = ET.fromstring(client.get(_BASE).content)
    subsection = root.find('.//{*}link[@rel="subsection"]')
    feed = client.get(subsection.attrib['href'])
    assert token not in feed.text and str(book.parent) not in feed.text
    entry = ET.fromstring(feed.content).find('{*}entry')
    link = entry.find('{*}link[@rel="http://vaemendis.net/opds-pse/stream"]')
    assert link.attrib['{http://vaemendis.net/opds-pse/ns}count'] == '2'
    assert link.attrib['type'] == 'image/jpeg'
    for page, channel in [(0, 0), (1, 2)]:
        url = link.attrib['href'].replace('{pageNumber}', str(page))
        response = client.get(url)
        assert response.status_code == 200
        assert response.headers['content-type'] == link.attrib['type']
        assert 'no-store' in response.headers['cache-control']
        with Image.open(io.BytesIO(response.content)) as image:
            assert image.format == 'JPEG' and image.getpixel((0, 0))[channel] > 245
    acquire = entry.find('{*}link[@rel="http://opds-spec.org/acquisition"]')
    assert client.get(acquire.attrib['href']).content == book.read_bytes()


def test_pse_access(catalog, monkeypatch):
    """
    无凭证、越界、失效书库路径和关闭服务均不能读取页面。

    :param catalog: 临时漫画卷册。
    :param monkeypatch: 模拟移除独立令牌。
    """
    client, token, factory, item, book = catalog
    assert client.get(_STREAM).status_code == 401
    assert client.get(_STREAM, auth=('other', token)).status_code == 401
    client.headers['Authorization'] = f'Bearer {token}'
    assert client.get(_STREAM).status_code == 200
    assert client.get(_BASE + '/stream/1?page=-1').status_code == 422
    assert client.get(_BASE + '/stream/1?page=2').status_code == 404
    assert client.get(_BASE + '/stream/999?page=0').status_code == 404
    outside = book.rename(book.parent.parent / book.name)
    with factory.begin() as db:
        db.get(item, 1).file_path = str(outside)
    assert client.get(_STREAM).status_code == 404
    assert client.get(_BASE + '/download/1').status_code == 404
    monkeypatch.delenv('MANGAPILOT_OPDS_TOKEN')
    assert client.get(_STREAM).status_code == 404
    assert client.get(_BASE).status_code == 404


def test_pse_folder_and_exclusions(catalog):
    """
    验证图片目录只允许串流，损坏或移除的卷、同人志目录不得出现在目录中。

    :param catalog: 临时漫画卷册。
    """
    client, token, factory, item, book = catalog
    folder = book.parent / 'album'
    folder.mkdir()
    cover = folder / 'cover.jpg'
    Image.new('RGB', (24, 48), 'red').save(cover)
    with factory.begin() as db:
        db.add(item(id=2, series_id=1, title='album', file_name='album', file_path=str(folder),
                    file_format='folder', page_count=1))
        db.add(item(id=3, series_id=1, title='private', file_name='private.cbz', file_path='/doujin/private.cbz',
                    file_format='cbz', page_count=2))
        db.get(item, 1).is_corrupt = True
    client.auth = ('manga', token)
    feed = client.get(_BASE + '/1')
    assert 'album' in feed.text and '/download/' not in feed.text
    assert 'private.cbz' not in feed.text and '/stream/1?' not in feed.text
    assert client.get(_BASE + '/download/2').status_code == 404
    assert client.get(_BASE + '/stream/2?page=0').content == cover.read_bytes()
    with factory.begin() as db:
        db.get(item, 2).removed_at = 1.0
    assert client.get(_BASE + '/stream/2?page=0').status_code == 404
    assert 'subsection' not in client.get(_BASE).text
    assert client.get(_BASE + '/1').status_code == 404


def test_pse_stale_index(catalog):
    """
    扫描后归档损坏时返回无路径提示；缺少页数时不发布虚假链接。

    :param catalog: 临时漫画卷册。
    """
    client, token, factory, item, book = catalog
    client.auth = ('manga', token)
    with factory.begin() as db:
        db.get(item, 1).page_count = 0
    feed = client.get(_BASE + '/1')
    assert '/download/1' in feed.text and '/stream/1' not in feed.text
    assert client.get(_STREAM).status_code == 404
    with factory.begin() as db:
        db.get(item, 1).page_count = 2
    book.write_bytes(b'invalid archive')
    error = client.get(_STREAM)
    assert error.status_code == 422 and str(book.parent) not in error.text
