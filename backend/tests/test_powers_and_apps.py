"""GTM powers (switchable parts with their settings and connections) and apps (tools connected in one click that
the AI can read from and, with approval, act in)."""

from __future__ import annotations

import json
import re
import uuid
from datetime import timedelta
from typing import Any

import httpx
import respx
from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.apps import catalog
from projectx.spine.apps import service as apps
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent

DRIVE = "https://www.googleapis.com/drive/v3/files"


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


def _route_exists(app: Any, method: str, path: str) -> bool:
    for template, ops in app.openapi()["paths"].items():
        pattern = "^" + re.sub(r"\{[^}]+\}", "[^/]+", template) + "$"
        if re.match(pattern, path) and method.lower() in ops:
            return True
    return False


# ---------------------------------------------------------------- powers


async def test_powers_list_their_state_settings_and_what_to_connect(
    app: Any, founder: Any, business: dict[str, Any]
) -> None:
    res = await founder.get(b(business, "/gtm/powers"))
    assert res.status_code == 200, res.text
    items = {p["key"]: p for p in res.json()["items"]}
    assert len(items) == 14 and {"content", "publishing", "ads", "crm", "sequences", "newsletter"} <= set(items)
    assert items["publishing"]["status"] == "needs_setup" and items["publishing"]["missing"] == ["A social account"]
    assert items["compliance"]["can_turn_off"] is False
    crm = items["crm"]["settings"]
    assert {k: crm[0][k] for k in ("path", "type", "value")} == {"path": "mql_threshold", "type": "int", "value": 50}
    # Every endpoint and every connect hint points at a route that exists.
    for p in items.values():
        for path in p["endpoints"]:
            assert any(t.startswith(f"/api/v1/b/{{business_id}}{path}") for t in app.openapi()["paths"]), path
        for need in p["needs"]:
            for option in need["options"]:
                assert _route_exists(app, option["method"], b(business, option["path"])), option

    await founder.post(b(business, "/gtm/channels/practice"), json={"platform": "linkedin", "followers": 100})
    publishing = (await founder.get(b(business, "/gtm/powers/publishing"))).json()
    assert publishing["status"] == "ready" and publishing["needs"][0]["connected"] == ["linkedin"]


async def test_changing_a_power_validates_everything_first(founder: Any, business: dict[str, Any]) -> None:
    url = b(business, "/gtm/powers/newsletter")
    res = await founder.patch(url, json={"enabled": True, "settings": {"newsletter.send_hour": 8}})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["enabled"] is True
    assert {s["path"]: s["value"] for s in body["settings"]}["newsletter.send_hour"] == 8
    bad = await founder.patch(
        url, json={"enabled": False, "settings": {"newsletter.send_hour": 30, "newsletter.double_opt_in": False}}
    )
    assert bad.status_code == 422 and "between 0 and 23" in bad.text
    after = (await founder.get(url)).json()  # nothing changed, not even the valid half
    assert (
        after["enabled"] is True
        and {s["path"]: s["value"] for s in after["settings"]}["newsletter.double_opt_in"] is True
    )
    assert (await founder.patch(url, json={"settings": {"nope": 1}})).status_code == 422
    assert (await founder.patch(b(business, "/gtm/powers/crm"), json={"enabled": False})).status_code == 422
    hours = await founder.patch(
        b(business, "/gtm/powers/publishing"), json={"settings": {"posting_hours.default": [18, 9, 9]}}
    )
    assert {s["path"]: s["value"] for s in hours.json()["settings"]}["posting_hours.default"] == [9, 18]


async def test_a_power_turned_off_stops_its_work(services: Services, founder: Any, business: dict[str, Any]) -> None:
    from projectx.modules.gtm.cycles import daily_cycle

    bid = uuid.UUID(business["id"])
    for key in ("sequences", "newsletter", "content"):
        res = await founder.patch(b(business, f"/gtm/powers/{key}"), json={"enabled": False})
        assert res.status_code == 200 and res.json()["status"] == "off", res.text
    email = f"sub-{uuid.uuid4().hex[:6]}@example.com"
    await founder.post(
        b(business, "/gtm/contacts"),
        json={
            "email": email,
            "stage": "subscriber",
            "consent": {"channel": "email", "purpose": "newsletter", "evidence": "signup form"},
        },
    )
    await Worker(services).run_until_idle()
    async with services.db.session() as s:
        await enqueue(s, "gtm.process_sequences", business_id=bid)
    await Worker(services).run_until_idle()
    assert not [m for m in services.sent_emails if m["to"] == email]  # type: ignore[attr-defined]

    await daily_cycle(services, bid)
    async with services.db.session() as s:
        kinds = set((await s.execute(select(Job.kind).where(Job.business_id == bid))).scalars())
    assert "gtm.build_newsletter" not in kinds and "gtm.plan_content" not in kinds

    await founder.patch(b(business, "/gtm/powers/sequences"), json={"enabled": True})
    async with services.db.session() as s:
        await enqueue(s, "gtm.process_sequences", business_id=bid)
    await Worker(services).run_until_idle()
    assert [m for m in services.sent_emails if m["to"] == email]  # type: ignore[attr-defined]


