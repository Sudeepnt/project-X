"""Apps: the tools a company already uses, connected in one click, so its AI can read from and work in them."""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import ValidationFailed
from projectx.services import Services
from projectx.spine.apps import actions as app_actions
from projectx.spine.apps import service as apps
from projectx.spine.apps.catalog import APPS, CATEGORIES, PROVIDERS, App
from projectx.spine.apps.models import AppConnection, AppOAuthClient

log = structlog.get_logger("apps")
router = APIRouter(prefix="/api/v1/b/{business_id}/apps", tags=["apps"])
public_router = APIRouter(tags=["apps"])


def _app_view(app: App, connections: list[AppConnection], own: set[str], services: Services) -> dict[str, Any]:
    ready = app.provider is None or app.provider in own or apps.platform_client(services.settings, app.provider)
    return {
        "key": app.key,
        "title": app.title,
        "category": app.category,
        "description": app.description,
        "connect": app.connect,  # oauth: one click | keys: a short form
        "provider": app.provider,
        "one_click_ready": bool(ready),
        "uses_own_oauth_app": app.provider in own if app.provider else False,
        "fields": [
            {"name": f.name, "label": f.label, "secret": f.secret, "required": f.required, "hint": f.hint}
            for f in app.fields
        ],
        "ai_actions": [
            {"key": a.key, "title": a.title, "kind": a.kind} for a in app_actions.all_actions() if a.app == app.key
        ],
        "connections": [apps.connection_view(c) for c in connections if c.app == app.key],
        "ways_to_connect": [
            w
            for w, ok in (
                ("oauth", bool(app.provider)),
                ("mcp", bool(app.mcp_url or app.mcp_paste or app.key == "custom_mcp")),
                ("keys", bool(app.fields)),
                ("api", app.key == "custom_api" or bool((app.api or {}).get("openapi_url"))),
                ("bridge", app.bridge),
            )
            if ok
        ],
        "mcp_url": app.mcp_url,
        "generic_api": bool((app.api or {}).get("base")),
    }


async def _state(ctx: BusinessDep) -> tuple[list[AppConnection], set[str]]:
    connections = list((await ctx.session.execute(select(AppConnection).order_by(AppConnection.created_at))).scalars())
    own = set((await ctx.session.execute(select(AppOAuthClient.provider))).scalars())
    return connections, own


@router.get("")
async def list_apps(ctx: BusinessDep, category: str | None = None) -> dict[str, Any]:
    connections, own = await _state(ctx)
    items = [
        _app_view(a, connections, own, ctx.services)
        for a in sorted(APPS.values(), key=lambda a: (CATEGORIES.index(a.category), a.title))
        if category is None or a.category == category
    ]
    return {"categories": list(CATEGORIES), "items": items, "connected": sum(1 for i in items if i["connections"])}


@router.get("/actions")
async def available_actions(ctx: BusinessDep) -> dict[str, Any]:
    """What the AI can do right now: actions of connected apps it has access to."""
    connections, _ = await _state(ctx)
    live = {c.app: c.ai_access for c in connections if c.status == "connected" and c.ai_access != "off"}
    return {
        "items": [
            {
                "key": a.key,
                "app": a.app,
                "title": a.title,
                "kind": a.kind,
                "params": a.params.model_json_schema(),
                "needs_approval": a.kind == "write",
                "allowed": a.kind == "read" or live[a.app] == "write",
            }
            for a in app_actions.all_actions()
            if a.app in live
        ]
    }


@router.get("/oauth-clients")
async def oauth_clients(ctx: BusinessDep) -> dict[str, Any]:
    """Per provider: is one click ready through the platform's OAuth app, or the business's own?"""
    _, own = await _state(ctx)
    return {
        "redirect_uri": apps.redirect_uri(ctx.services.settings),
        "items": [
            {
                "provider": p.key,
                "title": p.title,
                "own": p.key in own,
                "platform": apps.platform_client(ctx.services.settings, p.key) is not None,
                "apps": [a.key for a in APPS.values() if a.provider == p.key],
            }
            for p in PROVIDERS.values()
        ],
    }


