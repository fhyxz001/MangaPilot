"""漫画索引健康检查与需要人工确认的文件名识别。"""

import time
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import String, cast, func, or_, select, update

from app.adapters.external.manga_identify import (
    build_classification_rule,
    clean_scrape_query,
    identify_names,
    list_models,
    model_config,
    parse_filter_intent,
    review_health_items,
    suggest_rename_names,
)
from app.api.dependencies.auth import get_current_active_superuser
from app.api.response import ResponseAPIRouter
from app.application.manga.parser import format_number_label, parse_manga_path
from app.db.adapters.manga import duplicate_keys, recompute_duplicates
from app.db.models.manga import MangaHistory, MangaItem, MangaSeries
from app.db.session import SessionFactory
from app.runtime.settings import get_runtime_setting
from app.schemas.response import Response

router = ResponseAPIRouter(prefix='/health', dependencies=[Depends(get_current_active_superuser)])
_present = (MangaItem.removed_at.is_(None), MangaItem.missing.is_(False))


@router.get('/ai', summary='读取文件名识别模型的非敏感配置')
def ai_settings() -> Response[dict]:
    """
    只返回服务地址、模型和密钥配置状态，不回传密钥。
    """
    return Response(success=True, data={
        'base_url': get_runtime_setting('LLM_BASE_URL', '') or '',
        'model': get_runtime_setting('LLM_MODEL', '') or '',
        'has_key': bool(str(get_runtime_setting('LLM_API_KEY', '') or '').strip()),
    })


class ModelListQuery(BaseModel):
    """拉取模型列表时允许使用当前表单地址，未填密钥时仅在同地址下复用已保存密钥。"""

    base_url: str | None = Field(None, max_length=512, description='OpenAI 兼容服务 Base URL')
    api_key: str | None = Field(None, max_length=512, description='临时使用的 API Key')


@router.post('/ai/models', summary='拉取 OpenAI 兼容服务支持的模型列表')
def ai_models(payload: ModelListQuery | None = None) -> Response[list[str]]:
    """
    通过 `/models` 接口获取可用模型 ID 列表，不回传也不记录 API 密钥。
    """
    try:
        items = list_models(
            base_url=payload.base_url if payload else None,
            api_key=payload.api_key if payload else None,
        )
    except (ValueError, OSError) as exc:
        return Response(success=False, message=str(exc) or '拉取模型列表失败，请检查地址、密钥和网络。')
    return Response(success=True, data=items)


class AIPromptRequest(BaseModel):
    """自然语言 AI 辅助请求，仅包含文本描述。"""

    prompt: str = Field(min_length=1, max_length=300, description='自然语言描述或书名')


class AIReviewRequest(BaseModel):
    """健康检查本页 AI 核对请求，仅发送条目名称。"""

    issue: str = Field(min_length=1, max_length=32, description='检查项标识')
    titles: list[str] = Field(min_length=1, max_length=30, description='当前页的条目或系列名称')


class AILocalRenameItem(BaseModel):
    """本地重命名 AI 建议的单项输入。"""

    id: int
    name: str = Field(min_length=1, max_length=300)
    type: Literal['file', 'dir'] = 'file'


class AILocalRenameRequest(BaseModel):
    """本地重命名 AI 建议请求。"""

    items: list[AILocalRenameItem] = Field(min_length=1, max_length=30)
    instruction: str = Field(default='', max_length=200)


@router.post('/ai/query-clean', summary='用 AI 清洗书名以提升刮削命中率')
def ai_query_clean(payload: AIPromptRequest) -> Response[dict]:
    """提取适合元数据刮削源搜索的主标题与别名。"""
    try:
        return Response(success=True, data=clean_scrape_query(payload.prompt))
    except (ValueError, OSError) as exc:
        return Response(success=False, message=str(exc) or 'AI 清洗失败')


@router.post('/ai/filter', summary='将自然语言需求转换为智能书架筛选条件')
def ai_filter(payload: AIPromptRequest) -> Response[dict]:
    """仅返回白名单内的安全筛选字段。"""
    try:
        return Response(success=True, data=parse_filter_intent(payload.prompt))
    except (ValueError, OSError) as exc:
        return Response(success=False, message=str(exc) or 'AI 解析筛选条件失败')