# ---------------------------------------------------------------- apps


async def _own_google(founder: Any, business: dict[str, Any]) -> None:
    res = await founder.put(
        b(business, "/apps/oauth-clients/google"),
        json={"client_id": "own-google-client", "client_secret": "own-google-secret"},
    )
    assert res.status_code == 200, res.text


async def _connect_drive(client: httpx.AsyncClient, founder: Any, business: dict[str, Any]) -> str:
    return (await _connect_drive_state(client, founder, business))[0]


async def _connect_drive_state(client: httpx.AsyncClient, founder: Any, business: dict[str, Any]) -> tuple[str, str]:
    await _own_google(founder, business)
    start = (await founder.post(b(business, "/apps/google_drive/connect"))).json()
    url = httpx.URL(start["url"])
    with respx.mock(assert_all_called=False) as mock:
        token = mock.post("https://oauth2.googleapis.com/token").mock(
            return_value=httpx.Response(
                200, json={"access_token": "tok-drive-access", "refresh_token": "tok-drive-refresh", "expires_in": 3600}
            )
        )
        mock.get("https://openidconnect.googleapis.com/v1/userinfo").mock(
            return_value=httpx.Response(200, json={"email": "ada@acme.example"})
        )
        res = await client.get(f"/oauth/apps/callback?code=c1&state={url.params['state']}", follow_redirects=False)
        assert res.status_code == 303 and "connected=google_drive" in res.headers["location"], res.headers
        sent = dict(httpx.QueryParams(token.calls[0].request.content.decode()))
        assert sent["client_id"] == "own-google-client" and sent["code_verifier"]
    apps_list = (await founder.get(b(business, "/apps"))).json()
    drive = next(a for a in apps_list["items"] if a["key"] == "google_drive")
    return str(drive["connections"][0]["id"]), url.params["state"]


async def test_the_catalog_lists_the_tools_companies_use(founder: Any, business: dict[str, Any]) -> None:
    body = (await founder.get(b(business, "/apps"))).json()
    keys = {a["key"] for a in body["items"]}
    assert len(keys) >= 50
    assert {"google_drive", "notion", "slack", "hubspot", "quickbooks", "shopify", "jira", "dropbox"} <= keys
    assert all(a["category"] in body["categories"] for a in body["items"])
    for app in catalog.APPS.values():
        assert app.provider is None or app.provider in catalog.PROVIDERS, app.key
        assert app.connect in ("oauth", "mcp", "keys", "api", "bridge", "custom"), f"{app.key} has no way to connect"
    drive = next(a for a in body["items"] if a["key"] == "google_drive")
    assert drive["connect"] == "oauth" and not drive["one_click_ready"]
    assert {a["key"] for a in drive["ai_actions"]} == {"google_drive.search", "google_drive.read"}
    res = await founder.post(b(business, "/apps/slack/connect"))
    assert res.status_code >= 400 and res.json()["code"] == "oauth_client_missing"
    keys_app = (await founder.post(b(business, "/apps/shopify/connect"))).json()
    assert keys_app["connect"] == "keys" and keys_app["submit"] == "PUT /apps/shopify/keys"


