"""Model Context Protocol client: how one connector reaches every tool that runs an MCP server.

This is how assistants like Claude and ChatGPT offer so many connectors: the tool's maker runs an MCP server,
the assistant signs in with OAuth (discovered from the server, with the client registered on the fly, so there's
no app to apply for), lists the tools the server offers, and calls them.

Implemented here (MCP spec 2025-06-18):
- Streamable HTTP transport: JSON-RPC 2.0 over POST, answers as JSON or as a server-sent-event stream, the
  `Mcp-Session-Id` header kept for the session, `MCP-Protocol-Version` on every request.
- initialize, notifications/initialized, tools/list (all pages), tools/call.
- Authorization: protected-resource metadata (RFC 9728) from the 401's `WWW-Authenticate` or the well-known path,
  authorization-server metadata (RFC 8414, with the OpenID fallback), dynamic client registration (RFC 7591),
  PKCE (S256), and the `resource` indicator (RFC 8707) on authorize, token and refresh.
- The older HTTP+SSE transport (2024-11-05), for servers that offer only an event stream (often at `/sse`): as the
  spec's compatibility note says, an initialize POST refused with 400, 404 or 405 is followed by a GET that opens
  the stream; its first event names the address requests are POSTed to (it must be on the same server, as the
  sign-in token goes there), and the answers come back on the stream.
Not implemented: server-to-client requests (a server asking us something mid-call is ignored).

Tool annotations decide what's a read: a tool with `readOnlyHint: true` runs at once; everything else is a write
and becomes a decision card.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

PROTOCOL = "2025-06-18"
CLIENT = {"name": "Project X", "version": "1.0"}
MAX_TOOLS = 500
STREAM_WAIT_S = 60  # the older transport: how long to wait for an answer on the stream


class McpError(Exception):
    """The server failed or refused; the message is safe to show."""


class NeedsAuth(McpError):
    def __init__(self, resource_metadata: str | None) -> None:
        super().__init__("This MCP server needs you to sign in")
        self.resource_metadata = resource_metadata


class _MaybeOlder(McpError):
    """The address refused an initialize POST the way a server on the older transport does."""


class _NotAStream(McpError):
    """A GET at the address didn't open an event stream: not a server on the older transport either."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool
    destructive: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description[:1000],
            "input_schema": self.input_schema,
            "read_only": self.read_only,
            "destructive": self.destructive,
        }


def _parse(res: httpx.Response, want_id: int) -> dict[str, Any]:
    kind = res.headers.get("content-type", "")
    messages: list[dict[str, Any]] = []
    if "text/event-stream" in kind:
        data: list[str] = []
        for line in [*res.text.splitlines(), ""]:
            if line.startswith("data:"):
                data.append(line[5:].strip())
            elif not line and data:
                with contextlib.suppress(ValueError):
                    messages.append(json.loads("\n".join(data)))
                data = []
    else:
        try:
            body = res.json()
        except ValueError as exc:
            raise McpError("The server didn't answer in MCP's format") from exc
        messages = body if isinstance(body, list) else [body]
    for m in messages:
        found = _answer(m, want_id)
        if found is not None:
            return found
    raise McpError("The server didn't answer the request")


def _answer(message: Any, want_id: int) -> dict[str, Any] | None:
    """The result of the request `want_id`, if this message is its answer (a request from the server is not)."""
    if not isinstance(message, dict) or message.get("id") != want_id or "method" in message:
        return None
    if "error" in message:
        err = message["error"] or {}
        raise McpError(f"MCP error {err.get('code')}: {str(err.get('message'))[:200]}")
    return dict(message.get("result") or {})


async def _events(lines: AsyncIterator[str]) -> AsyncIterator[tuple[str, str]]:
    """(event type, data) for each server-sent event."""
    kind, data = "message", []
    async for line in lines:
        if line.startswith("event:"):
            kind = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line:
            if data:
                yield kind, "\n".join(data)
            kind, data = "message", []


