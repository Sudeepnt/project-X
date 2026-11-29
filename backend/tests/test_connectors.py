"""Connectors for every tool: MCP servers (sign-in discovered, client registered on the fly), APIs described by
OpenAPI, a request tool on every keyed app's API, hubs for the rest, and no way into private networks."""

from __future__ import annotations

import json
from typing import Any

import httpx
import respx

from projectx.services import Services
from projectx.spine.apps import catalog
from projectx.spine.jobs.worker import Worker

MCP = "https://mcp.example-tool.com/mcp"
AUTH = "https://auth.example-tool.com"


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


def test_the_directory_covers_every_department() -> None:
    apps = catalog.APPS.values()
    assert len(catalog.APPS) >= 290
    for app in apps:
        assert app.category in catalog.CATEGORIES, app.key
        assert app.connect in ("oauth", "mcp", "keys", "api", "bridge", "custom"), app.key
        if app.mcp_url:
            assert app.mcp_url.startswith("https://"), app.key
        base = (app.api or {}).get("base")
        if base and not app.provider:
            assert base.startswith(("https://", "{")), app.key
    needed = {
        "crm",
        "sales",
        "email",
        "chat",
        "meetings",
        "marketing",
        "social",
        "advertising",
        "analytics",
        "payments",
        "banking",
        "finance",
        "tax",
        "hr",
        "hiring",
        "projects",
        "docs",
        "files",
        "support",
        "store",
        "website",
        "dev",
        "admin",
        "contracts",
        "design",
        "scheduling",
        "automation",
    }
    assert needed <= {a.category for a in apps}
    for key in (
        "stripe",
        "slack",
        "hubspot",
        "quickbooks",
        "gusto",
        "shopify",
        "twilio",
        "zapier",
        "custom_mcp",
        "custom_api",
        "plaid",
        "greenhouse",
        "klaviyo",
        "zendesk",
        "notion",
        "jira",
    ):
        assert key in catalog.APPS, key


def _mcp_server(*, tools: list[dict[str, Any]], needs_auth: bool, calls: list[dict[str, Any]]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        if needs_auth and request.headers.get("authorization") != "Bearer tok-mcp":
            return httpx.Response(
                401,
                headers={"www-authenticate": f'Bearer resource_metadata="{AUTH}/.well-known/oauth-protected-resource"'},
            )
        body = json.loads(request.content)
        calls.append(body)
        method = body.get("method")
        if "id" not in body:
            return httpx.Response(202)
        if method == "initialize":
            result: dict[str, Any] = {
                "protocolVersion": "2025-06-18",
                "serverInfo": {"name": "Example Tool"},
                "capabilities": {"tools": {}},
            }
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}, headers={"mcp-session-id": "s-1"}
            )
        if method == "tools/list":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"tools": tools}})
        if method == "tools/call":
            text = f"called {body['params']['name']} with {json.dumps(body['params']['arguments'])}"
            stream = (
                "event: message\ndata: "
                + json.dumps(
                    {"jsonrpc": "2.0", "id": body["id"], "result": {"content": [{"type": "text", "text": text}]}}
                )
                + "\n\n"
            )
            return httpx.Response(200, text=stream, headers={"content-type": "text/event-stream"})
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": body["id"], "error": {"code": -32601, "message": "nope"}}
        )

    return handler


TOOLS = [
    {
        "name": "search_issues",
        "description": "Find issues",
        "inputSchema": {"type": "object"},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "create_issue",
        "description": "Open an issue",
        "inputSchema": {"type": "object"},
        "annotations": {"destructiveHint": False},
    },
]


