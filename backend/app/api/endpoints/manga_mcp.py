"""漫画书库专用、无状态的 MCP Streamable HTTP 与内网管理端点。"""

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from ipaddress import IPv6Address, ip_address, ip_network
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.dependencies.auth import get_current_active_superuser
from app.api.dependencies.mcpkey import MCP_KEY_CACHE_HEADERS, get_mcp_key_service, mcp_key_http_error
from app.api.endpoints.manga_mcp_tools import TOOLS
from app.application.security.admin import DEFAULT_ADMIN
from app.application.security.mcpaudit import McpAuditEntry, McpAuditStore
from app.application.security.mcpkey import (
    LOCAL_MCP_OWNER,
    McpKeyAccessError,
    McpKeyAuthService,
    McpKeyGrant,
    McpKeyRateLimiter,
)
from app.db.oper.systemconfig import SystemConfigOper
from app.schemas.response import Response as Envelope
from app.schemas.types import SystemConfigKey

router = APIRouter()
audit = McpAuditStore()
limiter = McpKeyRateLimiter()
_NETWORKS = tuple(map(ip_network, ('127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16',
                                  '::1/128', 'fc00::/7')))
_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')
_SWITCH = SystemConfigKey.MangaMcpEnabled


def _private(address: str) -> bool:
    """
    仅信任回环、RFC1918 与 IPv6 ULA，拒绝保留地址、空值和非 IP 文本。
    """
    try:
        parsed = ip_address(address.strip())
    except ValueError:
        return False
    if isinstance(parsed, IPv6Address) and parsed.ipv4_mapped:
        parsed = parsed.ipv4_mapped
    return any(parsed in network for network in _NETWORKS)


def _check_source(request: Request) -> None:
    """
    直连地址及整条代理链均须为内网；浏览器只接受严格同源请求。
    """
    headers = request.headers
    if not request.client or not _private(request.client.host) or 'forwarded' in headers:
        raise HTTPException(403, '仅限内网接入')
    for header in ('x-forwarded-for', 'x-real-ip'):
        for chain in headers.getlist(header):
            if not all(_private(item) for item in chain.split(',')):
                raise HTTPException(403, '仅限内网接入')
    if headers.get('sec-fetch-site') not in {None, 'none', 'same-origin'}:
        raise HTTPException(403, '不允许跨站访问')
    if 'origin' in headers:
        expected = f"{request.url.scheme}://{headers.get('host', '')}"
        if headers.getlist('origin') != [expected]:
            raise HTTPException(403, '不允许跨站访问')


def _management(request: Request, response: Response) -> None:
    """
    管理请求不使用 MCP 密钥；强制专用请求头以防跨站表单写入，禁止缓存明文。
    """
    _check_source(request)
    if 'authorization' in request.headers or request.headers.get('x-mangapilot-settings') != '1':
        raise HTTPException(403, '请从内网设置页操作')
    response.headers.update(MCP_KEY_CACHE_HEADERS)


management = APIRouter(dependencies=[Depends(_management), Depends(get_current_active_superuser)])


class Switch(BaseModel, extra='forbid', strict=True):
    """
    漫画 MCP 接入开关。
    """

    enabled: bool = Field(description='仅在受信任的内网开启')


class Token(BaseModel, extra='forbid', strict=True, str_strip_whitespace=True):
    """
    新令牌默认仅能查询。
    """

    name: str = Field(min_length=1, max_length=64, description='客户端名称')
    read_only: bool = Field(default=True, description='只读模式')


@management.get('/settings', summary='查看 MCP 开关和脱敏令牌列表')
def settings(service: McpKeyAuthService = Depends(get_mcp_key_service)) -> Envelope[dict]:
    """
    不返回摘要或可用于认证的明文。
    """
    keys = service.list_user_keys(DEFAULT_ADMIN.id, LOCAL_MCP_OWNER)
    return Envelope(success=True, data={'enabled': SystemConfigOper().get(_SWITCH) is True,
                                       'tokens': [k.model_dump(mode='json') for k in keys]})


@management.put('/settings', summary='启用或停用内网 MCP')
def configure(payload: Switch) -> Envelope[dict]:
    """
    配置独立于普通书架设置，保留已签发的令牌以供再次开启。
    """
    SystemConfigOper().set(_SWITCH, payload.enabled)
    return Envelope(success=True, data=payload.model_dump())


