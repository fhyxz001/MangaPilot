"""本地漫画与 115 归档目录迁移的隔离回归测试。"""

from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.application.manga.settings import MangaSettings
from app.schemas.file import FileItem


class FakeHelper:
    """只提供 115 授权存在的存储配置。"""

    def get_storage(self, storage: str):
        return SimpleNamespace(type="u115", config={"refresh_token": "token"}, id="u115")


class FakeChain:
    """在内存中模拟 115 目录、上传和删除。"""

    def __init__(self) -> None:
        self.items: dict[str, FileItem] = {}
        self.children: dict[str, list[FileItem]] = {}
        self.uploaded: list[tuple[str, int]] = []
        self.deleted: list[str] = []
        self._next_id = 1

    def _dir(self, path: str) -> FileItem:
        key = path.rstrip("/") + "/"
        if key not in self.items:
            self.items[key] = FileItem(
                storage="u115",
                fileid=f"d{self._next_id}",
                path=key,
                type="dir",
                name=Path(key).name,
            )
            self._next_id += 1
        return self.items[key]

    def get_folder(self, storage: str, path: Path) -> FileItem:
        return self._dir(path.as_posix())

    def get_file_item_strict(self, storage: str, path: Path):
        return self.items.get(path.as_posix())

    def create_folder(self, parent: FileItem, name: str) -> FileItem:
        return self._dir((Path(parent.path or "/") / name).as_posix())

    def upload_file(self, target_dir: FileItem, local_path: Path, new_name: str | None = None) -> FileItem:
        name = new_name or local_path.name
        path = (Path(target_dir.path or "/") / name).as_posix()
        size = local_path.stat().st_size
        item = FileItem(
            storage="u115",
            fileid=f"f{self._next_id}",
            path=path,
            type="file",
            name=name,
            size=size,
        )
        self._next_id += 1
        self.items[path] = item
        self.uploaded.append((path, size))
        return item

    def list_files_strict(self, item: FileItem) -> list[FileItem]:
        return list(self.children.get(item.fileid or "", []))

    def delete_file(self, item: FileItem) -> bool:
        self.deleted.append(item.fileid or "")
        return True


@pytest.fixture
def transfer_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """隔离数据库、书架目录和 115 存储链。"""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    from app.application.manga import u115_transfer as transfer
    from app.db.models.manga import MangaItem, MangaSeries

    engine = create_engine("sqlite://")
    factory = sessionmaker(bind=engine)
    MangaSeries.__table__.create(engine)
    MangaItem.__table__.create(engine)
    library = tmp_path / "books"
    library.mkdir()
    monkeypatch.setattr(transfer, "SessionFactory", factory)
    monkeypatch.setattr(transfer, "StorageHelper", FakeHelper)
    try:
        yield transfer, factory, library
    finally:
        engine.dispose()


def test_upload_archives_series_file_and_marks_item(transfer_env, monkeypatch, tmp_path):
    """上传成功后才删除本地文件，并把条目状态改为已归档。"""
    transfer, factory, library = transfer_env
    from app.db.models.manga import MangaItem, MangaSeries

    series_dir = library / "Atlas"
    series_dir.mkdir()
    source = series_dir / "Atlas Vol.01.cbz"
    source.write_bytes(b"x" * 32)
    with factory.begin() as db:
        db.add(MangaSeries(id=1, title="Atlas", title_zh="Atlas", status="ongoing"))
        db.flush()
        db.add(
            MangaItem(
                id=1,
                series_id=1,
                title="Vol 1",
                kind="volume",
                volume_no=1,
                file_path=str(source),
                file_name=source.name,
                file_format="cbz",
                file_size=32,
                page_count=1,
                missing=False,
                availability="available",
            )
        )
    fake = FakeChain()
    monkeypatch.setattr(transfer, "StorageChain", lambda: fake)
    monkeypatch.setattr(
        transfer,
        "load_manga_settings",
        lambda: MangaSettings(library_dirs=[str(library)], u115_archive_dir="/归档"),
    )

    result = transfer.run_transfer({"direction": "upload", "series_id": 1})

    assert result["failed"] == 0 and result["archived"] == 1
    assert not source.exists()
    assert fake.uploaded == [("/归档/Atlas/Atlas Vol.01.cbz", 32)]
    with factory() as db:
        item = db.get(MangaItem, 1)
        assert item is not None and item.missing and item.availability == "archived_115"


