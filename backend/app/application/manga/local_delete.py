"""本地漫画删除：校验扫描快照，临时改名，索引提交后再解除文件。"""

import os
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from app.application.manga.archive import list_folder_images
from app.application.manga.parser import MANGA_ARCHIVE_EXTENSIONS
from app.application.manga.quality import identity


def local_files(path: Path, folder: bool, size: int, modified: int, libraries: list[Path]) -> dict[Path, list[int]]:
    """
    只处理书库内已索引的漫画文件或图片卷的直接图片，绝不递归删除目录。

    :param libraries: 服务端配置的可访问书库根路径
    :return: 每个实际文件及其身份快照
    :raises ValueError: 根目录、路径类型或扫描快照不匹配
    """
    if path in libraries or not any(path.is_relative_to(root) for root in libraries):
        raise ValueError('不允许删除书库根目录或库外文件')
    stamp = identity(path)
    if folder and path.is_dir():
        files = {page: identity(page) for page in list_folder_images(path)}
        actual = sum(row[2] for row in files.values()), max([stamp[3], *(row[3] for row in files.values())])
    elif not folder and path.is_file() and path.suffix.lower() in MANGA_ARCHIVE_EXTENSIONS:
        files = {path: stamp}
        actual = stamp[2], stamp[3]
    else:
        raise ValueError('不是可删除的本地漫画文件')
    if not files or actual != (size, modified):
        raise ValueError('漫画文件已变化，请重新扫描书架')
    return files


@contextmanager
def stage_delete(files: dict[Path, list[int]]):
    """
    同目录暂存；事务失败时恢复原名，提交后仅清除已核对身份的暂存文件。

    :param files: 已确认的文件清单
    :yields: 事务提交后未能清除的暂存路径
    """
    staged = {}
    pending = []
    try:
        for path, stamp in files.items():
            temp = path.with_name(f'.mangapilot-{uuid4().hex}.deleting')
            if identity(path) != stamp or os.path.lexists(temp):
                raise ValueError('文件已变化，请重新预览')
            path.rename(temp)
            staged[temp] = path
            if identity(temp) != stamp:
                raise ValueError('暂存文件核验失败')
        yield pending
    except Exception:
        for temp, path in reversed(staged.items()):
            try:
                if os.path.lexists(path) or identity(temp) != files[path]:
                    raise ValueError('原路径或文件已变化')
                temp.rename(path)
            except (OSError, ValueError):
                pending.append(str(temp))
        if pending:
            raise ValueError('部分文件需手动恢复：' + '、'.join(pending)) from None
        raise
    for temp, path in staged.items():
        try:
            if identity(temp) != files[path]:
                raise ValueError('暂存文件已变化')
            temp.unlink()
        except (OSError, ValueError):
            pending.append(str(temp))
