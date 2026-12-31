"""同人志目录边界、扫描报告与按页解包回归。"""

import io
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    隔离同人志索引、挂载点和状态。

    :param tmp_path: 临时配置目录。
    :param monkeypatch: 恢复测试前的模块状态。
    """
    monkeypatch.setenv('CONFIG_DIR', str(tmp_path))
    from app.api.endpoints import doujin

    root = tmp_path / 'books'
    (root / '作者').mkdir(parents=True)
    monkeypatch.setattr(doujin, 'DOUJIN_ROOT', root)
    monkeypatch.setattr(doujin.index, 'get_manga_config_dir', lambda: tmp_path)
    monkeypatch.setattr(doujin, '_status', dict(doujin._status))
    return doujin, root


def _pages(folder: Path) -> None:
    """
    创建两张顺序可判别的图片。

    :param folder: 页目录。
    """
    folder.mkdir()
    Image.new('RGB', (3, 3), 'red').save(folder / '10.png')
    Image.new('RGB', (3, 3), 'blue').save(folder / '2.png')


def test_folder_scan_and_report(library) -> None:
    """
    图片文件夹作为单本，深层目录及根目录散本应有跳过原因。

    :param library: 隔离的扫描端点和测试挂载点。
    """
    api, root = library
    folder = root / '作者' / '画集'
    _pages(folder)
    (folder / '.001.png').touch()
    (root / '散本.zip').touch()
    (folder / '更深').mkdir()
    (folder / '更深' / '不应扫描.cbz').touch()
    (root / '作者' / '坏包.7z').touch()
    api._scan()
    status = api.status().data
    assert not status['error'] and status['scanned'] == 2 and status['corrupt'] == 1
    assert status['skipped_count'] == 3
    skipped = {row['path']: row['reason'] for row in status['skipped']}
    assert '根目录' in skipped['散本.zip'] and '层' in skipped['作者/画集/更深']
    row = api.index.known()['作者/画集']
    assert row['pages'] == 2 and row['size'] == sum(p.stat().st_size for p in folder.glob('*.png'))
    data, mime = api._page(api._item(row['id']), 1)
    assert mime == 'image/png' and Image.open(io.BytesIO(data)).getpixel((0, 0)) == (0, 0, 255)
    assert api.cover(api._item(row['id'])).body.startswith(b'\xff\xd8')
    (folder / '10.png').unlink()
    os.utime(folder, ns=(row['stamp'], row['stamp'] + 2_000_000_000))
    with pytest.raises(HTTPException) as exc:
        api._item(row['id'])
    assert exc.value.status_code == 409
    api._scan()
    assert api._item(row['id'])['pages'] == 1


@pytest.mark.parametrize('extension', ['.7z', '.CB7'])
def test_actual_seven_zip(library, extension: str, tmp_path: Path) -> None:
    """
    有系统工具时创建真实固实包，验证中文目录、自然排序和按需单页输出。

    :param library: 隔离的扫描端点和测试挂载点。
    :param extension: 归档后缀名。
    :param tmp_path: 未归档图片的暂存目录。
    """
    seven = shutil.which('7z') or shutil.which('7zz')
    if not seven:
        pytest.skip('本机没有 7z 或 7zz')
    api, root = library
    _pages(tmp_path / '章节')
    archive = root / '作者' / f'书名{extension}'
    subprocess.run([seven, 'a', '-t7z', str(archive), '章节'], cwd=tmp_path, check=True, timeout=15)
    api._scan()
    item = api._item(1)
    assert item['pages'] == 2
    assert Image.open(io.BytesIO(api._page(item, 1)[0])).getpixel((0, 0)) == (0, 0, 255)
    assert Image.open(io.BytesIO(api._page(item, 2)[0])).getpixel((0, 0)) == (255, 0, 0)
    assert list(archive.parent.iterdir()) == [archive]


def test_scan_boundaries_and_snapshot(library, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    限制报告大小；目录被替换为联接时既不可读取，也不发布失败扫描的空快照。

    :param library: 隔离的扫描端点和测试挂载点。
    :param monkeypatch: 以可跨平台的联接判断替身验证路径检查。
    """
    api, root = library
    folder = root / '作者' / '图册'
    _pages(folder)
    for number in range(205):
        (root / f'{number}.zip').touch()
    api._scan()
    status = api.status().data
    assert status['skipped_count'] == 205 and len(status['skipped']) == 200
    assert all('/' not in entry['path'] for entry in status['skipped'])
    row = api.index.known()['作者/图册']
    monkeypatch.setattr(Path, 'is_junction', lambda path: path == folder.parent)
    with pytest.raises(HTTPException) as exc:
        api._item(row['id'])
    assert exc.value.status_code == 404
    monkeypatch.setattr(Path, 'is_junction', lambda path: path == root)
    api._scan()
    assert api.status().data['error'] and api.index.find(row['id']) is not None


def test_reject_unsafe_archives(library, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    不依赖外部程序验证加密、越界、选项与异常列表的拒绝行为。

    :param library: 隔离的扫描端点和测试挂载点。
    :param monkeypatch: 替换系统工具与技术列表输出。
    """
    from app.application.manga import reader

    _, root = library
    archive = root / '作者' / '异常.cb7'
    archive.touch()
    monkeypatch.setattr(reader.shutil, 'which', lambda _: None)
    with pytest.raises(reader.ReaderError, match='安装'):
        reader.read_book(str(archive))
    monkeypatch.setattr(reader, '_seven_tool', lambda: '7z')
    for fields in ['../1.png', '@1.jpg', '-1.png', '*.jpg', 'C:\\1.jpg', '1.jpg\nEncrypted = +']:
        monkeypatch.setattr(reader, '_command', lambda _, record=fields: f'Path = {record}\n\n'.encode())
        with pytest.raises(reader.ReaderError):
            reader.read_book(str(archive))


def test_seven_zip_page_selection(library, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    无系统解包工具时也验证列表解析、目录排除、自然排序与只解压所选页。

    :param library: 隔离的扫描端点和测试挂载点。
    :param monkeypatch: 替换命令边界，保留目录缓存与页面校验。
    """
    from app.application.manga import reader

    api, root = library
    archive = root / '作者' / '画集.cb7'
    archive.touch()
    commands = []

    def command(args: list[str]) -> bytes:
        """
        返回模拟技术列表或真实 PNG 字节。

        :param args: 阅读器提供的参数列表。
        """
        commands.append(args)
        if args[1] == 'l':
            return ('Path = 目录.png\nAttributes = D\n\nPath = 画集/10.png\n\n'
                    'Path = 画集/第 1 页.png\n\nPath = 画集/2.png\n\nPath = ComicInfo.xml\n').encode()
        data = io.BytesIO()
        Image.new('RGB', (3, 3), 'green').save(data, 'PNG')
        return data.getvalue()

    monkeypatch.setattr(reader, '_seven_tool', lambda: '7zz')
    monkeypatch.setattr(reader, '_command', command)
    api._scan()
    item = api._item(1)
    assert item['pages'] == 3
    assert api._page(item, 1)[1] == 'image/png'
    assert len(commands) == 2
    assert commands[1] == ['7zz', 'x', '-t7z', '-so', '-spd', '--', str(archive), '画集/2.png']
