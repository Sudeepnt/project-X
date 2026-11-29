"""An HTTP client for addresses a business typed in (a custom MCP server, a custom API).

Same protection as `safe_fetch`: https only (http on localhost is never allowed), standard ports, and the
connection is made to an address resolved and checked by us, so nothing can reach the platform's private network.
Redirects are not followed: an API that redirects is answered as-is.
"""

from __future__ import annotations

import ssl
from urllib.parse import urlsplit

import httpcore
import httpx

from projectx.kernel.errors import ValidationFailed
from projectx.spine.safe_fetch import _check_url, _GuardedBackend

TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self) -> None:
        super().__init__(retries=0)
        self._pool = httpcore.AsyncConnectionPool(
            network_backend=_GuardedBackend(),
            ssl_context=ssl.create_default_context(),
            max_connections=20,
            http2=False,
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        check_address(str(request.url))
        return await super().handle_async_request(request)


def check_address(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise ValidationFailed("Only https addresses can be connected")
    _check_url(url)
    return url


def guarded_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=GuardedTransport(),
        timeout=TIMEOUT,
        follow_redirects=False,
        headers={"User-Agent": "ProjectX-Connectors/1.0"},
    )