class ClientIn(BaseModel):
    client_id: str = Field(min_length=3, max_length=300)
    client_secret: str = Field(min_length=3, max_length=500)


@router.put("/oauth-clients/{provider}")
async def use_own_client(provider: str, body: ClientIn, ctx: OwnerDep) -> dict[str, Any]:
    """Use the business's own OAuth app for a provider (register the redirect URI shown in the list there)."""
    await apps.set_own_client(
        ctx.session, ctx.services, ctx.business_id, provider, client_id=body.client_id, client_secret=body.client_secret
    )
    return {"provider": provider, "own": True}


@router.delete("/oauth-clients/{provider}", status_code=204)
async def drop_own_client(provider: str, ctx: OwnerDep) -> None:
    await apps.drop_own_client(ctx.session, ctx.services, ctx.business_id, provider)


@router.get("/{app_key}")
async def get_app(app_key: str, ctx: BusinessDep) -> dict[str, Any]:
    connections, own = await _state(ctx)
    return _app_view(apps.app_or_404(app_key), connections, own, ctx.services)


class ConnectIn(BaseModel):
    via: str | None = Field(default=None, pattern="^(oauth|mcp)$")
    url: str | None = Field(default=None, max_length=500, description="An MCP server's address (custom or personal)")
    token: str | None = Field(default=None, max_length=4000, description="For MCP servers that take a token")
    write: bool = Field(default=False, description="Also allow writing, to keep an accounting app up to date")


@router.post("/{app_key}/connect")
async def connect(app_key: str, ctx: OwnerDep, body: ConnectIn | None = None) -> dict[str, Any]:
    """One click: returns the sign-in page to open. MCP apps sign in through their own server (no app to apply for);
    keys apps answer with the fields to fill in; hub apps say how to reach them."""
    from projectx.spine.apps import dynamic

    body = body or ConnectIn()
    app = apps.app_or_404(app_key)
    if body.via == "mcp" or (body.via is None and app.connect == "mcp") or app.key == "custom_mcp":
        return await dynamic.connect_mcp(
            ctx.session, ctx.services, ctx.business, ctx.user.id, app_key=app.key, url=body.url, token=body.token
        )
    if app.connect == "bridge":
        return {
            "connect": "bridge",
            "how": "Connect Zapier, Make, Pipedream or n8n (one connection reaches "
            f"thousands of apps), then use {app.title} there. A direct connector can be added later.",
        }
    if app.key == "custom_api":
        return {"connect": "api", "submit": "PUT /apps/custom_api/api"}
    if app.provider is None:
        return {
            "connect": "keys",
            "fields": _app_view(app, [], set(), ctx.services)["fields"],
            "submit": f"PUT /apps/{app.key}/keys",
        }
    return {
        "connect": "oauth",
        "url": await apps.start(ctx.session, ctx.services, ctx.business_id, ctx.user.id, app.key, write=body.write),
    }


class KeysIn(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


@router.put("/{app_key}/keys")
async def connect_with_keys(app_key: str, body: KeysIn, ctx: OwnerDep) -> dict[str, Any]:
    row = await apps.save_keys(ctx.session, ctx.services, ctx.business_id, app_key, body.values, user_id=ctx.user.id)
    return apps.connection_view(row)


class AccessIn(BaseModel):
    ai_access: str = Field(pattern="^(off|read|write)$")


@router.patch("/connections/{connection_id}")
async def change_access(connection_id: uuid.UUID, body: AccessIn, ctx: OwnerDep) -> dict[str, Any]:
    row = await apps.set_access(ctx.session, ctx.business_id, connection_id, body.ai_access, ctx.user.id)
    return apps.connection_view(row)


@router.delete("/connections/{connection_id}", status_code=204)
async def disconnect(connection_id: uuid.UUID, ctx: OwnerDep) -> None:
    await apps.disconnect(ctx.session, ctx.services, ctx.business_id, connection_id, ctx.user.id)


class RunIn(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)
    connection_id: uuid.UUID | None = None


@router.post("/actions/{action_key}")
async def run_action(action_key: str, body: RunIn, ctx: EditorDep) -> dict[str, Any]:
    """Run one action now. Reads return results; writes return a decision card waiting for approval."""
    return await app_actions.run(
        ctx.services, ctx.business_id, action_key, body.params, connection_id=body.connection_id, requested_by="person"
    )


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=300)