@management.post('/tokens', summary='签发 MCP 令牌，仅返回一次明文')
def create_token(payload: Token, service: McpKeyAuthService = Depends(get_mcp_key_service)) -> Envelope[dict]:
    """
    复用现有随机密钥生成与限额策略。
    """
    try:
        key = service.create_key(DEFAULT_ADMIN.id, LOCAL_MCP_OWNER, **payload.model_dump())
    except McpKeyAccessError as exc:
        mcp_key_http_error(exc)
    return Envelope(success=True, data=key.model_dump(mode='json'))


@management.delete('/tokens/{key_id}', summary='立即吊销一把 MCP 令牌')
def revoke(key_id: UUID, service: McpKeyAuthService = Depends(get_mcp_key_service)) -> Envelope[dict]:
    """
    吊销后下一条协议消息即无法认证。
    """
    try:
        service.revoke_key(DEFAULT_ADMIN.id, LOCAL_MCP_OWNER, key_id)
    except McpKeyAccessError as exc:
        mcp_key_http_error(exc)
    return Envelope(success=True, data={})


@management.get('/audit', summary='查看最近 100 条 MCP 调用')
def recent_audit() -> Envelope[list[dict]]:
    """
    只读取漫画工具网关写入的脱敏事件。
    """
    entries, _ = audit.query(operation_id='manga', limit=100)
    return Envelope(success=True, data=[{key: getattr(row, key) for key in (
        'timestamp', 'key_id', 'tool_name', 'input_summary', 'outcome', 'duration_ms')} for row in entries])


router.include_router(management)


@dataclass
class Invocation:
    """
    仅保存服务器生成的审计字段，不记录请求正文、查询值、凭据或客户端标签。
    """

    started: float
    grant: McpKeyGrant | None = None
    name: str = 'request'
    outcome: str = 'failed'
    summary: str = ''

    def record(self) -> None:
        """
        统一写入有界 JSONL 存储，包括拒绝访问与协议错误。
        """
        key = self.grant.record if self.grant else None
        write = self.name in TOOLS and TOOLS[self.name][3]
        audit.append(McpAuditEntry(
            timestamp=datetime.now(timezone.utc).isoformat(), invocation_id=uuid4().hex,
            auth_mode='user_key', key_id=key.key_id if key else None, key_name=None, token_label=None,
            user_id=key.user_id if key else None, username=None, session_id='manga:stateless',
            mcp_session_id=None, client_id=None, client_name=None, client_version=None, client_ip=None,
            user_agent=None, transport='jsonrpc', tool_name=self.name, operation_id='manga',
            effect='write' if write else 'read', is_write=write, read_only=key.read_only if key else True,
            outcome=self.outcome, duration_ms=int((time.monotonic() - self.started) * 1000), input_summary=self.summary,
        ))


def _authenticate(request: Request, service: McpKeyAuthService, call: Invocation) -> None:
    """
    每条消息实时检查开关、来源、密钥有效性和独立限流；不接受查询参数。
    """
    if SystemConfigOper().get(_SWITCH) is not True:
        raise HTTPException(404, 'MCP 未启用')
    _check_source(request)
    headers = request.headers.getlist('authorization')
    if request.query_params or len(headers) != 1 or not headers[0].lower().startswith('bearer '):
        raise HTTPException(401, '需要 Bearer 令牌', headers={'WWW-Authenticate': 'Bearer'})
    try:
        call.grant = service.authenticate(headers[0][7:])
    except McpKeyAccessError as exc:
        mcp_key_http_error(exc)
    wait = limiter.check(call.grant.record.key_id)
    if wait:
        raise HTTPException(429, '调用过于频繁', headers={'Retry-After': str(wait)})
    if request.headers.get('mcp-protocol-version', _VERSIONS[0]) not in _VERSIONS:
        raise HTTPException(400, '不支持的 MCP 版本')


def _error(rpc_id: int | str | None, code: int, message: str) -> JSONResponse:
    """
    使用原始 JSON-RPC 响应，不套用网页 REST 包装。
    """
    return JSONResponse({'jsonrpc': '2.0', 'id': rpc_id, 'error': {'code': code, 'message': message}},
                        headers=MCP_KEY_CACHE_HEADERS)


