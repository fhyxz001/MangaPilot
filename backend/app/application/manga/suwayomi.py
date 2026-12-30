"""
Suwayomi-Server GraphQL API 客户端与配置管理。

能力：
- 配置与连通性探测（支持无鉴权 / Basic Auth / Bearer Token）
- 扩展源列表与在线漫画检索（SEARCH / POPULAR / LATEST）
- 书架追更（加入/移出书架、按分类列出、触发书架更新）
- 章节详情、在线阅读页列表与阅读进度/已读状态同步
- 下载队列查询、章节加入下载与启动/停止/清空控制
- 图片代理（封面与章节页严格限制在已配置的 Suwayomi 同源地址）
"""

from __future__ import annotations

import ipaddress
from typing import Any, Literal, Optional
from urllib.parse import quote, urljoin, urlparse

import httpx
from pydantic import BaseModel, Field

from app.db.oper.systemconfig import SystemConfigOper
from app.runtime.settings import get_runtime_setting
from app.schemas.types import SystemConfigKey

SUWAYOMI_SETTINGS_KEY = SystemConfigKey.SuwayomiSettings
_IMAGE_PROXY_PATH = "/api/v1/manga/suwayomi/image"
_USER_AGENT = "MangaPilot/1.0 (https://github.com/fhyxz001/MangaPilot)"
_MAX_REDIRECTS = 3
# 本机与 Docker 宿主机别名按直连处理，避免代理访问调用方的网络命名空间。
_LOCAL_HOSTNAMES = frozenset({"localhost", "host.docker.internal"})


class SuwayomiError(RuntimeError):
    """Suwayomi 接口调用或响应异常。"""


class SuwayomiConfigError(SuwayomiError):
    """Suwayomi 未启用或配置不完整。"""


class SuwayomiAuthError(SuwayomiError):
    """Suwayomi 鉴权失败。"""


class SuwayomiNotFound(SuwayomiError):
    """Suwayomi 条目或章节不存在。"""


class SuwayomiSettings(BaseModel):
    """Suwayomi-Server 对接配置。"""

    enabled: bool = Field(default=False, description="是否启用 Suwayomi-Server 对接")
    base_url: str = Field(default="", description="Suwayomi-Server 地址，如 http://127.0.0.1:4567")
    auth_mode: Literal["none", "basic", "bearer"] = Field(default="none", description="鉴权方式")
    username: str = Field(default="", description="Basic Auth 用户名")
    password: str = Field(default="", description="Basic Auth 密码")
    token: str = Field(default="", description="Bearer Token")
    timeout: float = Field(default=15.0, ge=2.0, le=120.0, description="请求超时秒数")

    def to_public_dict(self) -> dict[str, Any]:
        """返回给前端的脱敏配置视图。"""
        return {
            "enabled": self.enabled,
            "base_url": self.base_url,
            "auth_mode": self.auth_mode,
            "username": self.username,
            "password_configured": bool(self.password),
            "token_configured": bool(self.token),
            "timeout": self.timeout,
        }


def normalize_suwayomi_url(raw: str) -> str:
    """规范化 Suwayomi 地址；缺少协议头时默认补全 http://。"""
    text = str(raw or "").strip().rstrip("/")
    if not text:
        return ""
    if not text.startswith(("http://", "https://")):
        text = f"http://{text}"
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SuwayomiConfigError(f"无效的 Suwayomi 地址：{raw}")
    return text


def load_suwayomi_settings() -> SuwayomiSettings:
    """从 SystemConfig 读取 Suwayomi 配置。"""
    try:
        raw = SystemConfigOper().get(SUWAYOMI_SETTINGS_KEY)
        if isinstance(raw, dict):
            return SuwayomiSettings.model_validate(raw)
    except Exception:
        pass
    return SuwayomiSettings()


def save_suwayomi_settings(
    payload: dict[str, Any],
    *,
    preserve_secrets: bool = True,
) -> SuwayomiSettings:
    """校验并保存 Suwayomi 配置；前端留空密码/Token 时可保留原值。"""
    existing = load_suwayomi_settings()
    data = dict(payload)
    if "base_url" in data:
        data["base_url"] = normalize_suwayomi_url(str(data.get("base_url") or ""))
    if preserve_secrets:
        if not str(data.get("password") or "").strip():
            data["password"] = existing.password
        if not str(data.get("token") or "").strip():
            data["token"] = existing.token
    model = SuwayomiSettings.model_validate(data)
    SystemConfigOper().set(SUWAYOMI_SETTINGS_KEY, model.model_dump())
    return model


