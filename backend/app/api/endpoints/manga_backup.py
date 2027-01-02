"""
完整备份的列表、创建、删除与恢复接口。

备份包含站点和网盘凭据，因此不提供网页下载；需要迁移时直接复制配置目录中的归档。
"""

from typing import Any

from fastapi import Depends, HTTPException

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.schemas.response import Response
from app.startup.composition import manga_backup as backup
from app.startup.composition.manga import submit

router = ResponseAPIRouter(prefix="/backups", dependencies=[Depends(get_current_active_superuser)])


@router.get("", summary="查询完整备份与恢复状态")
def list_backups() -> Response[dict[str, Any]]:
    """
    返回本地归档、待执行的恢复和最近一次恢复结果。

    :return: 设置页展示的数据
    """
    return Response(success=True, data=backup.overview())


@router.post("", summary="立即创建完整备份")
def create_backup() -> Response[dict[str, Any]]:
    """
    加入任务队列，按已保存的设置决定是否包含封面和上传 115。

    :return: 任务编号
    """
    return Response(success=True, message="已开始创建完整备份", data=submit("backup", {}))


@router.delete("/pending/restore", summary="取消尚未执行的恢复")
def cancel_restore() -> Response[dict[str, Any]]:
    """
    放弃已安排的恢复并还原系统设置。

    :return: 更新后的状态
    """
    backup.cancel_restore()
    return Response(success=True, message="已取消恢复", data=backup.overview())


@router.delete("/{name}", summary="删除本地完整备份")
def delete_backup(name: str) -> Response[dict[str, Any]]:
    """
    只删除本地归档。

    :param name: 归档文件名
    :return: 更新后的状态
    """
    try:
        backup.delete_archive(name)
    except backup.BackupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(success=True, message="备份已删除", data=backup.overview())


@router.post("/{name}/restore", summary="校验备份并安排在重启时恢复")
def restore_backup(name: str) -> Response[dict[str, Any]]:
    """
    仅校验和暂存，不在运行中替换数据；重启后生效。

    :param name: 归档文件名
    :return: 更新后的状态
    """
    try:
        backup.schedule_restore(name)
    except backup.BackupError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(success=True, message="备份校验通过，重启后恢复", data=backup.overview())
