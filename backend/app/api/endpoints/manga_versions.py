"""漫画版本分组、默认版本和自动分类接口。"""

from typing import Literal

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.db.session import SessionFactory
from app.schemas.response import Response
from app.startup.composition import manga_rules as service

router = ResponseAPIRouter(prefix="/versions", dependencies=[Depends(get_current_active_superuser)])


class Confirmation(BaseModel):
    """预览时的规则和预期变更摘要。"""

    rule: service.Rule = Field(description="待执行的规则")
    token: str = Field(pattern=r"^[a-f0-9]{64}$", description="预览返回的变更摘要")


@router.get("/list", summary="版本组、完整度与分类规则")
def overview(series_id: int | None = Query(None, gt=0)) -> Response[dict]:
    """指定系列时只展示其所属版本组。"""
    return Response(success=True, data=service.overview(series_id))


@router.get("/defaults", summary="分组成员到默认阅读版本的映射")
def defaults() -> Response[dict]:
    """未分组系列按原 ID 阅读。"""
    with SessionFactory() as db:
        return Response(success=True, data=service.version_defaults(db))


@router.get("/items/{series_id}", summary="可阅读版本目录")
def items(series_id: int) -> Response[list[dict]]:
    """按卷话列出目标版本的可读条目。"""
    return Response(success=True, data=service.reading_options(series_id))


@router.post("/groups", summary="保存版本分组及默认版")
def save_group(payload: service.VersionGroup) -> Response[dict]:
    """单系列归属唯一，不改变源文件。"""
    try:
        return Response(success=True, data=service.save(payload))
    except service.Conflict as error:
        raise HTTPException(409, str(error)) from error


@router.post("/rules", summary="保存分类规则")
def save_rule(payload: service.Rule) -> Response[dict]:
    """保存不触发执行，自动规则由任务入口触发。"""
    try:
        return Response(success=True, data=service.save(payload))
    except service.Conflict as error:
        raise HTTPException(409, str(error)) from error


@router.delete("/{kind}/{key}", summary="解散版本组或删除规则")
def remove(kind: Literal["groups", "rules"], key: str, revision: int) -> Response[dict]:
    """仅删除配置，保留系列、标签与漫画文件。"""
    try:
        service.remove(kind, key, revision)
        return Response(success=True, data={})
    except service.Conflict as error:
        raise HTTPException(409, str(error)) from error


@router.post("/preview", summary="预览全库规则变更")
def preview(payload: service.Rule) -> Response[dict]:
    """返回预计变更数、跳过的锁定数及前一百个示例。"""
    return Response(success=True, data=service.classify(payload))


@router.post("/apply", summary="执行已预览的分类规则")
def apply(payload: Confirmation) -> Response[dict]:
    """执行前重新检查规则及系列状态。"""
    try:
        return Response(success=True, data=service.classify(payload.rule, payload.token))
    except service.Conflict as error:
        raise HTTPException(409, str(error)) from error