def _resolve_proxy() -> Optional[str]:
    try:
        proxy = str(get_runtime_setting("PROXY_HOST", "") or "").strip()
        return proxy or None
    except Exception:
        return None


def _is_local_target(url: str) -> bool:
    """
    判断 Suwayomi 地址是否应绕过代理。

    :param url: 已规范化的 Suwayomi 服务地址
    :return: loopback、私网、链路本地或 Docker 宿主机地址返回 True
    """
    hostname = (urlparse(url).hostname or "").strip().lower().rstrip(".")
    if not hostname:
        return False
    if hostname in _LOCAL_HOSTNAMES or hostname.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local or address.is_unspecified


def _proxy_image_url(path: Any) -> Optional[str]:
    text = str(path or "").strip()
    if not text:
        return None
    return f"{_IMAGE_PROXY_PATH}?path={quote(text, safe='')}"


def _format_manga(node: dict[str, Any]) -> dict[str, Any]:
    """将 Suwayomi GraphQL Manga 节点归一化为统一前端结构。"""
    source = node.get("source") if isinstance(node.get("source"), dict) else None
    chapters = node.get("chapters") if isinstance(node.get("chapters"), dict) else {}
    return {
        "id": node.get("id"),
        "title": str(node.get("title") or "").strip(),
        "artist": node.get("artist") or None,
        "author": node.get("author") or None,
        "description": node.get("description") or "",
        "genre": list(node.get("genre") or []),
        "status": str(node.get("status") or "UNKNOWN").lower(),
        "in_library": bool(node.get("inLibrary")),
        "source_id": str(node.get("sourceId") or (source or {}).get("id") or ""),
        "source_name": (source or {}).get("name") or None,
        "source_lang": (source or {}).get("lang") or None,
        "thumbnail_url": _proxy_image_url(node.get("thumbnailUrl")),
        "raw_thumbnail_url": node.get("thumbnailUrl") or None,
        "real_url": node.get("realUrl") or None,
        "unread_count": int(node.get("unreadCount") or 0),
        "download_count": int(node.get("downloadCount") or 0),
        "chapter_count": int(chapters.get("totalCount") or 0),
    }


def _format_chapter(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node.get("id"),
        "manga_id": node.get("mangaId"),
        "name": str(node.get("name") or "").strip(),
        "chapter_number": node.get("chapterNumber"),
        "scanlator": node.get("scanlator") or None,
        "upload_date": node.get("uploadDate"),
        "page_count": int(node.get("pageCount") or 0),
        "is_read": bool(node.get("isRead")),
        "is_bookmarked": bool(node.get("isBookmarked")),
        "is_downloaded": bool(node.get("isDownloaded")),
        "last_page_read": int(node.get("lastPageRead") or 0),
        "real_url": node.get("realUrl") or None,
    }


_ABOUT_QUERY = """
query AboutServer {
  aboutServer {
    name
    version
    revision
    buildType
  }
}
"""

_SOURCES_QUERY = """
query Sources {
  sources {
    nodes {
      id
      name
      lang
      iconUrl
      isNsfw
      supportsLatest
    }
  }
}
"""

_FETCH_SOURCE_MANGA_MUTATION = """
mutation FetchSourceManga($input: FetchSourceMangaInput!) {
  fetchSourceManga(input: $input) {
    hasNextPage
    mangas {
      id
      title
      thumbnailUrl
      inLibrary
      sourceId
      status
      author
      artist
      unreadCount
      downloadCount
    }
  }
}
"""

_LIBRARY_QUERY = """
query Library($condition: MangaConditionInput) {
  categories {
    nodes {
      id
      name
      order
      default
    }
  }
  mangas(condition: $condition) {
    nodes {
      id
      title
      thumbnailUrl
      inLibrary
      sourceId
      status
      author
      artist
      unreadCount
      downloadCount
      source {
        id
        name
        lang
      }
      chapters {
        totalCount
      }
    }
  }
}
"""

