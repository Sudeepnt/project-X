"""Connecting apps: one-click OAuth (PKCE where the provider supports it), keys for the rest, tokens kept fresh.

Tokens and keys go straight into the vault. The ledger records that an app was connected, changed or used,
never which account or what was read (that can be personal data).
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotConfigured, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.spine.apps.catalog import APPS, PROVIDERS, App, OAuthProvider
from projectx.spine.apps.models import AppConnection, AppOAuthClient
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.settings import Settings

STATE_PURPOSE = "app_oauth"
AI_ACCESS = ("off", "read", "write")


class AppConnectionChanged(EventData):
    app: str
    connection_id: str
    change: str  # connected | reconnected | access_changed | disconnected


class AppUsed(EventData):
    app: str
    action: str
    results: int


register_event("spine.app.connection", "An app was connected, changed or removed", AppConnectionChanged)
register_event("spine.app.used", "The AI read from or acted in a connected app", AppUsed)


class AppProblem(Exception):
    """The app refused or failed; the message is safe to show."""


def app_or_404(key: str) -> App:
    app = APPS.get(key)
    if app is None:
        raise NotFound(f"Unknown app {key!r}")
    return app


# ---------------------------------------------------------------- whose OAuth app


@dataclass(frozen=True)
class Client:
    client_id: str
    client_secret: str
    own: bool


def platform_client(s: Settings, provider: str) -> Client | None:
    cid = s.oauth_client_ids.get(provider)
    secret = s.oauth_client_secrets.get(provider)
    if provider == "google" and not cid:
        cid, secret = s.google_client_id, s.google_client_secret
    if provider == "microsoft" and not cid:
        cid, secret = s.microsoft_client_id, s.microsoft_client_secret
    if cid and secret:
        return Client(cid, secret.get_secret_value(), own=False)
    return None


async def client_for(session: AsyncSession, services: Services, business_id: uuid.UUID, provider: str) -> Client:
    own = await session.scalar(select(AppOAuthClient).where(AppOAuthClient.provider == provider))
    if own is not None:
        secret = await services.vault.borrow(session, business_id, own.secret_id, purpose="oauth", actor="apps")
        return Client(own.client_id, str(secret["client_secret"]), own=True)
    platform = platform_client(services.settings, provider)
    if platform is None:
        title = PROVIDERS[provider].title
        raise NotConfigured(
            f"One-click {title} isn't set up on the platform yet. Add your own {title} OAuth app to connect now.",
            code="oauth_client_missing",
        )
    return platform


async def set_own_client(
    session: AsyncSession,
    services: Services,
    business_id: uuid.UUID,
    provider: str,
    *,
    client_id: str,
    client_secret: str,
) -> AppOAuthClient:
    if provider not in PROVIDERS:
        raise NotFound(f"Unknown provider {provider!r}")
    row = await session.scalar(select(AppOAuthClient).where(AppOAuthClient.provider == provider).with_for_update())
    secret = {"client_secret": client_secret.strip()}
    if row is None:
        secret_id = await services.vault.put(
            session, business_id, kind="api_key", label=f"oauth:{provider}", secret=secret
        )
        row = AppOAuthClient(
            business_id=business_id, provider=provider, client_id=client_id.strip(), secret_id=secret_id
        )
        session.add(row)
    else:
        await services.vault.update(session, business_id, row.secret_id, secret)
        row.client_id = client_id.strip()
    await session.flush()
    return row


async def drop_own_client(session: AsyncSession, services: Services, business_id: uuid.UUID, provider: str) -> None:
    row = await session.scalar(select(AppOAuthClient).where(AppOAuthClient.provider == provider))
    if row is not None:
        await services.vault.delete(session, business_id, row.secret_id)
        await session.delete(row)


# ---------------------------------------------------------------- one click: out and back


def redirect_uri(s: Settings) -> str:
    return f"{s.base_url}/oauth/apps/callback"


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


async def start(
    session: AsyncSession, services: Services, business_id: uuid.UUID, user_id: uuid.UUID, app_key: str
) -> str:
    """The provider's consent page. The person approves there and lands back on the callback, connected."""
    from projectx.spine.identity.service import issue_email_token

    app = app_or_404(app_key)
    if app.provider is None:
        raise ValidationFailed(f"{app.title} connects with keys, not one click", code="app_needs_keys")
    provider = PROVIDERS[app.provider]
    client = await client_for(session, services, business_id, provider.key)
    verifier, challenge = _pkce()
    state = await issue_email_token(
        session,
        user_id=user_id,
        purpose=STATE_PURPOSE,
        ttl=timedelta(minutes=15),
        payload={"business_id": str(business_id), "app": app.key, "verifier": verifier},
    )
    params: dict[str, str] = {
        "client_id": client.client_id,
        "redirect_uri": redirect_uri(services.settings),
        "response_type": "code",
        "state": state,
        **dict(provider.extra),
    }
    if app.scopes:
        params["scope"] = provider.scope_sep.join(app.scopes)
    if provider.pkce:
        params |= {"code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{provider.authorize_url}?{urlencode(params)}"


def _with_expiry(tokens: dict[str, Any], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    out = {k: v for k, v in tokens.items() if k not in ("expires_in", "refresh_token")}
    refresh = tokens.get("refresh_token") or (previous or {}).get("refresh_token")
    if refresh:
        out["refresh_token"] = refresh
    if tokens.get("expires_in"):
        out["expires_at"] = (utcnow() + timedelta(seconds=int(tokens["expires_in"]))).isoformat()
    return out


async def _token_call(
    http: httpx.AsyncClient, provider: OAuthProvider, client: Client, form: dict[str, str]
) -> dict[str, Any]:
    body = dict(form)
    kwargs: dict[str, Any] = {}
    if provider.exchange_auth == "basic":
        kwargs["auth"] = httpx.BasicAuth(client.client_id, client.client_secret)
    else:
        body |= {"client_id": client.client_id, "client_secret": client.client_secret}
    kwargs["json" if provider.exchange_format == "json" else "data"] = body
    res = await http.post(provider.token_url, headers={"Accept": "application/json"}, **kwargs)
    try:
        data: dict[str, Any] = res.json()
    except ValueError:
        data = {}
    if res.status_code >= 400 or data.get("ok") is False or "access_token" not in data:
        raise AppProblem(f"{provider.title} refused: {str(data.get('error') or res.status_code)[:120]}")
    return data


async def finish(services: Services, state: str, code: str) -> tuple[uuid.UUID, AppConnection, str]:
    """Called by the public callback: swap the code for tokens and store the connection."""
    from projectx.spine.identity.service import consume_email_token

    async with services.db.session() as session:
        row = await consume_email_token(session, state, STATE_PURPOSE)
        payload, user_id = dict(row.payload), row.user_id
    if payload.get("kind") == "mcp":  # an MCP server's own sign-in, discovered when connecting
        from projectx.spine.apps.dynamic import finish_mcp

        return await finish_mcp(services, payload, code, user_id)
    business_id = uuid.UUID(payload["business_id"])
    app = app_or_404(payload["app"])
    assert app.provider is not None
    provider = PROVIDERS[app.provider]
    async with services.db.tenant(business_id) as session:
        client = await client_for(session, services, business_id, provider.key)
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(services.settings)}
    if provider.pkce:
        form["code_verifier"] = payload["verifier"]
    tokens = await _token_call(services.http, provider, client, form)
    credentials = _with_expiry(tokens)
    account, safe = await _identify(services.http, app, tokens)
    async with services.db.tenant(business_id) as session:
        connection = await save(
            session,
            services,
            business_id,
            app,
            account=account,
            credentials=credentials,
            settings=safe,
            scopes=list(app.scopes),
            user_id=user_id,
        )
        session.expunge(connection)
    return business_id, connection, app.key


async def _identify(http: httpx.AsyncClient, app: App, tokens: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Which account was connected (shown to the owner so two accounts can be told apart), plus safe details
    some APIs need later (Salesforce's instance, Zoho's region)."""
    token = str(tokens["access_token"])
    bearer = {"Authorization": f"Bearer {token}"}
    safe: dict[str, Any] = {k: tokens[k] for k in ("instance_url", "api_domain", "workspace_id") if k in tokens}
    try:
        if app.provider == "slack":
            team = tokens.get("team") or {}
            safe["team_id"] = team.get("id")
            return str(team.get("name") or "Slack"), safe
        if app.provider == "notion":
            return str(tokens.get("workspace_name") or "Notion"), safe
        url = {
            "google": "https://openidconnect.googleapis.com/v1/userinfo",
            "microsoft": "https://graph.microsoft.com/v1.0/me",
            "github": "https://api.github.com/user",
        }.get(app.provider or "")
        if url:
            res = await http.get(url, headers=bearer)
            if res.status_code < 400:
                me = res.json()
                return str(me.get("email") or me.get("mail") or me.get("userPrincipalName") or me.get("login")), safe
        if app.provider == "dropbox":
            res = await http.post("https://api.dropboxapi.com/2/users/get_current_account", headers=bearer)
            if res.status_code < 400:
                return str(res.json().get("email", "Dropbox")), safe
    except (httpx.HTTPError, ValueError):
        pass
    return app.title, safe


async def save(
    session: AsyncSession,
    services: Services,
    business_id: uuid.UUID,
    app: App,
    *,
    account: str,
    credentials: dict[str, Any],
    settings: dict[str, Any] | None = None,
    scopes: list[str] | None = None,
    user_id: uuid.UUID | None,
) -> AppConnection:
    account = account[:200]
    row = await session.scalar(
        select(AppConnection).where(AppConnection.app == app.key, AppConnection.account == account).with_for_update()
    )
    if row is not None:
        await services.vault.update(session, business_id, row.secret_id, credentials)
        row.status, row.last_error, change = "connected", None, "reconnected"
        row.settings, row.scopes = settings or {}, scopes or []
    else:
        secret_id = await services.vault.put(
            session,
            business_id,
            kind="oauth_token" if app.provider else "api_key",
            label=f"app:{app.key}",
            secret=credentials,
        )
        row = AppConnection(
            business_id=business_id,
            app=app.key,
            account=account,
            secret_id=secret_id,
            settings=settings or {},
            scopes=scopes or [],
            connected_by=user_id,
            ai_access="read",
        )
        session.add(row)
        await session.flush()
        change = "connected"
    await _event(session, business_id, row, change, user_id)
    return row


async def save_keys(
    session: AsyncSession,
    services: Services,
    business_id: uuid.UUID,
    app_key: str,
    values: dict[str, Any],
    *,
    user_id: uuid.UUID,
) -> AppConnection:
    from projectx.spine.integrations.catalog import Tool
    from projectx.spine.integrations.service import clean_values

    app = app_or_404(app_key)
    if app.provider is not None:
        raise ValidationFailed(f"{app.title} connects in one click; use connect instead", code="app_uses_oauth")
    secret_values, safe = clean_values(Tool(app.key, app.title, app.category, app.description, app.fields), values)
    shown = [str(safe[f.name]) for f in app.fields if not f.secret and f.name in safe]
    return await save(
        session,
        services,
        business_id,
        app,
        account=shown[0] if shown else app.title,
        credentials={**secret_values, **{k: v for k, v in safe.items() if not k.endswith("_hint")}},
        settings=safe,
        user_id=user_id,
    )


async def _event(
    session: AsyncSession, business_id: uuid.UUID, row: AppConnection, change: str, user_id: uuid.UUID | None
) -> None:
    await append(
        session,
        business_id=business_id,
        type="spine.app.connection",
        actor=Actor.user(user_id) if user_id else Actor.system("apps"),
        subject=("app_connection", row.id),
        data={"app": row.app, "connection_id": str(row.id), "change": change},
    )


async def get_connection(session: AsyncSession, connection_id: uuid.UUID) -> AppConnection:
    row = await session.get(AppConnection, connection_id)
    if row is None:
        raise NotFound("App connection not found")
    return row


async def set_access(
    session: AsyncSession, business_id: uuid.UUID, connection_id: uuid.UUID, access: str, user_id: uuid.UUID
) -> AppConnection:
    if access not in AI_ACCESS:
        raise ValidationFailed("AI access is off, read or write")
    row = await get_connection(session, connection_id)
    row.ai_access = access
    await _event(session, business_id, row, "access_changed", user_id)
    return row


async def disconnect(
    session: AsyncSession, services: Services, business_id: uuid.UUID, connection_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    row = await get_connection(session, connection_id)
    await _event(session, business_id, row, "disconnected", user_id)
    await services.vault.delete(session, business_id, row.secret_id)
    await session.delete(row)


def connection_view(c: AppConnection) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "app": c.app,
        "account": c.account,
        "status": c.status,
        "ai_access": c.ai_access,
        "settings": c.settings,
        "connected_at": c.created_at.isoformat() if c.created_at else None,
        "last_used_at": c.last_used_at.isoformat() if c.last_used_at else None,
        "last_error": c.last_error,
    }


# ---------------------------------------------------------------- calling a connected app


class AppClient:
    """One connection's credentials and calls; OAuth tokens are refreshed shortly before they expire."""

    def __init__(self, services: Services, business_id: uuid.UUID, connection: AppConnection) -> None:
        self.services, self.business_id = services, business_id
        self.connection_id, self.app = connection.id, APPS[connection.app]
        self.settings = dict(connection.settings)
        self._creds: dict[str, Any] | None = None
        self._secret_id = connection.secret_id

    async def credentials(self) -> dict[str, Any]:
        if self._creds is None:
            async with self.services.db.tenant(self.business_id) as session:
                self._creds = await self.services.vault.borrow(
                    session, self.business_id, self._secret_id, purpose="app call", actor=f"app:{self.app.key}"
                )
        return self._creds

    async def _refresh(self) -> None:
        creds = await self.credentials()
        if not creds.get("refresh_token") or self.app.provider is None:
            await self._mark("error", f"{self.app.title} access expired; reconnect it")
            raise AppProblem(f"{self.app.title} access expired; reconnect it")
        provider = PROVIDERS[self.app.provider]
        async with self.services.db.tenant(self.business_id) as session:
            client = await client_for(session, self.services, self.business_id, provider.key)
        try:
            tokens = await _token_call(
                self.services.http,
                provider,
                client,
                {"grant_type": "refresh_token", "refresh_token": creds["refresh_token"]},
            )
        except AppProblem as exc:
            await self._mark("error", f"{self.app.title} revoked access; reconnect it")
            raise AppProblem(f"{self.app.title} revoked access; reconnect it") from exc
        fresh = {**creds, **_with_expiry(tokens, creds)}
        async with self.services.db.tenant(self.business_id) as session:
            await self.services.vault.update(session, self.business_id, self._secret_id, fresh)
        self._creds = fresh

    async def token(self) -> str:
        creds = await self.credentials()
        expires = creds.get("expires_at")
        if expires and datetime.fromisoformat(expires) - utcnow() < timedelta(minutes=2):
            await self._refresh()
            creds = await self.credentials()
        return str(creds["access_token"])

    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}) or {})
        res: httpx.Response | None = None
        for attempt in (0, 1):
            if attempt:
                await self._refresh()
            headers["Authorization"] = f"Bearer {await self.token()}"
            res = await self.services.http.request(method, url, headers=headers, **kwargs)
            if res.status_code != 401:
                break
        assert res is not None
        if res.status_code == 401:
            await self._mark("error", f"{self.app.title} refused the connection; reconnect it")
            raise AppProblem(f"{self.app.title} refused the connection; reconnect it")
        if res.status_code == 429:
            raise AppProblem(f"{self.app.title} is limiting requests; try again in a minute")
        if res.status_code >= 400:
            raise AppProblem(f"{self.app.title} answered {res.status_code}")
        return res

    async def _mark(self, status: str, error: str) -> None:
        async with self.services.db.tenant(self.business_id) as session:
            row = await session.get(AppConnection, self.connection_id)
            if row is not None:
                row.status, row.last_error = status, error