def test_restore_single_book_downloads_and_keeps_remote(transfer_env, monkeypatch):
    """取回单本漫画后写入本地并索引，保留 115 源文件。"""
    transfer, _, library = transfer_env
    fake = FakeChain()
    book = FileItem(
        storage="u115",
        fileid="f1",
        path="/123/Vol 1.cbz",
        type="file",
        name="Vol 1.cbz",
        size=8,
        pickcode="pick",
    )
    fake.children["123"] = [book]
    monkeypatch.setattr(transfer, "StorageChain", lambda: fake)
    monkeypatch.setattr(
        transfer,
        "load_manga_settings",
        lambda: MangaSettings(library_dirs=[str(library)], u115_restore_dir=str(library)),
    )

    def fake_download(chain, item, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * 8)
        return True

    indexed = []
    monkeypatch.setattr(transfer, "_download_file", fake_download)
    monkeypatch.setattr(
        transfer,
        "index_paths",
        lambda paths, force=False: indexed.append(paths) or {"failures": []},
    )
    item_id = transfer._cloud_id("file:f1")

    result = transfer.run_transfer({"direction": "download", "cid": "123", "item_id": item_id})

    assert result["failed"] == 0 and result["downloaded"] == 1
    target = library / "Vol 1.cbz"
    assert target.exists()
    assert fake.deleted == []
    assert indexed and target in indexed[0]


@pytest.mark.parametrize("scan_error", [None, "索引不可用"])
def test_restore_folder_preserves_tree_and_scans_local(transfer_env, monkeypatch, scan_error):
    """复制目录树并触发局部扫描，扫描成功或失败均保留云端文件和目录。"""
    transfer, _, library = transfer_env
    fake = FakeChain()
    folder = FileItem(
        storage="u115",
        fileid="d2",
        path="/200/sub/",
        type="dir",
        name="sub",
    )
    nested = FileItem(
        storage="u115",
        fileid="f2",
        path="/200/sub/Vol 2.cbz",
        type="file",
        name="Vol 2.cbz",
        size=8,
        pickcode="pick2",
    )
    fake.children["200"] = [folder]
    fake.children["d2"] = [nested]
    monkeypatch.setattr(transfer, "StorageChain", lambda: fake)
    monkeypatch.setattr(
        transfer,
        "load_manga_settings",
        lambda: MangaSettings(library_dirs=[str(library)], u115_restore_dir=str(library)),
    )

    def fake_download(chain, item, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * 8)
        return True

    scanned = []
    monkeypatch.setattr(transfer, "_download_file", fake_download)
    monkeypatch.setattr(
        transfer,
        "run_shelf_scan",
        lambda roots: scanned.append(roots) or {"error": scan_error},
    )

    result = transfer.run_transfer({"direction": "download", "cid": "200", "name": "Atlas"})

    assert result["failed"] == (1 if scan_error else 0)
    assert result["downloaded"] == 1
    target_dir = library / "Atlas"
    assert (target_dir / "sub" / "Vol 2.cbz").exists()
    assert scanned == [[str(target_dir)]]
    assert fake.deleted == []


def test_restore_picture_book_only_copies_direct_images(transfer_env, monkeypatch):
    """
    虚拟图片卷不应递归复制整棵目录或删除任何原件。
    """
    transfer, _, library = transfer_env
    fake = FakeChain()
    fake.children['42'] = [
        FileItem(fileid='1', name='p1.JPG', type='file'),
        FileItem(fileid='2', name='sub', type='dir'),
        FileItem(fileid='3', name='book.zip', type='file'),
    ]
    paths = []
    monkeypatch.setattr(transfer, 'load_manga_settings', lambda: MangaSettings(
        library_dirs=[str(library)], u115_restore_dir=str(library),
    ))
    monkeypatch.setattr(transfer, 'StorageChain', lambda: fake)
    monkeypatch.setattr(transfer, '_download_file', lambda chain, item, target: paths.append(target))
    monkeypatch.setattr(transfer, 'run_shelf_scan', lambda roots: {})
    result = transfer.run_transfer({'direction': 'download', 'cid': '42', 'item_id': transfer._cloud_id('dir:42')})
    assert result['downloaded'] == 1 and not fake.deleted
    assert paths == [library / '115-42' / 'p1.JPG']
