"""Research tools exposed through the existing AIOS tool boundary.

All tools implement ``BaseTool`` so they run through the ``ToolGateway``
(validation → policy → invocation budget → execution → JSON-safe output).
Implemented with the standard library only, so no new runtime dependency is
required. Richer backends (Tavily/Bing search, trafilatura extraction) can be
injected later — see ROADMAP milestone M5.
"""

from __future__ import annotations

import ipaddress
import socket
from html.parser import HTMLParser
from typing import Any, Protocol, cast
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from pydantic import BaseModel, Field

from app.tools.base_tool import BaseTool
from app.tools.exceptions import ToolInvocationError
from app.tools.types import ToolErrorCode, ToolExecutionContext

_USER_AGENT = "AIOS-ResearchAssistant/1.0"
_MAX_FETCH_BYTES = 2_000_000
_FETCH_TIMEOUT_SECONDS = 15


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str = ""


class SearchBackend(Protocol):
    """Pluggable web-search backend contract."""

    def search(self, query: str, max_results: int) -> list[SearchResult]: ...


class UnconfiguredSearchBackend:
    """Default backend that reports search is not configured."""

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        raise ToolInvocationError(
            ToolErrorCode.UNSUPPORTED_OPERATION,
            "No web-search backend is configured. Provide documents directly, or "
            "configure a search backend (see ROADMAP M5).",
        )


class _WebSearchInput(BaseModel):
    query: str = Field(min_length=1)
    max_results: int = Field(default=5, ge=1, le=25)


class WebSearchTool(BaseTool):
    """Search the web for candidate sources via an injected backend."""

    def __init__(self, backend: SearchBackend | None = None) -> None:
        self._backend = backend or UnconfiguredSearchBackend()

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return "Search the web for candidate sources relevant to a query."

    @property
    def input_model(self) -> type[BaseModel]:
        return _WebSearchInput

    def execute(self, arguments: BaseModel, context: ToolExecutionContext) -> Any:
        data = cast(_WebSearchInput, arguments)
        results = self._backend.search(data.query, data.max_results)
        return {"results": [result.model_dump() for result in results]}


class _WebFetchInput(BaseModel):
    url: str = Field(min_length=1)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip > 0:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        text = data.strip()
        if not text:
            return
        if self._in_title and not self.title:
            self.title = text
        self._parts.append(text)

    @property
    def text(self) -> str:
        return "\n".join(self._parts)


def _reject_private_host(host: str) -> None:
    """Basic SSRF guard: block loopback/private/reserved destinations."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as exc:
        raise ToolInvocationError(
            ToolErrorCode.EXECUTION_FAILED, f"Could not resolve host '{host}'."
        ) from exc
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
        ):
            raise ToolInvocationError(
                ToolErrorCode.FORBIDDEN,
                "Refusing to fetch a private or non-routable address.",
            )


class WebFetchTool(BaseTool):
    """Fetch a public http(s) URL and return its extracted text content."""

    @property
    def name(self) -> str:
        return "web_fetch"

    @property
    def description(self) -> str:
        return "Fetch a public http(s) URL and return its extracted text content."

    @property
    def input_model(self) -> type[BaseModel]:
        return _WebFetchInput

    def execute(self, arguments: BaseModel, context: ToolExecutionContext) -> Any:
        data = cast(_WebFetchInput, arguments)
        parsed = urlparse(data.url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ToolInvocationError(
                ToolErrorCode.INVALID_INPUT,
                "Only absolute http(s) URLs are supported.",
            )
        _reject_private_host(parsed.hostname)
        request = Request(data.url, headers={"User-Agent": _USER_AGENT})
        try:
            with urlopen(request, timeout=_FETCH_TIMEOUT_SECONDS) as response:  # noqa: S310
                raw = response.read(_MAX_FETCH_BYTES)
                charset = response.headers.get_content_charset() or "utf-8"
        except ToolInvocationError:
            raise
        except Exception as exc:
            raise ToolInvocationError(
                ToolErrorCode.EXECUTION_FAILED,
                "Failed to fetch the requested URL.",
                cause_type=type(exc).__name__,
            ) from exc
        html = raw.decode(charset, errors="replace")
        extractor = _TextExtractor()
        extractor.feed(html)
        return {
            "url": data.url,
            "title": extractor.title,
            "text": extractor.text,
        }