@router.post('/ai/rule', summary='将自然语言描述转换为分类规则草稿')
def ai_rule(payload: AIPromptRequest) -> Response[dict]:
    """生成可供用户预览和编辑的分类规则 JSON。"""
    try:
        return Response(success=True, data=build_classification_rule(payload.prompt))
    except (ValueError, OSError) as exc:
        return Response(success=False, message=str(exc) or 'AI 生成规则失败')


@router.post('/ai/review', summary='用 AI 核对健康检查当前页条目')
def ai_review(payload: AIReviewRequest) -> Response[dict]:
    """返回针对疑似重复/缺编号/未归属条目的简明中文处理建议。"""
    try:
        return Response(success=True, data={'summary': review_health_items(payload.issue, payload.titles)})
    except (ValueError, OSError) as exc:
        return Response(success=False, message=str(exc) or 'AI 核对失败')


@router.post('/ai/local-rename', summary='为本地书库批量重命名生成 AI 命名建议')
def ai_local_rename(payload: AILocalRenameRequest) -> Response[list[dict]]:
    """仅返回清洗后的建议名，不直接修改磁盘文件。"""
    from app.application.manga.u115_rename import sanitize_ai_name

    try:
        suggestions = suggest_rename_names(
            [{'type': item.type, 'name': item.name} for item in payload.items],
            instruction=payload.instruction,
        )
        rows = [
            {
                'id': item.id,
                'before': item.name,
                'after': sanitize_ai_name(item.name, suggestions.get(idx, ''), item.type == 'dir'),
            }
            for idx, item in enumerate(payload.items)
        ]
        return Response(success=True, data=rows)
    except (ValueError, OSError) as exc:
        return Response(success=False, message=str(exc) or 'AI 生成重命名建议失败')


@router.post('/ai/test', summary='使用虚构文件名测试已保存的漫画识别配置')
def test_ai_connection() -> Response[None]:
    """
    使用固定样例验证请求和结构化输出，禁止客户端传入测试地址和真实书库数据。
    """
    try:
        rows = identify_names(['星海 第02卷.cbz'])
    except (ValueError, OSError):
        return Response(success=False, message='识别请求失败，请检查地址、模型名、密钥和网络。')
    if not any(isinstance(row, dict) and row.get('index') == 0 and row.get('title') for row in rows):
        return Response(success=False, message='模型未返回符合要求的识别结果。')
    return Response(success=True, message='模型识别测试通过')


def _issues() -> dict:
    """分开计算系列与条目指标，避免多卷作品重复记入系列数量。"""
    return {
        'cover': (MangaSeries, func.coalesce(MangaSeries.cover_path, '') == ''),
        'author': (MangaSeries, func.coalesce(cast(MangaSeries.authors, String), '[]').in_(['[]', 'null'])),
        'metadata': (MangaSeries, func.coalesce(MangaSeries.metadata_id, '') == ''),
        'empty': (MangaSeries, ~select(1).where(MangaItem.series_id == MangaSeries.id, *_present).exists()),
        'corrupt': (MangaItem, MangaItem.is_corrupt.is_(True)),
        'duplicate': (MangaItem, MangaItem.is_duplicate.is_(True)),
        'missing': (MangaItem, or_(MangaItem.missing.is_(True), MangaItem.availability.in_(['pending_verify', 'unreachable']))),
        'unbound': (MangaItem, MangaItem.series_id.is_(None)),
        'number': (MangaItem, MangaItem.volume_no.is_(None) & MangaItem.chapter_no.is_(None) & (MangaItem.kind != 'oneshot')),
    }