@router.post("/search")
async def search(body: SearchIn, ctx: EditorDep) -> dict[str, Any]:
    """Search every connected app the AI may read, at once."""
    return await app_actions.search_everywhere(ctx.services, ctx.business_id, body.query)


@public_router.get("/oauth/apps/callback", include_in_schema=False)
async def callback(request: Request) -> RedirectResponse:
    services: Services = request.app.state.services
    back = f"{services.settings.web_url}/settings/apps"
    code, state = request.query_params.get("code"), request.query_params.get("state")
    if request.query_params.get("error") or not code or not state:
        return RedirectResponse(f"{back}?error=denied", status_code=303)
    try:
        _, _, app_key = await apps.finish(services, state, code, dict(request.query_params))
    except ValidationFailed:
        return RedirectResponse(f"{back}?error=expired", status_code=303)
    except Exception:
        log.warning("apps.connect_failed", exc_info=True)
        return RedirectResponse(f"{back}?error=connect_failed", status_code=303)
    return RedirectResponse(f"{back}?connected={app_key}", status_code=303)


class ApiIn(BaseModel):
    spec_url: str | None = Field(default=None, max_length=1000)
    spec_text: str | None = Field(default=None, max_length=12_000_000)
    base_url: str | None = Field(default=None, max_length=500)
    auth: dict[str, Any] = Field(default_factory=lambda: {"kind": "bearer"})
    secrets: dict[str, Any] = Field(default_factory=dict)
    only_tags: list[str] | None = None


@router.put("/{app_key}/api")
async def connect_api(app_key: str, body: ApiIn, ctx: OwnerDep) -> dict[str, Any]:
    """Any API with an OpenAPI or Swagger description: every operation becomes a tool (reads now, writes wait)."""
    from projectx.spine.apps import dynamic

    row = await dynamic.connect_api(
        ctx.session,
        ctx.services,
        ctx.business,
        ctx.user.id,
        app_key=app_key,
        spec_url=body.spec_url,
        spec_text=body.spec_text,
        base_url=body.base_url,
        auth=body.auth,
        secrets_in=body.secrets,
        only_tags=body.only_tags,
    )
    return {**apps.connection_view(row), "tools": len(row.settings.get("tools", []))}


@router.get("/connections/{connection_id}/tools")
async def connection_tools(connection_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    from projectx.spine.apps import dynamic

    row = await apps.get_connection(ctx.session, connection_id)
    tools = dynamic.connection_tools(row)
    return {
        "connection_id": str(row.id),
        "account": row.account,
        "tools": [
            {**t, "needs_approval": None if t.get("read_only") is None else not t.get("read_only")} for t in tools
        ],
    }


@router.post("/connections/{connection_id}/tools/refresh")
async def refresh_tools(connection_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    from projectx.spine.apps import dynamic

    row = await apps.get_connection(ctx.session, connection_id)
    return {"tools": len(await dynamic.refresh_tools(ctx.services, ctx.business_id, row))}


class ToolIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.post("/connections/{connection_id}/tools/{name}")
async def call_tool(connection_id: uuid.UUID, name: str, body: ToolIn, ctx: EditorDep) -> dict[str, Any]:
    """Run one tool: reads return results now; anything that changes data returns a decision card."""
    return await app_actions.run_tool(
        ctx.services, ctx.business_id, connection_id, name, body.arguments, requested_by="person"
    )