_CATEGORY_MANGAS_QUERY = """
query CategoryMangas($id: Int!) {
  categories {
    nodes {
      id
      name
      order
      default
    }
  }
  category(id: $id) {
    id
    name
    mangas {
      nodes {
        id
        title
        thumbnailUrl
        inLibrary
        sourceId
        status
        author
        artist
        unreadCount
        downloadCount
        source {
          id
          name
          lang
        }
        chapters {
          totalCount
        }
      }
    }
  }
}
"""

_MANGA_DETAIL_QUERY = """
query MangaDetail($id: Int!) {
  manga(id: $id) {
    id
    title
    thumbnailUrl
    inLibrary
    sourceId
    status
    author
    artist
    description
    genre
    realUrl
    unreadCount
    downloadCount
    source {
      id
      name
      lang
    }
    chapters {
      totalCount
      nodes {
        id
        mangaId
        name
        chapterNumber
        scanlator
        uploadDate
        pageCount
        isRead
        isBookmarked
        isDownloaded
        lastPageRead
        realUrl
      }
    }
  }
}
"""

_FETCH_CHAPTERS_MUTATION = """
mutation FetchChapters($mangaId: Int!) {
  fetchChapters(input: { mangaId: $mangaId }) {
    chapters {
      id
      mangaId
      name
      chapterNumber
      scanlator
      uploadDate
      pageCount
      isRead
      isBookmarked
      isDownloaded
      lastPageRead
      realUrl
    }
  }
}
"""

_UPDATE_MANGA_MUTATION = """
mutation UpdateManga($id: Int!, $inLibrary: Boolean!) {
  updateManga(input: { id: $id, patch: { inLibrary: $inLibrary } }) {
    manga {
      id
      title
      inLibrary
    }
  }
}
"""

_FETCH_CHAPTER_PAGES_MUTATION = """
mutation FetchChapterPages($chapterId: Int!) {
  fetchChapterPages(input: { chapterId: $chapterId }) {
    pages
  }
}
"""

_UPDATE_CHAPTER_MUTATION = """
mutation UpdateChapter($id: Int!, $patch: UpdateChapterPatchInput!) {
  updateChapter(input: { id: $id, patch: $patch }) {
    chapter {
      id
      isRead
      lastPageRead
      isBookmarked
    }
  }
}
"""

_ENQUEUE_DOWNLOADS_MUTATION = """
mutation EnqueueDownloads($ids: [Int!]!) {
  enqueueChapterDownloads(input: { ids: $ids }) {
    downloadStatus {
      state
      queue {
        chapter {
          id
          name
          chapterNumber
        }
        manga {
          id
          title
        }
        state
        progress
        tries
      }
    }
  }
}
"""

_DOWNLOAD_STATUS_QUERY = """
query DownloadStatus {
  downloadStatus {
    state
    queue {
      chapter {
        id
        name
        chapterNumber
      }
      manga {
        id
        title
      }
      state
      progress
      tries
    }
  }
}
"""

_CONTROL_DOWNLOAD_MUTATIONS = {
    "start": "mutation { startDownloader(input: {}) { downloadStatus { state } } }",
    "stop": "mutation { stopDownloader(input: {}) { downloadStatus { state } } }",
    "clear": "mutation { clearDownloader(input: {}) { downloadStatus { state } } }",
}

_UPDATE_LIBRARY_MUTATION = """
mutation UpdateLibrary($categoryIds: [Int!]) {
  updateLibrary(input: { categories: $categoryIds }) {
    updateStatus {
      jobsInfo { isRunning }
    }
  }
}
"""