@router.get('', summary='漫画库健康检查与问题清单')
def health(issue: str = 'cover', page: int = Query(1, ge=1)) -> Response[dict]:
    """只查询数据库，不执行磁盘写入、递归扫描或联网请求。"""
    checks = _issues()
    if issue not in checks:
        raise HTTPException(400, '未知检查项')
    counts = {}
    with SessionFactory() as db:
        for table in (MangaSeries, MangaItem):
            columns = [func.count(table.id).label('series' if table is MangaSeries else 'items')]
            for key, (owner, condition) in checks.items():
                if owner is table:
                    columns.append(func.count(table.id).filter(condition).label(key))
            stmt = select(*columns).select_from(table)
            if table is MangaItem:
                stmt = stmt.where(MangaItem.removed_at.is_(None))
            counts.update(dict(db.execute(stmt).mappings().one()))
        owner, condition = checks[issue]
        if owner is MangaSeries:
            stmt = select(owner.id, owner.title, owner.id.label('series_id')).where(condition)
        else:
            stmt = select(owner.id, owner.file_name.label('title'), owner.series_id).where(condition, owner.removed_at.is_(None))
        rows = db.execute(stmt.order_by(owner.id).offset((page - 1) * 20).limit(20)).mappings()
        return Response(success=True, data={'counts': counts, 'rows': [dict(row) for row in rows]})


class Suggestion(BaseModel):
    """可编辑建议仅接受书目字段，禁止模型输出路径、权限或操作参数。"""

    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False)
    title: str = Field(min_length=1, max_length=512, description='系列名称')
    author: str | None = Field(None, max_length=256, description='作者')
    translator: str | None = Field(None, max_length=256, description='汉化组')
    year: int | None = Field(None, ge=1000, le=2200, description='出版年份')
    volume: float | None = Field(None, ge=0, le=1000000, description='卷号')
    chapter: float | None = Field(None, ge=0, le=1000000, description='话号')


class Identify(BaseModel):
    """识别请求只允许选择本地条目，未确认时仅使用本地解析。"""

    ids: list[int] = Field(min_length=1, max_length=12, description='条目编号')
    engine: Literal['local', 'ai'] = Field('local', description='解析方式')
    confirmed_names: list[str] = Field(default_factory=list, max_length=12, description='确认发送的文件名')


class Assignment(Suggestion):
    """按预览版本修改一个条目的归属及卷号，不改动磁盘。"""

    item_id: int = Field(gt=0, description='条目编号')
    updated_at: float = Field(description='预览时的条目版本')
    target: int | None = Field(None, gt=0, description='已有系列 ID，留空时新建系列')


@router.get('/candidates', summary='筛选待识别漫画')
def candidates(q: str = '', series: str = '', pending: bool = True, page: int = Query(1, ge=1)) -> Response[dict]:
    """分页展示文件名、原系列和模型可用性，不返回文件路径及 API 密钥。"""
    stmt = select(MangaItem.id, MangaItem.file_name, MangaItem.series_id, MangaSeries.title).outerjoin(
        MangaSeries, MangaSeries.id == MangaItem.series_id).where(*_present)
    if pending:
        stmt = stmt.where(or_(MangaItem.series_id.is_(None), MangaItem.review_reason.is_not(None),
                              MangaItem.volume_no.is_(None) & MangaItem.chapter_no.is_(None)))
    if q.strip():
        stmt = stmt.where(MangaItem.file_name.icontains(q.strip(), autoescape=True))
    if series:
        ids = series.split(',')
        if len(ids) > 500 or any(not v.isdecimal() or len(v) > 15 for v in ids):
            raise HTTPException(400, '系列范围无效')
        stmt = stmt.where(MangaItem.series_id.in_([int(v) for v in ids]))
    try:
        endpoint, model, _ = model_config()
        provider = f'{model} · {urlsplit(endpoint).hostname}'
    except ValueError:
        provider = ''
    with SessionFactory() as db:
        total = db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = db.execute(stmt.order_by(MangaItem.id.desc()).offset((page - 1) * 12).limit(12)).mappings()
        return Response(success=True, data={'rows': [dict(row) for row in rows], 'total': total, 'provider': provider})


