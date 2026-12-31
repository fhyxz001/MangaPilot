"""
同人志书架管理。除按原作标签只读匹配本地 Bangumi 条目外，仅访问独立索引。
"""

from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies.auth import get_current_active_superuser
from app.api.endpoints.doujin import public_item
from app.api.response import ResponseAPIRouter
from app.db.adapters import doujin, doujin_groups
from app.db.models.manga import MangaSeries
from app.db.session import SessionFactory
from app.schemas.response import Response as Envelope

router = ResponseAPIRouter(dependencies=[Depends(get_current_active_superuser)])
Reader = Annotated[Any, Depends(get_current_active_superuser)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class Tag(BaseModel):
    """
    命名空间和值；来源和锁状态仅由后端确定。
    """

    namespace: Name = Field(pattern=r'^[^\s:"]{1,64}$', description='命名空间')
    value: Name = Field(description='标签原文')


class Update(BaseModel):
    """
    局部修改；遗漏的字段保持不变。
    """

    model_config = ConfigDict(extra='forbid')
    title: Name | None = Field(None, description='手动标题')
    tags: list[Tag] | None = Field(None, max_length=1000, description='完整标签列表')
    favorite: bool | None = Field(None, description='是否收藏')
    finished: bool | None = Field(None, description='是否已读')
    source_url: str | None = Field(None, pattern=r'^$|^https://(?:e-hentai\.org|exhentai\.org)/g/[0-9]+/[a-zA-Z0-9]+/?$',
                                   max_length=256, description='指定画廊来源')


class Shelf(BaseModel):
    """
    虚拟合集或动态分类。
    """

    id: int | None = Field(None, gt=0, description='修改的分类编号')
    name: Name = Field(description='显示名')
    ids: list[Annotated[int, Field(gt=0, le=9223372036854775807)]] | None = Field(
        None, max_length=10000, description='静态作品编号列表')
    q: str | None = Field(None, min_length=1, max_length=500, description='智能搜索条件')


class Rule(Tag):
    """
    标签改名、迁移或黑名单的预览与应用请求。
    """

    target: Tag | None = Field(None, description='目标标签；空表示加入黑名单')
    apply: bool = Field(False, description='确认应用到索引及以后录入的标签')


def _originals(tags: list[dict]) -> list[dict]:
    """
    仅使用本地已匹配的 Bangumi 名称及别名；主库暂时不可用不阻断独立书架。

    :param tags: 当前作品标签。
    """
    names = {tag['value'].casefold() for tag in tags if tag['namespace'] == 'parody'}
    if not names:
        return []
    result = []
    query = select(MangaSeries.title, MangaSeries.title_zh, MangaSeries.title_ja, MangaSeries.title_en,
                   MangaSeries.aliases, MangaSeries.metadata_id).where(
        or_(MangaSeries.metadata_source == 'bangumi', MangaSeries.metadata_source.is_(None)),
        MangaSeries.metadata_id.is_not(None))
    try:
        with SessionFactory() as session:
            for title, zh, ja, en, aliases, subject in session.execute(query):
                if not subject or not subject.isdecimal() or len(subject) > 15:
                    continue
                if any(str(name).casefold() in names for name in (title, zh, ja, en, *(aliases or [])) if name):
                    result.append({'id': int(subject), 'title': title, 'url': f'https://bgm.tv/subject/{subject}'})
    except SQLAlchemyError:
        return []
    return result


@router.get('/authors', summary='聚合同人志作者')
def authors(user: Reader, q: str = Query('', max_length=500)) -> Envelope[dict]:
    """
    按当前搜索条件列出作者及数量。

    :param user: 当前读者。
    :param q: 检索表达式。
    """
    return Envelope(success=True, data={'authors': doujin.authors(q, user.id)})


@router.get('/items/{item_id}', summary='查看作品元数据与关联原作')
def detail(item_id: int, user: Reader) -> Envelope[dict]:
    """
    返回标签、当前用户进度、收藏及关联原作。

    :param item_id: 作品编号。
    :param user: 当前读者。
    """
    row = doujin.detail(item_id, user.id)
    if not row:
        raise HTTPException(404, '同人志不存在')
    return Envelope(success=True, data={**public_item(row), 'originals': _originals(row['tags'])})


@router.post('/items/{item_id}', summary='更新同人志标题、标签、收藏或已读标记')
def update(item_id: int, payload: Update, user: Reader) -> Envelope[dict]:
    """
    更新后返回完整详情；不改写来源文件。

    :param item_id: 作品编号。
    :param payload: 变更字段。
    :param user: 当前读者。
    """
    try:
        doujin.edit(item_id, user.id, **payload.model_dump(exclude_none=True))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return detail(item_id, user)


@router.get('/groups', summary='列出虚拟合集和智能分类')
def groups(user: Reader) -> Envelope[dict]:
    """
    列出本人的合集及智能分类。

    :param user: 当前读者。
    """
    return Envelope(success=True, data=doujin_groups.groups(user.id))


@router.post('/groups', summary='新增或修改虚拟合集和智能分类')
def save_group(payload: Shelf, user: Reader) -> Envelope[dict]:
    """
    仅保存作品编号或筛选条件。

    :param payload: 合集或条件。
    :param user: 当前读者。
    """
    if (payload.q is None) == (payload.ids is None):
        raise HTTPException(422, '须指定作品或智能筛选，不能同时指定两者')
    try:
        doujin_groups.save(user.id, payload.id, payload.name, payload.ids, payload.q)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return groups(user)


@router.delete('/groups/{group_id}', summary='移除虚拟合集或智能分类')
def remove_group(group_id: int, user: Reader) -> Envelope[dict]:
    """
    仅取消分类，不影响作品文件。

    :param group_id: 分类编号。
    :param user: 当前读者。
    """
    try:
        doujin_groups.remove(user.id, group_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return groups(user)


@router.post('/rules', summary='预览或应用标签清洗规则')
def clean(payload: Rule) -> Envelope[dict]:
    """
    返回命中数和作品编号，不修改手工锁定字段。

    :param payload: 源和目标标签。
    """
    target = payload.target.model_dump() if payload.target else None
    if target and target['namespace'].lower() == payload.namespace.lower() and target['value'] == payload.value:
        raise HTTPException(422, '目标标签和原标签相同')
    return Envelope(success=True, data=doujin_groups.rule(payload.namespace.lower(), payload.value, target, payload.apply))