class SuwayomiClient:
    """带鉴权与同源图片代理保护的 Suwayomi GraphQL 同步客户端。"""

    def __init__(
        self,
        settings: Optional[SuwayomiSettings] = None,
        *,
        require_enabled: bool = True,
    ) -> None:
        self.settings = settings or load_suwayomi_settings()
        if require_enabled and not self.settings.enabled:
            raise SuwayomiConfigError("尚未启用 Suwayomi-Server 对接，请先在设置中启用并填写服务地址")
        self.base_url = normalize_suwayomi_url(self.settings.base_url)
        if not self.base_url:
            raise SuwayomiConfigError("尚未配置 Suwayomi-Server 地址")
        parsed = urlparse(self.base_url)
        self._origin = (parsed.scheme, parsed.netloc.lower())

        headers = {
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
        }
        auth = None
        if self.settings.auth_mode == "bearer" and self.settings.token:
            headers["Authorization"] = f"Bearer {self.settings.token}"
        elif self.settings.auth_mode == "basic" and self.settings.username:
            auth = httpx.BasicAuth(self.settings.username, self.settings.password or "")

        kwargs: dict[str, Any] = {
            "timeout": float(self.settings.timeout or 15.0),
            "headers": headers,
            "follow_redirects": False,
        }
        if auth is not None:
            kwargs["auth"] = auth
        if _is_local_target(self.base_url):
            kwargs["trust_env"] = False
        else:
            proxy = _resolve_proxy()
            if proxy:
                kwargs["proxy"] = proxy
        self._http = httpx.Client(**kwargs)

    def __enter__(self) -> "SuwayomiClient":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        try:
            self._http.close()
        except Exception:
            pass

    def _graphql(self, query: str, variables: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        url = f"{self.base_url}/api/graphql"
        payload: dict[str, Any] = {"query": query}
        if variables:
            payload["variables"] = variables
        try:
            resp = self._http.post(url, json=payload)
        except httpx.HTTPError as error:
            raise SuwayomiError(f"无法连接 Suwayomi-Server：{error}") from error

        if resp.status_code in {401, 403}:
            raise SuwayomiAuthError(f"Suwayomi 鉴权失败（HTTP {resp.status_code}）")
        if resp.status_code >= 400:
            raise SuwayomiError(f"Suwayomi 接口返回 HTTP {resp.status_code}")

        try:
            body = resp.json()
        except ValueError as error:
            raise SuwayomiError("Suwayomi 返回了无法解析的 JSON") from error

        if not isinstance(body, dict):
            raise SuwayomiError("Suwayomi 响应格式异常")
        errors = body.get("errors")
        if errors:
            first = errors[0] if isinstance(errors, list) and errors else {}
            message = str((first or {}).get("message") or "GraphQL 执行失败")
            if "not found" in message.lower():
                raise SuwayomiNotFound(message)
            raise SuwayomiError(message)
        data = body.get("data")
        if not isinstance(data, dict):
            raise SuwayomiError("Suwayomi 响应缺少 data 字段")
        return data

    def health(self) -> dict[str, Any]:
        data = self._graphql(_ABOUT_QUERY)
        return dict(data.get("aboutServer") or {})

    def list_sources(self) -> list[dict[str, Any]]:
        data = self._graphql(_SOURCES_QUERY)
        nodes = ((data.get("sources") or {}).get("nodes") or [])
        return [
            {
                "id": str(item.get("id") or ""),
                "name": str(item.get("name") or ""),
                "lang": str(item.get("lang") or ""),
                "icon_url": _proxy_image_url(item.get("iconUrl")),
                "is_nsfw": bool(item.get("isNsfw")),
                "supports_latest": bool(item.get("supportsLatest")),
            }
            for item in nodes
            if isinstance(item, dict) and item.get("id")
        ]

    def search_source(
        self,
        source_id: str,
        *,
        query: str = "",
        page: int = 1,
        mode: Literal["search", "popular", "latest"] = "search",
    ) -> dict[str, Any]:
        sid = str(source_id or "").strip()
        if not sid:
            raise SuwayomiError("请选择一个 Suwayomi 漫画源")
        fetch_type = {
            "search": "SEARCH",
            "popular": "POPULAR",
            "latest": "LATEST",
        }.get(mode, "SEARCH")
        payload_input: dict[str, Any] = {
            "source": sid,
            "type": fetch_type,
            "page": max(1, int(page)),
        }
        if fetch_type == "SEARCH":
            payload_input["query"] = str(query or "").strip()
        data = self._graphql(_FETCH_SOURCE_MANGA_MUTATION, {"input": payload_input})
        result = data.get("fetchSourceManga") or {}
        mangas = [_format_manga(item) for item in (result.get("mangas") or []) if isinstance(item, dict)]
        return {
            "items": mangas,
            "has_next_page": bool(result.get("hasNextPage")),
            "page": max(1, int(page)),
        }

    def list_library(self, *, category_id: Optional[int] = None) -> dict[str, Any]:
        if category_id is not None:
            data = self._graphql(_CATEGORY_MANGAS_QUERY, {"id": int(category_id)})
            nodes = (((data.get("category") or {}).get("mangas") or {}).get("nodes") or [])
        else:
            data = self._graphql(_LIBRARY_QUERY, {"condition": {"inLibrary": True}})
            nodes = ((data.get("mangas") or {}).get("nodes") or [])
        categories = [
            {
                "id": c.get("id"),
                "name": str(c.get("name") or ""),
                "order": int(c.get("order") or 0),
                "default": bool(c.get("default")),
            }
            for c in ((data.get("categories") or {}).get("nodes") or [])
            if isinstance(c, dict)
        ]
        return {
            "categories": categories,
            "items": [_format_manga(item) for item in nodes if isinstance(item, dict)],
        }

    def get_manga_detail(self, manga_id: int, *, refresh_chapters: bool = False) -> dict[str, Any]:
        mid = int(manga_id)
        if refresh_chapters:
            self._graphql(_FETCH_CHAPTERS_MUTATION, {"mangaId": mid})
        data = self._graphql(_MANGA_DETAIL_QUERY, {"id": mid})
        node = data.get("manga")
        if not isinstance(node, dict):
            raise SuwayomiNotFound(f"未找到 Suwayomi 漫画 ID={mid}")
        manga = _format_manga(node)
        raw_chapters = ((node.get("chapters") or {}).get("nodes") or [])
        chapters = [_format_chapter(ch) for ch in raw_chapters if isinstance(ch, dict)]
        chapters.sort(key=lambda c: (float(c["chapter_number"] or 0), int(c["id"] or 0)), reverse=True)
        return {"manga": manga, "chapters": chapters}

    def set_in_library(self, manga_id: int, in_library: bool) -> dict[str, Any]:
        data = self._graphql(_UPDATE_MANGA_MUTATION, {"id": int(manga_id), "inLibrary": bool(in_library)})
        manga = ((data.get("updateManga") or {}).get("manga") or {})
        return {"id": manga.get("id"), "title": manga.get("title"), "in_library": bool(manga.get("inLibrary"))}

    def fetch_chapter_pages(self, chapter_id: int) -> dict[str, Any]:
        data = self._graphql(_FETCH_CHAPTER_PAGES_MUTATION, {"chapterId": int(chapter_id)})
        raw_pages = ((data.get("fetchChapterPages") or {}).get("pages") or [])
        pages = [
            {"index": idx, "url": _proxy_image_url(page), "raw_path": str(page)}
            for idx, page in enumerate(raw_pages)
            if page
        ]
        return {"chapter_id": int(chapter_id), "page_count": len(pages), "pages": pages}

    def update_chapter_progress(
        self,
        chapter_id: int,
        *,
        is_read: Optional[bool] = None,
        last_page_read: Optional[int] = None,
        is_bookmarked: Optional[bool] = None,
    ) -> dict[str, Any]:
        patch: dict[str, Any] = {}
        if is_read is not None:
            patch["isRead"] = bool(is_read)
        if last_page_read is not None:
            patch["lastPageRead"] = max(0, int(last_page_read))
        if is_bookmarked is not None:
            patch["isBookmarked"] = bool(is_bookmarked)
        if not patch:
            raise SuwayomiError("缺少需要更新的章节进度字段")
        data = self._graphql(_UPDATE_CHAPTER_MUTATION, {"id": int(chapter_id), "patch": patch})
        chapter = ((data.get("updateChapter") or {}).get("chapter") or {})
        return {
            "id": chapter.get("id"),
            "is_read": bool(chapter.get("isRead")),
            "last_page_read": int(chapter.get("lastPageRead") or 0),
            "is_bookmarked": bool(chapter.get("isBookmarked")),
        }

    def download_status(self) -> dict[str, Any]:
        data = self._graphql(_DOWNLOAD_STATUS_QUERY)
        status = data.get("downloadStatus") or {}
        queue = []
        for item in status.get("queue") or []:
            if not isinstance(item, dict):
                continue
            ch = item.get("chapter") or {}
            mg = item.get("manga") or {}
            queue.append({
                "chapter_id": ch.get("id"),
                "chapter_name": ch.get("name"),
                "chapter_number": ch.get("chapterNumber"),
                "manga_id": mg.get("id"),
                "manga_title": mg.get("title"),
                "state": str(item.get("state") or "QUEUED"),
                "progress": float(item.get("progress") or 0.0),
                "tries": int(item.get("tries") or 0),
            })
        return {"state": str(status.get("state") or "STOPPED"), "queue": queue}

    def enqueue_downloads(self, chapter_ids: list[int]) -> dict[str, Any]:
        ids = [int(i) for i in chapter_ids if int(i) > 0]
        if not ids:
            raise SuwayomiError("请选择至少一个要下载的章节")
        data = self._graphql(_ENQUEUE_DOWNLOADS_MUTATION, {"ids": ids})
        status = ((data.get("enqueueChapterDownloads") or {}).get("downloadStatus") or {})
        return {"state": str(status.get("state") or "STARTED"), "enqueued": len(ids)}

    def control_downloads(self, action: Literal["start", "stop", "clear"]) -> dict[str, Any]:
        mutation = _CONTROL_DOWNLOAD_MUTATIONS.get(action)
        if not mutation:
            raise SuwayomiError(f"不支持的下载控制动作：{action}")
        self._graphql(mutation)
        return self.download_status()

    def trigger_library_update(self, *, category_id: Optional[int] = None) -> dict[str, Any]:
        """
        触发书库更新，返回服务端接收请求时的任务状态。

        :param category_id: 指定分类，留空时更新全部分类
        :raises SuwayomiError: 服务端没有返回有效的任务状态
        """
        variables = {"categoryIds": [int(category_id)]} if category_id is not None else {}
        data = self._graphql(_UPDATE_LIBRARY_MUTATION, variables)
        payload = data.get("updateLibrary")
        status = payload.get("updateStatus") if isinstance(payload, dict) else None
        jobs = status.get("jobsInfo") if isinstance(status, dict) else None
        if not isinstance(jobs, dict) or not isinstance(jobs.get("isRunning"), bool):
            raise SuwayomiError("Suwayomi 未返回有效的书架更新状态，请在服务端核对任务")
        return {"is_running": jobs["isRunning"]}

    def fetch_image(self, path_or_url: str) -> tuple[bytes, str]:
        """仅代理与已配置 Suwayomi base_url 同源的图片资源，防止 SSRF。"""
        raw = str(path_or_url or "").strip()
        if not raw:
            raise SuwayomiError("图片路径不能为空")
        target = raw if raw.startswith(("http://", "https://")) else urljoin(f"{self.base_url}/", raw.lstrip("/"))
        current = target
        for _ in range(_MAX_REDIRECTS + 1):
            parsed = urlparse(current)
            if (parsed.scheme, parsed.netloc.lower()) != self._origin:
                raise SuwayomiError("图片地址不属于已配置的 Suwayomi 服务")
            try:
                resp = self._http.get(current, headers={"Accept": "image/avif,image/webp,image/*,*/*;q=0.8"})
            except httpx.HTTPError as error:
                raise SuwayomiError(f"拉取 Suwayomi 图片失败：{error}") from error
            if resp.status_code in {301, 302, 303, 307, 308}:
                location = resp.headers.get("location", "").strip()
                if not location:
                    raise SuwayomiError("图片重定向缺少目标地址")
                current = urljoin(current, location)
                continue
            if resp.status_code in {401, 403}:
                raise SuwayomiAuthError(f"Suwayomi 图片鉴权失败（HTTP {resp.status_code}）")
            if resp.status_code != 200:
                raise SuwayomiError(f"拉取 Suwayomi 图片失败：HTTP {resp.status_code}")
            ctype = (resp.headers.get("content-type") or "image/jpeg").split(";", 1)[0].strip().lower()
            if not ctype.startswith("image/"):
                raise SuwayomiError("Suwayomi 目标响应不是图片")
            return resp.content, ctype
        raise SuwayomiError("Suwayomi 图片重定向次数过多")