@router.post('/identify', summary='生成本地或 AI 识别建议')
def identify(payload: Identify) -> Response[list[dict]]:
    """远程识别仅使用已经确认的文件名，出现无效行时对该行回退本地规则。"""
    with SessionFactory() as db:
        rows = {r.id: r for r in db.execute(select(MangaItem.id, MangaItem.file_name, MangaItem.updated_at,
                    MangaItem.series_id, MangaItem.volume_no, MangaItem.chapter_no, MangaItem.translator)
                    .where(*_present, MangaItem.id.in_(payload.ids)))}
    if len(rows) != len(payload.ids):
        raise HTTPException(409, '选择已变化，请刷新列表')
    names = [rows[i].file_name for i in payload.ids]
    suggestions = {}
    if payload.engine == 'ai':
        if names != payload.confirmed_names or any('/' in name or '\\' in name for name in names):
            raise HTTPException(409, '文件名已变化，请重新确认')
        try:
            for record in identify_names(names):
                if isinstance(record, dict) and type(record.get('index')) is int:
                    try:
                        suggestions[record['index']] = Suggestion.model_validate(record)
                    except ValidationError:
                        continue
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    result = []
    with SessionFactory() as db:
        for index, item_id in enumerate(payload.ids):
            row = rows[item_id]
            parsed = parse_manga_path(Path(row.file_name))
            hint = suggestions.get(index)
            fields = hint.model_dump() if hint else {
                'title': parsed.series_title or row.file_name, 'author': parsed.author_hint,
                'year': parsed.year_hint, 'volume': parsed.volume_no, 'chapter': parsed.chapter_no,
                'translator': next((t for t in parsed.tags_hint if '汉化' in t or '漢化' in t), None),
            }
            for field, previous in [('volume', row.volume_no), ('chapter', row.chapter_no), ('translator', row.translator)]:
                if fields.get(field) is None:
                    fields[field] = previous
            matches = db.execute(select(MangaSeries.id, MangaSeries.title).where(or_(
                MangaSeries.id == row.series_id, MangaSeries.title == fields['title'],
                MangaSeries.title_zh == fields['title'], MangaSeries.title_ja == fields['title'],
            )).order_by(MangaSeries.id)).mappings().all()
            result.append({**fields, 'item_id': item_id, 'file_name': row.file_name, 'updated_at': row.updated_at,
                           'target': row.series_id or (matches[0]['id'] if len(matches) == 1 else None),
                           'matches': [dict(m) for m in matches], 'ai': bool(hint)})
    return Response(success=True, data=result)


@router.post('/assign', summary='确认识别结果并更新索引')
def assign(payload: Assignment) -> Response[dict]:
    """已有系列保留原元数据；新系列按明确选择创建。写入前重新核对条目版本。"""
    with SessionFactory() as db:
        now = time.time()
        guard = db.execute(update(MangaItem).where(MangaItem.id == payload.item_id, *_present,
                           MangaItem.updated_at == payload.updated_at).values(updated_at=now))
        if not guard.rowcount:
            raise HTTPException(409, '文件索引已变化，请重新识别')
        row = db.get(MangaItem, payload.item_id)
        if payload.target:
            target = db.get(MangaSeries, payload.target)
            if not target:
                raise HTTPException(409, '目标系列已删除')
        else:
            target = MangaSeries(title=payload.title, authors=[payload.author] if payload.author else [],
                                 year=payload.year, cover_path=row.cover_path, metadata_source='manual')
            db.add(target)
            db.flush()
        db.add(MangaHistory(series_id=target.id, action='确认文件名识别', snapshot={
            'item_id': row.id, 'series_id': row.series_id, 'volume': row.volume_no, 'chapter': row.chapter_no,
            'translator': row.translator,
        }))
        previous = duplicate_keys(row)
        row.series_id, row.manual_binding, row.review_reason = target.id, True, None
        row.volume_no, row.chapter_no, row.translator = payload.volume, payload.chapter, payload.translator
        row.kind = 'chapter' if payload.chapter is not None else 'volume' if payload.volume is not None else 'unknown'
        row.number_label = format_number_label(row.kind, row.volume_no, row.chapter_no) or None
        target.updated_at = now
        recompute_duplicates(db, {previous, duplicate_keys(row)})
        sid = target.id
        db.commit()
        return Response(success=True, data={'series_id': sid}, message='已更新索引，未移动文件')
