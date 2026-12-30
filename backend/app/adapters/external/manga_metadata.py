"""仅向固定的 AniList 和 MangaDex 公共元数据端点发起请求。"""

from typing import Any
from uuid import UUID

from app.adapters.network.http import RequestUtils


def request_metadata(source: str, subject_id: str, payload: dict[str, Any]) -> tuple[int, Any, str]:
    """
    使用宿主网络客户端，不向第三方发送 Bangumi 凭据。

    :param source: 数据源名称。
    :param subject_id: MangaDex 详情路径中的 UUID；搜索时为空。
    :param payload: 查询参数或 GraphQL 请求体。
    :return: HTTP 状态码、解码后的响应和重试等待秒数。
    """
    client = RequestUtils(ua="MangaPilot/1.0 (https://github.com/fhyxz001/MangaPilot)", timeout=7,
                          verify=True, accept_type="application/json", content_type="application/json")
    if source == "anilist":
        response = client.request("POST", "https://graphql.anilist.co", json=payload, allow_redirects=False)
    elif source == "mangadex":
        path = f"/{UUID(subject_id)}" if subject_id else ""
        response = client.request("GET", f"https://api.mangadex.org/manga{path}", params=payload, allow_redirects=False)
    else:
        raise ValueError("未知漫画数据源")
    if response is None:
        return 0, None, ""
    try:
        data = response.json()
    except ValueError:
        data = None
    return response.status_code, data, response.headers.get("Retry-After", "")
