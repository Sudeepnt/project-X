"""Connections whose abilities are discovered, not hand-written: MCP servers and APIs described by OpenAPI.

- MCP: the app's own server (or any MCP address the business pastes). Sign-in is discovered from the server and the
  platform registers itself, so for most servers there's nothing to apply for. A server can also take a token.
- API: an OpenAPI or Swagger description (from the catalog, or pasted) plus the business's key.
Either way the connection stores its list of tools; reads run at once, writes become decision cards.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.apps import catalog, mcp, openapi
from projectx.spine.apps.models import AppConnection
from projectx.spine.apps.net import check_address, guarded_client

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.spine.tenancy.models import Business

MAX_SPEC_BYTES = 12_000_000


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def _app(app_key: str | None, fallback: str) -> catalog.App:
    from projectx.spine.apps.service import app_or_404

    return app_or_404(app_key or fallback)


# ---------------------------------------------------------------- MCP


async def connect_mcp(
    session: AsyncSession,
    services: Services,
    business: Business,
    user_id: uuid.UUID,
    *,
    app_key: str | None,
    url: str | None,
    token: str | None = None,
) -> dict[str, Any]:
    """Returns {"connect": "oauth", "url": ...} to sign in, or {"connect": "done", "connection": ...}."""
    from projectx.spine.apps.service import redirect_uri, save
    from projectx.spine.identity.service import issue_email_token

    app = _app(app_key, "custom_mcp")
    server_url = check_address((url or app.mcp_url or "").strip())
    if not server_url or server_url == "https://":
        raise ValidationFailed("Give the MCP server's address")
    async with guarded_client() as http:
        probe = mcp.Session(server_url, http, token=token)
        try:
            info = await probe.open()
            tools = await probe.tools()
        except mcp.NeedsAuth as needed:
            if token:
                raise ValidationFailed("The server refused that token") from needed
            server = await mcp.discover(http, server_url, needed.resource_metadata)
            client = await mcp.register(http, server, redirect_uri(services.settings))
            verifier, challenge = _pkce()
            state = await issue_email_token(
                session,
                user_id=user_id,
                purpose="app_oauth",
                ttl=timedelta(minutes=15),
                payload={
                    "kind": "mcp",
                    "business_id": str(business.id),
                    "app": app.key,
                    "url": server_url,
                    "verifier": verifier,
                    "client_id": client["client_id"],
                    "client_secret": client.get("client_secret"),
                    "token_endpoint": server.token_endpoint,
                },
            )
            params = {
                "response_type": "code",
                "client_id": client["client_id"],
                "state": state,
                "redirect_uri": redirect_uri(services.settings),
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "resource": server_url,
            }
            if server.scopes:
                params["scope"] = " ".join(server.scopes)
            return {"connect": "oauth", "url": f"{server.authorization_endpoint}?{urlencode(params)}"}
        except mcp.McpError as exc:
            raise ValidationFailed(f"Couldn't reach that MCP server: {exc}") from exc
        finally:
            await probe.close()
    name = str((info.get("serverInfo") or {}).get("name") or app.title)
    row = await save(
        session,
        services,
        business.id,
        app,
        account=name,
        user_id=user_id,
        credentials={"access_token": token} if token else {"none": True},
        settings={"mcp_url": server_url, "tools": [t.as_dict() for t in tools], "tools_at": utcnow().isoformat()},
    )
    return {"connect": "done", "connection_id": str(row.id)}


async def finish_mcp(
    services: Services, payload: dict[str, Any], code: str, user_id: uuid.UUID | None
) -> tuple[uuid.UUID, AppConnection, str]:
    from projectx.spine.apps.service import redirect_uri, save

    business_id = uuid.UUID(payload["business_id"])
    app = _app(payload.get("app"), "custom_mcp")
    async with guarded_client() as http:
        tokens = await mcp.token_call(
            http,
            payload["token_endpoint"],
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri(services.settings),
                "client_id": payload["client_id"],
                "code_verifier": payload["verifier"],
                "resource": payload["url"],
            },
            payload.get("client_secret"),
        )
        async with mcp.Session(payload["url"], http, token=tokens["access_token"]) as live:
            info = await live.open()
            tools = await live.tools()
    credentials = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token"),
        "expires_at": (utcnow() + timedelta(seconds=int(tokens["expires_in"]))).isoformat()
        if tokens.get("expires_in")
        else None,
        "client_id": payload["client_id"],
        "client_secret": payload.get("client_secret"),
        "token_endpoint": payload["token_endpoint"],
    }
    name = str((info.get("serverInfo") or {}).get("name") or app.title)
    async with services.db.tenant(business_id) as session:
        row = await save(
            session,
            services,
            business_id,
            app,
            account=name,
            credentials=credentials,
            settings={
                "mcp_url": payload["url"],
                "tools": [t.as_dict() for t in tools],
                "tools_at": utcnow().isoformat(),
            },
            user_id=user_id,
        )
        session.expunge(row)
    return business_id, row, app.key


async def _mcp_token(services: Services, business_id: uuid.UUID, row: AppConnection) -> str | None:
    async with services.db.tenant(business_id) as session:
        creds = await services.vault.borrow(
            session, business_id, row.secret_id, purpose="mcp call", actor=f"app:{row.app}"
        )
    if creds.get("none"):
        return None
    expires = creds.get("expires_at")
    if expires and creds.get("refresh_token") and datetime.fromisoformat(expires) - utcnow() < timedelta(minutes=2):
        async with guarded_client() as http:
            fresh = await mcp.token_call(
                http,
                creds["token_endpoint"],
                {
                    "grant_type": "refresh_token",
                    "refresh_token": creds["refresh_token"],
                    "client_id": creds["client_id"],
                    "resource": row.settings.get("mcp_url", ""),
                },
                creds.get("client_secret"),
            )
        creds |= {
            "access_token": fresh["access_token"],
            "refresh_token": fresh.get("refresh_token") or creds["refresh_token"],
            "expires_at": (utcnow() + timedelta(seconds=int(fresh.get("expires_in") or 3600))).isoformat(),
        }
        async with services.db.tenant(business_id) as session:
            await services.vault.update(session, business_id, row.secret_id, creds)
    return str(creds.get("access_token") or "") or None


# ---------------------------------------------------------------- APIs described by OpenAPI


async def _load_spec(spec_url: str | None, spec_text: str | None) -> dict[str, Any]:
    if spec_text:
        raw = spec_text
    elif spec_url:
        async with guarded_client() as http:
            res = await http.get(check_address(spec_url))
        if res.status_code >= 400:
            raise ValidationFailed(f"Couldn't read the API description ({res.status_code})")
        if len(res.content) > MAX_SPEC_BYTES:
            raise ValidationFailed("The API description is too large; paste the part you need")
        raw = res.text
    else:
        raise ValidationFailed("Give the API description's address or paste it")
    try:
        spec = json.loads(raw)
    except ValueError:
        try:
            spec = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise ValidationFailed("The API description isn't valid JSON or YAML") from exc
    if not isinstance(spec, dict):
        raise ValidationFailed("That isn't an API description")
    return spec


async def connect_api(
    session: AsyncSession,
    services: Services,
    business: Business,
    user_id: uuid.UUID,
    *,
    app_key: str | None,
    spec_url: str | None,
    spec_text: str | None,
    base_url: str | None,
    auth: dict[str, Any],
    secrets_in: dict[str, Any],
    only_tags: list[str] | None,
) -> AppConnection:
    from projectx.spine.apps.service import save

    app = _app(app_key, "custom_api")
    api = app.api or {}
    spec = await _load_spec(spec_url or api.get("openapi_url"), spec_text)
    ops = openapi.operations(spec, only_tags=set(only_tags) if only_tags else None)
    if not ops:
        raise ValidationFailed("No operations found in that API description")
    base = check_address((base_url or api.get("base") or openapi.base_url(spec, spec_url) or "").rstrip("/"))
    kind = auth.get("kind") or api.get("auth", "bearer")
    if kind not in ("bearer", "header", "query", "basic", "none"):
        raise ValidationFailed("Auth is bearer, header, query, basic or none")
    title = str((spec.get("info") or {}).get("title") or app.title)[:200]
    return await save(
        session,
        services,
        business.id,
        app,
        account=title,
        user_id=user_id,
        credentials={k: v for k, v in secrets_in.items() if v} or {"none": True},
        settings={
            "api": {"base": base, "auth": {"kind": kind, "name": auth.get("name") or api.get("auth_name")}},
            "tools": [{**o, "input_schema": {"params": o["params"], "body": o["body"]}} for o in ops],
            "tools_at": utcnow().isoformat(),
        },
    )


# ---------------------------------------------------------------- calling


def tool_of(row: AppConnection, name: str) -> dict[str, Any]:
    tool = next((t for t in connection_tools(row) if t.get("name") == name), None)
    if tool is None:
        raise ValidationFailed(f"{row.account} has no tool {name!r}")
    return dict(tool)


async def call(
    services: Services, business_id: uuid.UUID, row: AppConnection, name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    if name == "api_request" and not row.settings.get("tools"):
        return await call_api_request(services, business_id, row, arguments)
    tool = tool_of(row, name)
    if row.settings.get("mcp_url"):
        token = await _mcp_token(services, business_id, row)
        async with guarded_client() as http:
            try:
                async with mcp.Session(row.settings["mcp_url"], http, token=token) as live:
                    await live.open()
                    return await live.call(name, arguments)
            except mcp.McpError as exc:
                raise ValidationFailed(f"{row.account}: {exc}") from exc
    api = row.settings.get("api")
    if not api:
        raise ValidationFailed("This connection has no tools")
    async with services.db.tenant(business_id) as session:
        creds = await services.vault.borrow(
            session, business_id, row.secret_id, purpose="api call", actor=f"app:{row.app}"
        )
    method, url, kwargs = openapi.build_request(tool, api["base"], arguments)
    headers, query, basic = openapi.auth_headers(api.get("auth") or {}, creds)
    kwargs["headers"] = {**kwargs["headers"], **headers}
    kwargs["params"] = {**kwargs["params"], **query}
    if basic is not None:
        kwargs["auth"] = basic
    async with guarded_client() as http:
        res = await http.request(method, check_address(url), **kwargs)
    try:
        body: Any = res.json()
    except ValueError:
        body = res.text[:40_000]
    return {
        "is_error": res.status_code >= 400,
        "status": res.status_code,
        "text": json.dumps(body)[:40_000] if not isinstance(body, str) else body,
    }


async def refresh_tools(services: Services, business_id: uuid.UUID, row: AppConnection) -> list[dict[str, Any]]:
    if not row.settings.get("mcp_url"):
        return list(row.settings.get("tools", []))
    token = await _mcp_token(services, business_id, row)
    async with guarded_client() as http, mcp.Session(row.settings["mcp_url"], http, token=token) as live:
        await live.open()
        tools = [t.as_dict() for t in await live.tools()]
    async with services.db.tenant(business_id) as session:
        fresh = await session.get(AppConnection, row.id, with_for_update=True)
        if fresh is not None:
            fresh.settings = {**fresh.settings, "tools": tools, "tools_at": utcnow().isoformat()}
    return tools


# ---------------------------------------------------------------- the generic request tool


API_REQUEST = {
    "name": "api_request",
    "description": "Call this app's API directly. GET reads at once; any other method changes data and waits for "
    "approval. Use paths from the app's API documentation, relative to its base address.",
    "input_schema": {
        "type": "object",
        "required": ["method", "path"],
        "properties": {
            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
            "path": {"type": "string", "description": "e.g. /contacts?limit=10"},
            "query": {"type": "object"},
            "body": {"type": "object"},
        },
    },
    "read_only": None,  # decided by the method
    "destructive": False,
}


def connection_tools(row: AppConnection) -> list[dict[str, Any]]:
    """What the AI can call on this connection: an MCP server's or API description's tools, else a request tool
    on the app's own API."""
    tools = list(row.settings.get("tools") or [])
    if tools:
        return tools
    app = catalog.APPS.get(row.app)
    return [API_REQUEST] if app is not None and (app.api or {}).get("base") else []


