"""本地漫画删除：校验扫描快照，临时改名，索引提交后再解除文件。"""

import os
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from app.application.manga.archive import detect_format, list_folder_images
from app.application.manga.quality import identity


def local_files(path: Path, file_format: str, size: int, modified: int) -> dict[Path, list[int]]:
    """
    按服务端索引而非可变的扫描目录定位卷册；图片卷只展开直接图片，不删除目录。

    :param path: 已选本地卷册的索引绝对路径，不接受客户端传入路径
    :param file_format: 扫描时识别的漫画格式
    :param size: 扫描时的文件大小或直接图片总大小
    :param modified: 扫描时的纳秒时间戳
    :return: 每个实际文件及其身份快照
    :raises ValueError: 文件系统根目录、路径类型或扫描快照不匹配
    """
    stamp = identity(path)
    if path == path.parent or not file_format or detect_format(path) != file_format:
        raise ValueError('漫画类型与索引不符，请重新扫描书架')
    if file_format == 'folder':
        files = {page: identity(page) for page in list_folder_images(path)}
        actual = sum(row[2] for row in files.values()), max([stamp[3], *(row[3] for row in files.values())])
    elif path.is_file():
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