async def test_an_mcp_server_signs_in_by_itself_and_its_tools_follow_the_rules(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    calls: list[dict[str, Any]] = []
    with respx.mock(assert_all_called=False) as mock:
        mock.post(MCP).mock(side_effect=_mcp_server(tools=TOOLS, needs_auth=True, calls=calls))
        mock.get(f"{AUTH}/.well-known/oauth-protected-resource").mock(
            return_value=httpx.Response(200, json={"resource": MCP, "authorization_servers": [AUTH]})
        )
        mock.get(f"{AUTH}/.well-known/oauth-authorization-server").mock(
            return_value=httpx.Response(
                200,
                json={
                    "issuer": AUTH,
                    "authorization_endpoint": f"{AUTH}/authorize",
                    "token_endpoint": f"{AUTH}/token",
                    "registration_endpoint": f"{AUTH}/register",
                    "scopes_supported": ["read", "write"],
                },
            )
        )
        registered = mock.post(f"{AUTH}/register").mock(
            return_value=httpx.Response(201, json={"client_id": "dyn-client-1"})
        )
        token = mock.post(f"{AUTH}/token").mock(
            return_value=httpx.Response(
                200, json={"access_token": "tok-mcp", "refresh_token": "ref-mcp", "expires_in": 3600}
            )
        )

        start = await founder.post(b(business, "/apps/custom_mcp/connect"), json={"url": MCP})
        assert start.status_code == 200, start.text
        url = httpx.URL(start.json()["url"])
        assert url.host == "auth.example-tool.com" and url.params["client_id"] == "dyn-client-1"
        assert url.params["code_challenge_method"] == "S256" and url.params["resource"] == MCP
        assert json.loads(registered.calls[0].request.content)["token_endpoint_auth_method"] == "none"

        back = await client.get(f"/oauth/apps/callback?code=c1&state={url.params['state']}", follow_redirects=False)
        assert back.status_code == 303 and "connected=custom_mcp" in back.headers["location"], back.headers
        sent = dict(httpx.QueryParams(token.calls[0].request.content.decode()))
        assert sent["code_verifier"] and sent["resource"] == MCP and sent["client_id"] == "dyn-client-1"

        connection = (await founder.get(b(business, "/apps/custom_mcp"))).json()["connections"][0]
        assert connection["account"] == "Example Tool"
        tools = (await founder.get(b(business, f"/apps/connections/{connection['id']}/tools"))).json()["tools"]
        assert {t["name"]: t["needs_approval"] for t in tools} == {"search_issues": False, "create_issue": True}

        read = await founder.post(
            b(business, f"/apps/connections/{connection['id']}/tools/search_issues"), json={"arguments": {"q": "bug"}}
        )
        assert read.status_code == 200, read.text
        assert read.json()["text"] == 'called search_issues with {"q": "bug"}' and read.json()["untrusted"]

        denied = await founder.post(
            b(business, f"/apps/connections/{connection['id']}/tools/create_issue"), json={"arguments": {"title": "x"}}
        )
        assert denied.json()["code"] == "app_access_denied"  # read-only until the founder allows writes
        await founder.patch(b(business, f"/apps/connections/{connection['id']}"), json={"ai_access": "write"})
        card = (
            await founder.post(
                b(business, f"/apps/connections/{connection['id']}/tools/create_issue"),
                json={"arguments": {"title": "Fix login"}},
            )
        ).json()
        assert card["status"] == "waiting_for_approval"
        assert not [c for c in calls if c.get("params", {}).get("name") == "create_issue"]  # nothing before the OK
        await founder.post(b(business, f"/decisions/{card['decision_id']}/approve"), json={})
        await Worker(services).run_until_idle()
        made = [c for c in calls if c.get("params", {}).get("name") == "create_issue"]
        assert made and made[0]["params"]["arguments"] == {"title": "Fix login"}


async def test_an_open_mcp_server_connects_at_once(founder: Any, business: dict[str, Any]) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.post(MCP).mock(side_effect=_mcp_server(tools=TOOLS[:1], needs_auth=False, calls=[]))
        res = await founder.post(b(business, "/apps/custom_mcp/connect"), json={"url": MCP})
    assert res.json()["connect"] == "done", res.text


async def test_private_addresses_are_never_reached(founder: Any, business: dict[str, Any]) -> None:
    for url in (
        "https://127.0.0.1/mcp",
        "https://10.0.0.5/mcp",
        "http://mcp.example.com/mcp",
        "https://169.254.169.254/latest",
    ):
        res = await founder.post(b(business, "/apps/custom_mcp/connect"), json={"url": url})
        assert res.status_code == 422, url


SPEC = {
    "openapi": "3.0.0",
    "info": {"title": "Acme CRM"},
    "servers": [{"url": "https://api.acme-crm.example/v1"}],
    "paths": {
        "/contacts": {
            "get": {
                "operationId": "listContacts",
                "summary": "List contacts",
                "parameters": [{"name": "limit", "in": "query"}],
            },
            "post": {"operationId": "createContact", "summary": "Create a contact", "requestBody": {}},
        },
        "/contacts/{id}": {
            "get": {"operationId": "getContact", "parameters": [{"name": "id", "in": "path", "required": True}]}
        },
    },
}


async def test_any_api_with_a_description_becomes_tools(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    res = await founder.put(
        b(business, "/apps/custom_api/api"),
        json={"spec_text": json.dumps(SPEC), "auth": {"kind": "bearer"}, "secrets": {"api_key": "acme-key"}},
    )
    assert res.status_code == 200, res.text
    assert res.json()["tools"] == 3 and res.json()["account"] == "Acme CRM"
    cid = res.json()["id"]
    with respx.mock(assert_all_called=False) as mock:
        got = mock.get("https://api.acme-crm.example/v1/contacts/c%2F1").mock(
            return_value=httpx.Response(200, json={"id": "c/1", "name": "Asha"})
        )
        one = await founder.post(
            b(business, f"/apps/connections/{cid}/tools/getContact"), json={"arguments": {"id": "c/1"}}
        )
        assert "Asha" in one.json()["text"], one.text
        assert got.calls[0].request.headers["authorization"] == "Bearer acme-key"
    bad = await founder.post(
        b(business, f"/apps/connections/{cid}/tools/getContact"), json={"arguments": {"id": "1", "admin": True}}
    )
    assert bad.status_code == 422  # unknown arguments are refused, not guessed
    await founder.patch(b(business, f"/apps/connections/{cid}"), json={"ai_access": "write"})
    write = await founder.post(
        b(business, f"/apps/connections/{cid}/tools/createContact"), json={"arguments": {"body": {"name": "New"}}}
    )
    assert write.json()["status"] == "waiting_for_approval"


async def test_every_keyed_app_gets_a_request_tool_on_its_own_api(founder: Any, business: dict[str, Any]) -> None:
    res = await founder.put(b(business, "/apps/klaviyo/keys"), json={"values": {"api_key": "pk_live_123"}})
    assert res.status_code == 200, res.text
    cid = res.json()["id"]
    tools = (await founder.get(b(business, f"/apps/connections/{cid}/tools"))).json()["tools"]
    assert [t["name"] for t in tools] == ["api_request"]
    with respx.mock(assert_all_called=False) as mock:
        got = mock.get("https://a.klaviyo.com/api/profiles").mock(return_value=httpx.Response(200, json={"data": []}))
        ok = await founder.post(
            b(business, f"/apps/connections/{cid}/tools/api_request"),
            json={"arguments": {"method": "GET", "path": "/profiles"}},
        )
        assert ok.status_code == 200, ok.text
        assert got.calls[0].request.headers["authorization"] == "Klaviyo-API-Key pk_live_123"
    for path in ("https://evil.example/x", "/../../admin", "profiles"):
        out = await founder.post(
            b(business, f"/apps/connections/{cid}/tools/api_request"),
            json={"arguments": {"method": "GET", "path": path}},
        )
        assert out.status_code == 422, path
    change = await founder.post(
        b(business, f"/apps/connections/{cid}/tools/api_request"),
        json={"arguments": {"method": "DELETE", "path": "/lists/1"}},
    )
    assert change.json()["code"] == "app_access_denied"  # changing data needs write access, then approval

    bamboo = await founder.put(
        b(business, "/apps/bamboohr/keys"), json={"values": {"subdomain": "acme", "api_key": "bh-key"}}
    )
    bid = bamboo.json()["id"]
    with respx.mock(assert_all_called=False) as mock:
        got = mock.get("https://api.bamboohr.com/api/gateway.php/acme/v1/employees/directory").mock(
            return_value=httpx.Response(200, json={"employees": []})
        )
        await founder.post(
            b(business, f"/apps/connections/{bid}/tools/api_request"),
            json={"arguments": {"method": "GET", "path": "/employees/directory"}},
        )
        assert got.calls and got.calls[0].request.headers["authorization"].startswith("Basic ")


async def test_hub_only_tools_say_how_to_reach_them(founder: Any, business: dict[str, Any]) -> None:
    res = (await founder.post(b(business, "/apps/otter/connect"))).json()
    assert res["connect"] == "bridge" and "Zapier" in res["how"]
    zapier = (await founder.get(b(business, "/apps/zapier"))).json()
    assert zapier["ways_to_connect"] == ["mcp"]