def is_read(tool: dict[str, Any], arguments: dict[str, Any]) -> bool:
    if tool["name"] == "api_request":
        return str(arguments.get("method", "GET")).upper() in ("GET", "HEAD")
    return bool(tool.get("read_only"))


def _words(text: str, values: dict[str, Any]) -> str:
    """The text with this connection's own details in it: {company}, {shop}, {api_domain}…"""

    def one(m: re.Match[str]) -> str:
        value = str(values.get(m.group(1)) or "").strip().rstrip("/")
        if not value:
            raise ValidationFailed(f"This connection is missing {m.group(1)}")
        return value

    return re.sub(r"\{(\w+)\}", one, text)


def _fill(base: str, values: dict[str, Any]) -> str:
    filled = _words(base, values)
    return filled if filled.startswith("http") else f"https://{filled}"


def _auth_for(app: catalog.App, creds: dict[str, Any]) -> tuple[dict[str, str], dict[str, str], Any]:
    import httpx

    api = app.api or {}
    kind = api.get("auth", "bearer")
    key = str(creds.get(api.get("secret") or "api_key") or creds.get("access_token") or creds.get("api_key") or "")
    Auth = tuple[dict[str, str], dict[str, str], Any]
    special: dict[str, Callable[[], Auth]] = {
        "trello": lambda: ({}, {"key": str(creds.get("api_key", "")), "token": str(creds.get("token", ""))}, None),
        "zendesk": lambda: (
            {},
            {},
            httpx.BasicAuth(f"{creds.get('email', '')}/token", str(creds.get("api_token", ""))),
        ),
        "woo": lambda: ({}, {}, httpx.BasicAuth(str(creds.get("key", "")), str(creds.get("secret", "")))),
        "wordpress": lambda: (
            {},
            {},
            httpx.BasicAuth(str(creds.get("username", "")), str(creds.get("app_password", ""))),
        ),
        "basic_user": lambda: ({}, {}, httpx.BasicAuth(str(creds.get("username", "")), str(creds.get("password", "")))),
        "basic": lambda: ({}, {}, httpx.BasicAuth(key, "")),
        "query": lambda: ({}, {str(api.get("auth_name") or "api_key"): key}, None),
        "header": lambda: ({str(api.get("auth_name") or "X-API-Key"): f"{api.get('prefix', '')}{key}"}, {}, None),
    }
    if kind in special:
        return special[kind]()
    return {"Authorization": f"Bearer {key}"}, {}, None


