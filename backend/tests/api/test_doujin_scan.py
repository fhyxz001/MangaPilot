"""同人志目录边界、扫描报告与按页解包回归。"""

import io
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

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
    monkeypatch.setattr(doujin.store, 'get_manga_config_dir', lambda: tmp_path)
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


@pytest.mark.parametrize('name', ['作者/春.cbz', '作者/[作者] 春 (17091)/[作者] 春.CBZ'])
def test_cbz_reading(library, tmp_path: Path, name: str) -> None:
    """
    直接归档和带作品目录的 CBZ 均按文件入库，封面、页序和重扫后的进度一致。

    :param library: 隔离的扫描端点和测试挂载点。
    :param tmp_path: 归档外的测试图片目录。
    :param name: 归档相对路径。
    """
    api, root = library
    archive = root / name
    archive.parent.mkdir(exist_ok=True)
    _pages(tmp_path / '原图')
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as book:
        book.writestr('ComicInfo.xml', '<ComicInfo/>')
        for page in ('10.png', '2.png'):
            book.write(tmp_path / '原图' / page, f'章节/{page}')
    api._scan()
    status = api.status().data
    assert (status['scanned'], status['corrupt'], status['skipped']) == (1, 0, [])
    user = SimpleNamespace(id=1)
    work, = api.items(1, 24, '', 'id', user).data['items']
    assert work['file_path'] == f'/doujin/{name}' and work['page_count'] == 2
    assert (work['author'], work['title'], work['availability']) == ('作者', '春', 'available')
    item = api._item(work['id'])
    assert api.cover(item).body.startswith(b'\xff\xd8')
    assert api.book(item, user).data['total'] == 2
    for number, page in enumerate(('2.png', '10.png'), 1):
        response = api.image(number, item)
        assert response.media_type == 'image/png' and response.body == (tmp_path / '原图' / page).read_bytes()
    assert api.progress(api.Position(page=2, revision=0), item, user).data['saved']
    api._scan()
    assert api.book(api._item(work['id']), user).data['page'] == 2
    assert list(archive.parent.iterdir()) == [archive]


def test_nested_cbz_boundaries(library, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    同目录的坏包独立标记，不把封面当成另一本，也不进入更深目录或联接。

    :param library: 隔离的扫描端点和测试挂载点。
    :param monkeypatch: 模拟入库后被替换的目录联接。
    """
    api, root = library
    folder = root / '作者' / '作品'
    folder.mkdir()
    Image.new('RGB', (2, 2)).save(folder / 'cover.jpg')
    with zipfile.ZipFile(folder / '上.cbz', 'w') as book:
        book.write(folder / 'cover.jpg', '1.jpg')
    (folder / '下.cbz').touch()
    (folder / '更深').mkdir()
    (folder / '更深' / '忽略.cbz').touch()
    api._scan()
    rows = api.index.known()
    assert set(rows) == {'作者/作品/上.cbz', '作者/作品/下.cbz'}
    assert api.status().data['corrupt'] == 1
    assert [entry['path'] for entry in api.status().data['skipped']] == ['作者/作品/更深']
    with pytest.raises(HTTPException) as exc:
        api._item(rows['作者/作品/下.cbz']['id'])
    assert exc.value.status_code == 422
    for link in (root, folder.parent, folder, folder / '上.cbz'):
        monkeypatch.setattr(Path, 'is_junction', lambda path, target=link: path == target)
        with pytest.raises(HTTPException) as exc:
            api._item(rows['作者/作品/上.cbz']['id'])
        assert exc.value.status_code == 404


def test_work_path_limits(library) -> None:
    """
    即使索引含有过期或非规范的记录，也不读取散本、越界路径或第三层非 CBZ 作品。

    :param library: 隔离的扫描端点和测试挂载点。
    """
    from app.application.manga.doujin_scan import is_work_path

    _, root = library
    folder = root / '作者' / '目录'
    (folder / '子目录.cbz').mkdir(parents=True)
    (root / '散本.cbz').touch()
    (folder / '作品.zip').touch()
    (folder / '子目录.cbz' / '作品.cbz').touch()
    for name in ('散本.cbz', '作者/../散本.cbz', '作者/目录/作品.zip', '作者/目录/子目录.cbz',
                 '作者/目录/子目录.cbz/作品.cbz', folder.as_posix()):
        assert not is_work_path(root, name)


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