async def test_one_click_connect_with_pkce_and_tokens_kept_out_of_sight(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    await _own_google(founder, business)
    start = (await founder.post(b(business, "/apps/google_drive/connect"))).json()
    url = httpx.URL(start["url"])
    assert url.host == "accounts.google.com" and url.params["code_challenge_method"] == "S256"
    assert "drive.readonly" in url.params["scope"] and url.params["client_id"] == "own-google-client"
    assert url.params["redirect_uri"].endswith("/oauth/apps/callback")
    connection_id, used = await _connect_drive_state(client, founder, business)
    listed = (await founder.get(b(business, "/apps/google_drive"))).json()
    assert listed["connections"][0]["account"] == "ada@acme.example" and listed["uses_own_oauth_app"]
    assert "tok-drive" not in json.dumps(listed) and "own-google-secret" not in json.dumps(listed)
    with respx.mock(assert_all_called=False):  # nothing may reach a real provider
        replay = await client.get(f"/oauth/apps/callback?code=c&state={used}", follow_redirects=False)
    assert "error=expired" in replay.headers["location"]
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        changes = await s.execute(select(LedgerEvent.data).where(LedgerEvent.type == "spine.app.connection"))
        data = [d for d in changes.scalars() if d.get("connection_id") == connection_id]
    assert data and "ada@acme.example" not in json.dumps(data)  # no personal data in the ledger


async def test_the_ai_searches_and_reads_drive(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    await _connect_drive(client, founder, business)
    with respx.mock(assert_all_called=False) as mock:
        search = mock.get(DRIVE).mock(
            return_value=httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "f1",
                            "name": "Pricing deck",
                            "mimeType": "application/vnd.google-apps.presentation",
                            "webViewLink": "https://docs.google.com/f1",
                            "modifiedTime": "2026-11-20T10:00:00Z",
                        }
                    ]
                },
            )
        )
        mock.get(f"{DRIVE}/f1").mock(
            return_value=httpx.Response(
                200, json={"id": "f1", "name": "Pricing deck", "mimeType": "application/vnd.google-apps.presentation"}
            )
        )
        mock.get(f"{DRIVE}/f1/export").mock(return_value=httpx.Response(200, text="Retainer: 2,000 a month"))
        res = await founder.post(
            b(business, "/apps/actions/google_drive.search"), json={"params": {"query": "pricing"}}
        )
        assert res.status_code == 200, res.text
        assert res.json()["items"][0]["title"] == "Pricing deck" and res.json()["untrusted"] is True
        assert search.calls[0].request.headers["authorization"] == "Bearer tok-drive-access"
        assert "fullText contains 'pricing'" in search.calls[0].request.url.params["q"]
        read = await founder.post(b(business, "/apps/actions/google_drive.read"), json={"params": {"id": "f1"}})
        assert read.json()["text"] == "Retainer: 2,000 a month"

        # an uploaded PDF is fetched and read by the toolbox's function; the AI gets words, not bytes
        from tests import toolbox_samples

        pdf = {"id": "f2", "name": "Contract.pdf", "mimeType": "application/pdf", "size": "1849"}
        mock.get(f"{DRIVE}/f2", params={"alt": "media"}).mock(
            return_value=httpx.Response(200, content=toolbox_samples.pdf())
        )
        mock.get(f"{DRIVE}/f2").mock(return_value=httpx.Response(200, json=pdf))
        read = await founder.post(b(business, "/apps/actions/google_drive.read"), json={"params": {"id": "f2"}})
        assert read.status_code == 200, read.text
        assert "Invoice for coffee beans, total 2,000.00" in read.json()["text"] and read.json()["untrusted"] is True
        huge = {"id": "f3", "name": "Film.mov", "mimeType": "video/quicktime", "size": str(900 * 1024 * 1024)}
        mock.get(f"{DRIVE}/f3").mock(return_value=httpx.Response(200, json=huge))
        read = await founder.post(b(business, "/apps/actions/google_drive.read"), json={"params": {"id": "f3"}})
        assert read.json()["unreadable"] == "Can't read video/quicktime files yet."
    bad = await founder.post(b(business, "/apps/actions/google_drive.search"), json={"params": {}})
    assert bad.status_code == 422