async def call_api_request(
    services: Services, business_id: uuid.UUID, row: AppConnection, arguments: dict[str, Any]
) -> dict[str, Any]:
    from projectx.spine.apps.service import AppClient

    app = catalog.APPS[row.app]
    method = str(arguments.get("method", "GET")).upper()
    path = str(arguments.get("path") or "")
    if not path.startswith("/") or ".." in path or "://" in path:
        raise ValidationFailed("The path must start with / and stay on this app's API")
    kwargs: dict[str, Any] = {"params": arguments.get("query") or {}}
    if arguments.get("body") is not None and method not in ("GET", "HEAD"):
        kwargs["json"] = arguments["body"]
    if app.provider:  # OAuth apps: the client adds the token and refreshes it
        client = AppClient(services, business_id, row)
        api = app.api or {}
        base = _fill(api.get("base", ""), row.settings)
        fixed = {k: {n: _words(v, row.settings) for n, v in (api.get(k) or {}).items()} for k in ("headers", "query")}
        kwargs["headers"] = {"Accept": "application/json", **fixed["headers"]}
        kwargs["params"] = {**kwargs["params"], **fixed["query"]}
        try:
            res = await client.request(method, check_address(base.rstrip("/") + path), **kwargs)
        except Exception as exc:
            raise ValidationFailed(str(exc)) from exc
    else:
        async with services.db.tenant(business_id) as session:
            creds = await services.vault.borrow(
                session, business_id, row.secret_id, purpose="api call", actor=f"app:{row.app}"
            )
        base = _fill(app.api["base"], {**row.settings, **creds})  # type: ignore[index]
        headers, query, basic = _auth_for(app, creds)
        kwargs["params"] = {**kwargs["params"], **query}
        kwargs["headers"] = headers
        if basic is not None:
            kwargs["auth"] = basic
        async with guarded_client() as http:
            res = await http.request(method, check_address(base.rstrip("/") + path), **kwargs)
    try:
        body: Any = res.json()
    except ValueError:
        body = res.text[:40_000]
    return {
        "is_error": res.status_code >= 400,
        "status": res.status_code,
        "text": body if isinstance(body, str) else json.dumps(body)[:40_000],
    }
