"""
内置 NexusPHP 站点搜索爬虫。

用于 MangaPilot 本地配置的 NexusPHP 站点（如梓喵 azusa.wiki），
不依赖外部闭源站点资源包，直接按 NexusPHP 标准页面结构搜索与解析种子。
"""

import asyncio
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urljoin

from pyquery import PyQuery

from app.adapters.network.http import AsyncRequestUtils, RequestUtils
from app.domain import site as site_rules
from app.foundation import size as size_tools
from app.runtime.log import logger
from app.runtime.settings import get_runtime_setting
from app.schemas.types import MediaType

_SIZE_RE = re.compile(r"^[\d.,]+\s*[KMGTP]?i?B$", re.IGNORECASE)
_ID_RE = re.compile(r"id=(\d+)")
_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/138.0.0.0 Safari/537.36"
)
_NETWORK_RETRIES = 2
_RETRY_DELAY = 1.5


class NexusPhpSpider:
    """NexusPHP 页面搜索爬虫，按标准 torrents.php 列表解析种子。"""

    _page_size = 100

    @classmethod
    def get_search_page_size(cls, keyword: Optional[str] = None) -> Optional[int]:
        """返回单页条目数。"""
        return cls._page_size

    def __init__(self, indexer: Dict[str, Any]) -> None:
        """保存站点配置与认证信息。"""
        self._indexer = indexer or {}
        self._id = self._indexer.get("id")
        self._name = self._indexer.get("name") or ""
        raw_url = str(self._indexer.get("url") or self._indexer.get("domain") or "").strip()
        if raw_url and not raw_url.startswith(("http://", "https://")):
            raw_url = f"https://{raw_url}"
        if raw_url and not raw_url.endswith("/"):
            raw_url += "/"
        self._url = raw_url
        self._domain = site_rules.extract_domain(raw_url) if raw_url else ""
        self._cookie = self._indexer.get("cookie")
        resolved_ua = site_rules.resolve_site_user_agent_from_settings(
            self._indexer.get("ua"), get_runtime_setting
        )
        # 默认 MangaPilot UA 容易被部分站点风控拦截，退化为常见浏览器 UA。
        if not resolved_ua or str(resolved_ua).startswith("MangaPilot"):
            resolved_ua = _BROWSER_UA
        self._ua = resolved_ua
        self._proxy = get_runtime_setting("PROXY") if self._indexer.get("proxy") else None
        self._timeout = int(self._indexer.get("timeout") or 15)
        self.error_detail: Optional[str] = None

    def _search_url(self, keyword: str, page: int) -> str:
        """构造 NexusPHP 搜索地址。"""
        page_no = max(0, int(page or 0))
        if keyword:
            return (
                f"{self._url}torrents.php?search={quote(keyword)}"
                f"&search_area=0&search_mode=0&page={page_no}"
            )
        return f"{self._url}torrents.php?page={page_no}"

    @staticmethod
    def _is_login_page(doc: PyQuery) -> bool:
        """判断返回页是否为登录页。"""
        title = (doc("title").text() or "").strip()
        if title == "登录" or ":: 登录" in title:
            return True
        text = " ".join((doc.text() or "").split())[:1000]
        return any(marker in text for marker in ("未登录", "登录 / 注册", "必须在登录后才能访问", "你需要启用cookies才能登录"))

    @staticmethod
    def _number(text: str) -> int:
        """把带千分位或空白的数字文本转为整数。"""
        match = re.search(r"\d+", str(text or "").replace(",", ""))
        return int(match.group(0)) if match else 0

    def _parse(self, html_text: str, mtype: Optional[MediaType]) -> List[Dict[str, Any]]:
        """解析 NexusPHP torrents.php 列表页。"""
        if not html_text:
            return []
        doc: Optional[PyQuery] = None
        try:
            doc = PyQuery(html_text, parser="html")
            if self._is_login_page(doc):
                self.error_detail = "返回登录或权限提示页"
                return []
            results: List[Dict[str, Any]] = []
            category = (mtype or MediaType.UNKNOWN).value
            for tr in doc("table.torrents > tbody > tr, table.torrents > tr"):
                row = PyQuery(tr)
                link = row('a[href*="details.php?id="]').eq(0)
                if not link:
                    continue
                href = str(link.attr("href") or "")
                match = _ID_RE.search(href)
                if not match:
                    continue
                torrent_id = match.group(1)
                page_url = urljoin(self._url, href)
                title = (link.attr("title") or link.text() or "").strip()
                if not title:
                    continue

                download_href = str(row('a[href*="download.php"]').eq(0).attr("href") or "")
                enclosure = urljoin(self._url, download_href) if download_href else urljoin(self._url, f"download.php?id={torrent_id}")

                description = (row("span[data-description-id]").eq(0).text() or "").strip()
                labels = [
                    (PyQuery(span).text() or "").strip()
                    for span in row('span[style*="background-color"]')
                ]
                labels = [label for label in labels if label]
                if not description:
                    title_cell = row("table.torrentname td.embedded").eq(0)
                    desc_text = " ".join((title_cell.text() or "").split())
                    for token in [title, "热门", *labels]:
                        if token:
                            desc_text = desc_text.replace(token, " ")
                    description = " ".join(desc_text.replace("[", " ").replace("]", " ").split())
                    description = re.sub(r"\s+", " ", description).strip()

                seeders = peers = grabs = 0
                size = 0
                pubdate = ""
                date_elapsed = ""
                for td in row("td"):
                    cell = PyQuery(td)
                    if cell.attr("data-counts-id"):
                        numbers = [
                            self._number(PyQuery(span).text())
                            for span in cell("span")
                        ]
                        if numbers:
                            seeders = numbers[0]
                        if len(numbers) > 1:
                            peers = numbers[1]
                        if len(numbers) > 2:
                            grabs = numbers[2]
                        continue
                    if cell("a[href*=\"#seeders\"], a[href*=\"#leechers\"], a[href*=\"viewsnatches\"]"):
                        for link_a in cell("a[href]"):
                            anchor = PyQuery(link_a)
                            anchor_href = str(anchor.attr("href") or "")
                            if "#seeders" in anchor_href:
                                seeders = self._number(anchor.text())
                            elif "#leechers" in anchor_href:
                                peers = self._number(anchor.text())
                            elif "viewsnatches" in anchor_href:
                                grabs = self._number(anchor.text())
                        continue
                    date_span = cell("span[title]").eq(0)
                    title_attr = str(date_span.attr("title") or "")
                    if re.match(r"\d{4}-\d{2}-\d{2}", title_attr):
                        pubdate = title_attr
                        date_elapsed = " ".join((cell.text() or "").split())
                        continue
                    text = re.sub(r"\s+", "", cell.text() or "")
                    if _SIZE_RE.match(text):
                        size = size_tools.parse_size(text)

                results.append({
                    "title": title,
                    "description": description,
                    "enclosure": enclosure,
                    "page_url": page_url,
                    "size": size,
                    "seeders": seeders,
                    "peers": peers,
                    "grabs": grabs,
                    "pubdate": pubdate or None,
                    "date_elapsed": date_elapsed or None,
                    "labels": labels,
                    "category": category,
                })
                if len(results) >= self._page_size:
                    break
            return results
        except Exception as err:  # noqa: BLE001
            self.error_detail = f"页面解析失败：{err}"
            logger.warning(f"{self._name} 搜索页面解析失败：{err}")
            return []
        finally:
            if doc is not None:
                doc.clear()

    @staticmethod
    def _is_success(res: Any) -> bool:
        """判断请求是否成功返回。"""
        return bool(res) and getattr(res, "status_code", 0) == 200

    def _failure(self, res: Any, error: Optional[BaseException] = None) -> str:
        """生成请求失败原因。"""
        if error is not None:
            return f"请求异常：{type(error).__name__}: {error}"
        return f"请求失败：{getattr(res, 'status_code', '无响应') if res is not None else '无响应'}"

    def search(
        self,
        keyword: str,
        mtype: Optional[MediaType] = None,
        cat: Optional[str] = None,
        page: Optional[int] = 0,
    ) -> Tuple[bool, List[Dict[str, Any]]]:
        """同步搜索，网络超时或非 200 时自动重试一次。"""
        if not self._url:
            self.error_detail = "站点地址未配置"
            return True, []
        url = self._search_url(keyword or "", int(page or 0))
        res: Any = None
        for attempt in range(_NETWORK_RETRIES):
            self.error_detail = None
            try:
                res = RequestUtils(
                    ua=self._ua, cookies=self._cookie, timeout=self._timeout,
                    referer=self._url, proxies=self._proxy,
                ).get_res(url, allow_redirects=True)
                if self._is_success(res):
                    break
                self.error_detail = self._failure(res)
            except Exception as err:  # noqa: BLE001
                res = None
                self.error_detail = self._failure(None, err)
            if attempt + 1 < _NETWORK_RETRIES:
                logger.warning(f"{self._name} 搜索请求重试（{self.error_detail}）")
                time.sleep(_RETRY_DELAY)
        if res is None or not self._is_success(res):
            logger.error(f"{self._name} 站点搜索请求失败：{self.error_detail}")
            return True, []
        html_text = RequestUtils.get_decoded_html_content(res)
        result = self._parse(html_text, mtype)
        return bool(self.error_detail), result

    async def async_search(
        self,
        keyword: str,
        mtype: Optional[MediaType] = None,
        cat: Optional[str] = None,
        page: Optional[int] = 0,
    ) -> Tuple[bool, List[Dict[str, Any]]]:
        """异步搜索，网络超时或非 200 时自动重试一次。"""
        if not self._url:
            self.error_detail = "站点地址未配置"
            return True, []
        url = self._search_url(keyword or "", int(page or 0))
        res: Any = None
        for attempt in range(_NETWORK_RETRIES):
            self.error_detail = None
            try:
                res = await AsyncRequestUtils(
                    ua=self._ua, cookies=self._cookie, timeout=self._timeout,
                    referer=self._url, proxies=self._proxy,
                ).get_res(url, allow_redirects=True)
                if self._is_success(res):
                    break
                self.error_detail = self._failure(res)
            except Exception as err:  # noqa: BLE001
                res = None
                self.error_detail = self._failure(None, err)
            if attempt + 1 < _NETWORK_RETRIES:
                logger.warning(f"{self._name} 异步搜索请求重试（{self.error_detail}）")
                await asyncio.sleep(_RETRY_DELAY)
        if res is None or not self._is_success(res):
            logger.error(f"{self._name} 站点异步搜索请求失败：{self.error_detail}")
            return True, []
        html_text = RequestUtils.get_decoded_html_content(res)
        result = self._parse(html_text, mtype)
        return bool(self.error_detail), result