def _dispatch(message: dict, call: Invocation, tasks: BackgroundTasks) -> Response:
    """
    无状态 RPC：仅处理协商、发现、工具调用、心跳与通知；通知禁止执行工具。
    """
    if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not call.grant:
        return _error(None, -32600, '无效请求')
    method, params, rpc_id = message.get('method'), message.get('params', {}), message.get('id')
    if not isinstance(method, str) or not isinstance(params, dict):
        return _error(None, -32600, '无效请求')
    if 'id' not in message and method.startswith('notifications/'):
        call.name, call.outcome = 'notification', 'accepted'
        return Response(status_code=202, headers=MCP_KEY_CACHE_HEADERS)
    if type(rpc_id) not in (int, str):
        return _error(None, -32600, '缺少请求编号')
    read_only = call.grant.record.read_only
    if method not in {'initialize', 'ping', 'tools/list', 'tools/call'}:
        return _error(rpc_id, -32601, '不支持的方法')
    call.name = method
    result = {}
    if method == 'initialize':
        version = params.get('protocolVersion')
        result = {'protocolVersion': version if version in _VERSIONS else _VERSIONS[0],
                  'capabilities': {'tools': {'listChanged': False}},
                  'serverInfo': {'name': 'MangaPilot', 'version': '1.0'}}
    elif method == 'tools/list':
        result = {'tools': [{'name': name, 'description': description, 'inputSchema': schema.model_json_schema(),
                             'annotations': {'readOnlyHint': not write}}
                            for name, (description, schema, _, write) in TOOLS.items() if not write or not read_only]}
    elif method == 'tools/call':
        name = params.get('name')
        if not isinstance(name, str) or name not in TOOLS:
            return _error(rpc_id, -32602, '未知工具')
        call.name = name
        _, schema, invoke, write = TOOLS[name]
        if write and read_only:
            call.outcome = 'denied_read_only'
            return _error(rpc_id, -32003, '只读令牌不能调用写工具')
        try:
            args = schema.model_validate(params.get('arguments', {}))
        except ValidationError:
            return _error(rpc_id, -32602, '请按工具参数定义提交')
        call.summary = ', '.join(f'{k}={v}' if k != 'query' else f'关键词长度={len(v)}'
                                 for k, v in args.model_dump().items())
        try:
            data = invoke(args, tasks)
            result = {'structuredContent': data, 'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}],
                      'isError': False}
        except Exception:
            # 异常可能含磁盘路径或第三方请求参数，禁止把原始消息发给客户端或写入审计。
            result = {'isError': True, 'content': [{'type': 'text', 'text': '执行失败，请核对编号、任务状态和本地配置'}]}
    call.outcome = 'failed' if result.get('isError') else 'executed'
    return JSONResponse({'jsonrpc': '2.0', 'id': rpc_id, 'result': result}, headers=MCP_KEY_CACHE_HEADERS)


@router.post('', response_model=None, summary='漫画 MCP Streamable HTTP（无状态 JSON 响应）')
async def transport(request: Request, tasks: BackgroundTasks,
                    service: McpKeyAuthService = Depends(get_mcp_key_service)) -> Response:
    """
    认证后限量读取单条请求，数据库、工具和审计文件均在线程池处理。无服务端事件流，GET 返回 405。
    """
    call = Invocation(time.monotonic())
    try:
        await run_in_threadpool(_authenticate, request, service, call)
        if request.headers.get('content-type', '').partition(';')[0].strip().lower() != 'application/json':
            raise HTTPException(415, '仅支持 JSON 请求')
        body = bytearray()
        async for block in request.stream():
            if len(body) + len(block) > 65536:
                raise HTTPException(413, '请求过大')
            body.extend(block)
        try:
            message = json.loads(body)
        except (ValueError, RecursionError):
            return _error(None, -32700, '无效 JSON')
        return await run_in_threadpool(_dispatch, message, call, tasks)
    except HTTPException as exc:
        call.outcome = f'http_{exc.status_code}'
        raise
    finally:
        await run_in_threadpool(call.record)