async def test_expired_tokens_refresh_and_a_revoked_app_says_reconnect(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    connection_id = uuid.UUID(await _connect_drive(client, founder, business))
    async with services.db.tenant(bid) as s:
        row = await apps.get_connection(s, connection_id)
        creds = await services.vault.borrow(s, bid, row.secret_id, purpose="test", actor="test")
        await services.vault.update(s, bid, row.secret_id, {**creds, "expires_at": utcnow().isoformat()})
    with respx.mock(assert_all_called=False) as mock:
        refresh = mock.post("https://oauth2.googleapis.com/token").mock(
            return_value=httpx.Response(200, json={"access_token": "tok-fresh", "expires_in": 3600})
        )
        drive = mock.get(DRIVE).mock(return_value=httpx.Response(200, json={"files": []}))
        res = await founder.post(b(business, "/apps/actions/google_drive.search"), json={"params": {"query": "x"}})
        assert res.status_code == 200, res.text
        assert (
            dict(httpx.QueryParams(refresh.calls[0].request.content.decode()))["refresh_token"] == "tok-drive-refresh"
        )
        assert drive.calls[0].request.headers["authorization"] == "Bearer tok-fresh"
    with respx.mock(assert_all_called=False) as mock:
        mock.get(DRIVE).mock(return_value=httpx.Response(401))
        mock.post("https://oauth2.googleapis.com/token").mock(
            return_value=httpx.Response(400, json={"error": "invalid_grant"})
        )
        res = await founder.post(b(business, "/apps/actions/google_drive.search"), json={"params": {"query": "x"}})
        assert res.status_code == 422 and "reconnect" in res.text
    view = (await founder.get(b(business, "/apps/google_drive"))).json()["connections"][0]
    assert view["status"] == "error" and "reconnect" in view["last_error"]


async def test_keys_apps_connect_with_a_short_form(founder: Any, business: dict[str, Any]) -> None:
    res = await founder.put(
        b(business, "/apps/shopify/keys"),
        json={"values": {"shop": "acme.myshopify.com", "access_token": "shpat_secret_value"}},
    )
    assert res.status_code == 200, res.text
    assert res.json()["account"] == "acme.myshopify.com" and "shpat_secret_value" not in res.text
    missing = await founder.put(b(business, "/apps/shopify/keys"), json={"values": {"shop": "x.myshopify.com"}})
    assert missing.status_code == 422
    oauth = await founder.put(b(business, "/apps/notion/keys"), json={"values": {}})
    assert oauth.json()["code"] == "app_uses_oauth"


async def _slack(services: Services, business: dict[str, Any], access: str) -> uuid.UUID:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        row = await apps.save(
            s,
            services,
            bid,
            catalog.APPS["slack"],
            account="Acme",
            credentials={"access_token": "xoxb-test"},
            user_id=None,
        )
        row.ai_access = access
        return row.id


async def test_writing_into_an_app_waits_for_approval(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    connection_id = await _slack(services, business, "read")
    post = {"params": {"channel": "C1", "text": "Launch is live"}}
    denied = await founder.post(b(business, "/apps/actions/slack.post"), json=post)
    assert denied.status_code == 422 and denied.json()["code"] == "app_access_denied"
    await founder.patch(b(business, f"/apps/connections/{connection_id}"), json={"ai_access": "write"})
    with respx.mock(assert_all_called=False) as mock:
        posted = mock.post("https://slack.com/api/chat.postMessage").mock(
            return_value=httpx.Response(200, json={"ok": True, "ts": "1.2"})
        )
        res = await founder.post(b(business, "/apps/actions/slack.post"), json=post)
        assert res.json()["status"] == "waiting_for_approval", res.text
        assert not posted.called  # nothing goes out before the OK
        card = res.json()["decision_id"]
        assert (await founder.post(b(business, f"/decisions/{card}/approve"), json={})).status_code == 200
        await Worker(services).run_until_idle()
        assert json.loads(posted.calls[0].request.content) == {"channel": "C1", "text": "Launch is live"}
    async with services.db.tenant(bid) as s:
        decision = await s.get(Decision, uuid.UUID(card))
    assert decision is not None and decision.status == "executed"

    await founder.patch(b(business, f"/apps/connections/{connection_id}"), json={"ai_access": "off"})
    off = await founder.post(b(business, "/apps/actions/slack.channels"), json={"params": {}})
    assert off.status_code == 422 and "turned off" in off.text
    actions = (await founder.get(b(business, "/apps/actions"))).json()["items"]
    assert not [a for a in actions if a["app"] == "slack"]


async def test_search_everywhere_and_the_assistant_looks_things_up(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any]
) -> None:
    await _connect_drive(client, founder, business)
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        await apps.save(
            s,
            services,
            bid,
            catalog.APPS["notion"],
            account="Acme wiki",
            credentials={"access_token": "ntn-test"},
            user_id=None,
        )
    with respx.mock(assert_all_called=False) as mock:
        mock.get(DRIVE).mock(
            return_value=httpx.Response(
                200,
                json={"files": [{"id": "f1", "name": "Pricing deck", "mimeType": "x", "webViewLink": "https://d/f1"}]},
            )
        )
        mock.post("https://api.notion.com/v1/search").mock(return_value=httpx.Response(500))
        res = await founder.post(b(business, "/apps/search"), json={"query": "pricing"})
        body = res.json()
        assert [i["title"] for i in body["items"]] == ["Pricing deck"]
        assert body["problems"] and body["problems"][0].startswith("Notion")  # one app failing doesn't stop the rest

        said = await founder.post(b(business, "/assistant/messages"), json={"text": "find pricing deck"})
        assert said.status_code == 200, said.text
        assert "Pricing deck (google_drive)" in json.dumps(said.json())


async def test_an_app_can_be_disconnected(services: Services, founder: Any, business: dict[str, Any]) -> None:
    connection_id = await _slack(services, business, "read")
    assert (await founder.delete(b(business, f"/apps/connections/{connection_id}"))).status_code == 204
    assert (await founder.get(b(business, "/apps/slack"))).json()["connections"] == []
    later = utcnow() + timedelta(seconds=1)
    assert later > utcnow() - timedelta(days=1)