def _origin(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    return parts.scheme, parts.netloc.lower()


class _Stream:
    """The older transport: an event stream opened with GET carries the answers; requests go by POST to the address
    its first event names."""

    def __init__(self, response: httpx.Response, events: AsyncIterator[tuple[str, str]], endpoint: str) -> None:
        self.response, self.events, self.endpoint = response, events, endpoint

    @classmethod
    async def open(cls, http: httpx.AsyncClient, url: str, headers: dict[str, str]) -> _Stream:
        request = http.build_request("GET", url, headers={**headers, "Accept": "text/event-stream"})
        response = await http.send(request, stream=True)
        try:
            if response.status_code == 401:
                raise NeedsAuth(_resource_metadata(response.headers.get("www-authenticate", "")))
            if response.status_code >= 400 or "text/event-stream" not in response.headers.get("content-type", ""):
                raise _NotAStream("not an event stream")
            events = _events(response.aiter_lines())
            async with asyncio.timeout(STREAM_WAIT_S):
                kind, data = await anext(events)
            if kind != "endpoint":
                raise McpError("The server's stream didn't say where to send requests")
            endpoint = urljoin(url, data.strip())
            if _origin(endpoint) != _origin(url):
                raise McpError("The server asked for requests to go to another address")
        except (McpError, StopAsyncIteration, TimeoutError, httpx.HTTPError) as exc:
            await response.aclose()
            if isinstance(exc, McpError):
                raise
            raise McpError("The server's stream ended before it said where to send requests") from exc
        return cls(response, events, endpoint)

    async def answer(self, want_id: int) -> dict[str, Any]:
        try:
            async with asyncio.timeout(STREAM_WAIT_S):
                async for kind, data in self.events:
                    if kind != "message":
                        continue
                    try:
                        body = json.loads(data)
                    except ValueError:
                        continue
                    for m in body if isinstance(body, list) else [body]:
                        found = _answer(m, want_id)
                        if found is not None:
                            return found
        except TimeoutError as exc:
            raise McpError("The MCP server didn't answer in time") from exc
        except httpx.HTTPError as exc:
            raise McpError("The MCP server's stream broke") from exc
        raise McpError("The MCP server closed its stream")

    async def close(self) -> None:
        await self.response.aclose()


@dataclass
class Session:
    url: str
    http: httpx.AsyncClient
    token: str | None = None
    session_id: str | None = None
    version: str = PROTOCOL  # what the server agreed to in initialize
    _next: int = field(default=0)
    _stream: _Stream | None = None  # only for a server on the older transport

    async def __aenter__(self) -> Session:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            await stream.close()

    def _headers(self) -> dict[str, str]:
        h = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "MCP-Protocol-Version": self.version,
        }
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        return h

    async def _post(self, body: dict[str, Any]) -> httpx.Response:
        res = await self.http.post(
            self._stream.endpoint if self._stream else self.url, json=body, headers=self._headers()
        )
        if res.status_code == 401:
            raise NeedsAuth(_resource_metadata(res.headers.get("www-authenticate", "")))
        if res.status_code == 404 and self.session_id:
            raise McpError("The MCP session expired")
        if res.status_code in (400, 404, 405) and body.get("method") == "initialize" and not self._stream:
            raise _MaybeOlder(f"The MCP server answered {res.status_code}")
        if res.status_code >= 400:
            raise McpError(f"The MCP server answered {res.status_code}")
        return res

    async def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._next += 1
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": self._next, "method": method}
        if params is not None:
            body["params"] = params
        res = await self._post(body)
        if self._stream:
            return await self._stream.answer(self._next)
        if res.headers.get("mcp-session-id"):
            self.session_id = res.headers["mcp-session-id"]
        return _parse(res, self._next)

    async def notify(self, method: str) -> None:
        await self._post({"jsonrpc": "2.0", "method": method})

    async def open(self) -> dict[str, Any]:
        hello = {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": CLIENT}
        try:
            info = await self.request("initialize", hello)
        except _MaybeOlder as refused:
            try:
                self._stream = await _Stream.open(self.http, self.url, self._headers())
            except _NotAStream:
                raise McpError(str(refused)) from refused  # not the older transport either: the first answer stands
            info = await self.request("initialize", hello)
        self.version = str(info.get("protocolVersion") or PROTOCOL)
        await self.notify("notifications/initialized")
        return info

    async def tools(self) -> list[Tool]:
        out: list[Tool] = []
        cursor: str | None = None
        while len(out) < MAX_TOOLS:
            page = await self.request("tools/list", {"cursor": cursor} if cursor else {})
            for t in page.get("tools", []):
                notes = t.get("annotations") or {}
                out.append(
                    Tool(
                        str(t["name"]),
                        str(t.get("description") or ""),
                        t.get("inputSchema") or {},
                        bool(notes.get("readOnlyHint", False)),
                        bool(notes.get("destructiveHint", True)),
                    )
                )
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return out[:MAX_TOOLS]

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await self.request("tools/call", {"name": name, "arguments": arguments})
        texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
        return {
            "is_error": bool(result.get("isError")),
            "text": "\n".join(texts)[:40_000],
            "structured": result.get("structuredContent"),
        }


# ---------------------------------------------------------------- sign-in discovery


def _resource_metadata(header: str) -> str | None:
    for part in header.replace("Bearer", "").split(","):
        key, _, value = part.strip().partition("=")
        if key.strip() == "resource_metadata":
            return value.strip().strip('"')
    return None


@dataclass(frozen=True)
class AuthServer:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str | None
    scopes: tuple[str, ...]


async def discover(http: httpx.AsyncClient, mcp_url: str, resource_metadata: str | None) -> AuthServer:
    """Find where to sign in for this MCP server."""
    parts = urlsplit(mcp_url)
    origin = f"{parts.scheme}://{parts.netloc}"
    candidates = [resource_metadata] if resource_metadata else []
    candidates += [
        f"{origin}/.well-known/oauth-protected-resource{parts.path.rstrip('/')}",
        f"{origin}/.well-known/oauth-protected-resource",
    ]
    issuer = None
    for url in candidates:
        if not url:
            continue
        res = await http.get(url)
        if res.status_code < 400:
            servers = res.json().get("authorization_servers") or []
            issuer = servers[0] if servers else None
            if issuer:
                break
    issuer = issuer or origin  # older servers act as their own authorization server
    ip = urlsplit(issuer)
    base = f"{ip.scheme}://{ip.netloc}"
    path = ip.path.rstrip("/")
    for url in (
        f"{base}/.well-known/oauth-authorization-server{path}",
        f"{base}/.well-known/openid-configuration{path}",
        urljoin(issuer.rstrip("/") + "/", ".well-known/openid-configuration"),
    ):
        res = await http.get(url)
        if res.status_code < 400:
            meta = res.json()
            if meta.get("authorization_endpoint") and meta.get("token_endpoint"):
                return AuthServer(
                    str(meta.get("issuer") or issuer),
                    meta["authorization_endpoint"],
                    meta["token_endpoint"],
                    meta.get("registration_endpoint"),
                    tuple(meta.get("scopes_supported") or ()),
                )
    raise McpError("Couldn't find where this MCP server signs people in")


async def register(http: httpx.AsyncClient, server: AuthServer, redirect_uri: str) -> dict[str, Any]:
    """Dynamic client registration: the platform registers itself, so nobody has to apply for an app."""
    if not server.registration_endpoint:
        raise McpError("This server doesn't allow automatic sign-up; add its OAuth app details instead")
    res = await http.post(
        server.registration_endpoint,
        json={
            "client_name": "Project X",
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
    )
    if res.status_code >= 400:
        raise McpError(f"The server refused automatic sign-up ({res.status_code})")
    body: dict[str, Any] = res.json()
    if not body.get("client_id"):
        raise McpError("The server didn't return a client id")
    return {"client_id": body["client_id"], "client_secret": body.get("client_secret")}


async def token_call(
    http: httpx.AsyncClient, token_endpoint: str, form: dict[str, str], client_secret: str | None
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"data": form, "headers": {"Accept": "application/json"}}
    if client_secret:
        kwargs["auth"] = httpx.BasicAuth(form["client_id"], client_secret)
    res = await http.post(token_endpoint, **kwargs)
    try:
        body: dict[str, Any] = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 400 or "access_token" not in body:
        raise McpError(f"Sign-in refused: {str(body.get('error') or res.status_code)[:120]}")
    return body
