"""仅向固定的公开漫画元数据端点发起请求。"""

from typing import Any
from uuid import UUID

from app.adapters.network.http import RequestUtils


def request_metadata(source: str, subject_id: str, payload: dict[str, Any]) -> tuple[int, Any, str]:
    """
    使用宿主网络客户端，不向第三方发送 Bangumi 凭据。

    :param source: 数据源名称。
    :param subject_id: 详情路径中的数字 ID 或 MangaDex UUID；搜索时为空。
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
    elif source == "mangaupdates":
        base = "https://api.mangaupdates.com/v1/series"
        if subject_id:
            response = client.request("GET", f"{base}/{int(subject_id)}", allow_redirects=False)
        else:
            response = client.request("POST", f"{base}/search", json=payload, allow_redirects=False)
    elif source == "kitsu":
        path = f"/{int(subject_id)}" if subject_id else ""
        response = client.request("GET", f"https://kitsu.app/api/edge/manga{path}", params=payload,
                                  headers={"Accept": "application/vnd.api+json"}, allow_redirects=False)
    else:
        raise ValueError("未知漫画数据源")
    if response is None:
        return 0, None, ""
    try:
        data = response.json()
    except ValueError:
        data = None
    return response.status_code, data, response.headers.get("Retry-After", "")
