"""MCP servers on the older transport (2024-11-05): answers come on an event stream, requests go where it says."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from projectx.spine.apps import mcp

OLD = "https://old-tool.example/sse"


def _older_server(endpoint: str, posted: list[dict[str, Any]], seen: list[httpx.Request]) -> Any:
    """Refuses POST at its address (as such servers do), streams on GET, and answers each request on the stream,
    after a ping of its own and a message that answers nothing."""
    answers: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def stream() -> AsyncIterator[bytes]:
        yield f"event: endpoint\ndata: {endpoint}\n\n".encode()
        while (message := await answers.get()) is not None:
            yield b": keep-alive\n\n"
            yield b'event: message\ndata: {"jsonrpc": "2.0", "method": "ping", "id": 99}\n\n'
            payload = json.dumps(message)
            cut = payload.index(",") + 1  # one message over two data lines, as servers may send it
            yield f"event: message\ndata: {payload[:cut]}\ndata: {payload[cut:]}\n\n".encode()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/sse":
            if request.method == "POST":
                return httpx.Response(405)
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream())
        body = json.loads(request.content)
        posted.append(body)
        if "id" in body:
            result: dict[str, Any] = {}
            if body["method"] == "initialize":
                result = {"protocolVersion": "2024-11-05", "serverInfo": {"name": "Old tool"}, "capabilities": {}}
            elif body["method"] == "tools/list":
                result = {"tools": [{"name": "lookup", "inputSchema": {}, "annotations": {"readOnlyHint": True}}]}
            elif body["method"] == "tools/call":
                result = {"content": [{"type": "text", "text": f"found {body['params']['arguments']['q']}"}]}
            answers.put_nowait({"jsonrpc": "2.0", "id": body["id"], "result": result})
        return httpx.Response(202)

    return handler


async def test_an_older_mcp_server_is_reached_over_its_event_stream() -> None:
    posted: list[dict[str, Any]] = []
    seen: list[httpx.Request] = []
    handler = _older_server("/messages?session=abc", posted, seen)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with client as http, mcp.Session(OLD, http, token="tok") as live:
        info = await live.open()
        tools = await live.tools()
        out = await live.call("lookup", {"q": "cake"})
    assert info["serverInfo"]["name"] == "Old tool" and live.version == "2024-11-05"
    assert [t.name for t in tools] == ["lookup"] and tools[0].read_only
    assert out == {"is_error": False, "text": "found cake", "structured": None}
    assert [b["method"] for b in posted] == ["initialize", "notifications/initialized", "tools/list", "tools/call"]
    stream = next(r for r in seen if r.method == "GET")
    assert stream.headers["accept"] == "text/event-stream" and stream.headers["authorization"] == "Bearer tok"
    sent = [r for r in seen if r.url.path == "/messages"]
    assert all(str(r.url) == "https://old-tool.example/messages?session=abc" for r in sent)
    assert all(r.headers["authorization"] == "Bearer tok" for r in sent)


async def test_an_older_server_cannot_send_the_token_elsewhere() -> None:
    posted: list[dict[str, Any]] = []
    handler = _older_server("https://elsewhere.example/messages", posted, [])
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with client as http, mcp.Session(OLD, http, token="tok") as live:
        with pytest.raises(mcp.McpError, match="another address"):
            await live.open()
    assert posted == []


async def test_a_server_that_is_neither_keeps_its_first_answer() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="nothing here")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with client as http, mcp.Session(OLD, http) as live:
        with pytest.raises(mcp.McpError, match="answered 404"):
            await live.open()
