"""The founder decides from their pocket: a verified WhatsApp number gets each waiting card with a code and a reply of
YES or NO decides it (once, from that number only, never for money), STOP turns it off, and web push sends an empty,
signed 'look now'. Both are optional: without keys nothing is available and nothing breaks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from typing import Any

import httpx
import orjson
import pytest
import respx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from pydantic import SecretStr
from sqlalchemy import select

import tests.test_blueprint_gaps  # noqa: F401  (registers the test.forecasted action)
from projectx.services import Services
from projectx.spine import founder_channels as fc
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.jobs.worker import Worker
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level

GRAPH = "https://graph.facebook.com/v27.0/123/messages"
PHONE = "+91 98765 43210"
DIGITS = "919876543210"
SECRET = "app-secret"

register_action(
    ActionType(
        key="test.pay_out",
        module="finance",
        title="Pay a supplier",
        description="t",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        moves_money=True,
    )
)


def _keys() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return pem, base64.urlsafe_b64encode(point).rstrip(b"=").decode()


@pytest.fixture
def on(services: Services, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    pem, public = _keys()
    s = services.settings
    for name, value in (
        ("founder_whatsapp_token", SecretStr("tok")),
        ("founder_whatsapp_number_id", "123"),
        ("founder_whatsapp_app_secret", SecretStr(SECRET)),
        ("founder_whatsapp_verify_token", SecretStr("vt")),
        ("founder_whatsapp_template", "founder_message"),
        ("vapid_private_key", SecretStr(pem)),
        ("vapid_public_key", public),
        ("founder_prompts_per_day", 8),
    ):
        monkeypatch.setattr(s, name, value)
    # Otherwise every test here fails between 21:00 and 08:00 in the test business's time zone.
    monkeypatch.setattr(fc, "in_quiet_hours", lambda prefs, local: False)
    return pem, public


def _signed(sender: str, text: str) -> tuple[bytes, dict[str, str]]:
    body = {
        "entry": [{"changes": [{"value": {"messages": [{"from": sender, "type": "text", "text": {"body": text}}]}}]}]
    }
    raw = orjson.dumps(body)
    return raw, {"x-hub-signature-256": "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()}


def _texts(route: respx.Route) -> list[str]:
    out = []
    for call in route.calls:
        body = orjson.loads(call.request.content)
        if "text" in body:
            out.append(body["text"]["body"])
        else:
            out.append(body["template"]["components"][0]["parameters"][0]["text"])
    return out


async def _card(services: Services, bid: uuid.UUID, title: str, action: str = "test.forecasted") -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        out = await propose(s, bid, Proposal(action_type=action, title=title, summary="It helps.", if_no="Nothing."))
        assert out.decision_id is not None
        return out.decision_id


async def _code(services: Services, did: uuid.UUID) -> str:
    async with services.db.session() as s:
        return str(await s.scalar(select(fc.FounderPrompt.code).where(fc.FounderPrompt.decision_id == did)))


async def test_nothing_is_offered_without_keys(founder: Any, business: dict[str, Any]) -> None:
    base = f"/api/v1/b/{business['id']}/founder-channels"
    ready = (await founder.get(base)).json()["ready"]
    assert ready["whatsapp"]["available"] is False and ready["push"]["available"] is False
    assert "app and email" in ready["free_default"]
    assert (await founder.post(f"{base}/whatsapp", json={"phone": PHONE})).status_code == 409
    assert (await founder.post(f"{base}/push", json={"endpoint": "https://push.example/x"})).status_code == 409


@respx.mock
async def test_a_whatsapp_reply_decides_a_card_once_and_only_from_the_verified_number(
    services: Services, client: httpx.AsyncClient, founder: Any, business: dict[str, Any], on: Any
) -> None:
    bid = uuid.UUID(business["id"])
    base = f"/api/v1/b/{bid}/founder-channels"
    route = respx.post(GRAPH).mock(return_value=httpx.Response(200, json={"messages": [{"id": "wamid"}]}))

    added = await founder.post(f"{base}/whatsapp", json={"phone": PHONE})
    assert added.status_code == 201 and added.json()["verified"] is False and "ending 3210" in added.json()["label"]
    await Worker(services).run_until_idle()
    code = _texts(route)[0].split("code is ")[1].split(".")[0]
    channel_id = added.json()["id"]
    assert (await founder.post(f"{base}/{channel_id}/confirm", json={"code": "000000"})).status_code == 422
    assert (await founder.post(f"{base}/{channel_id}/confirm", json={"code": code})).json()["verified"] is True

    first = await _card(services, bid, "Raise the price")
    await Worker(services).run_until_idle()
    prompt = _texts(route)[-1]
    reply_code = await _code(services, first)
    assert "Raise the price" in prompt and f"Reply YES {reply_code} or NO {reply_code}" in prompt

    # someone else's number, a made-up code, and a bad signature all do nothing
    raw, headers = _signed("15550001111", f"yes {reply_code}")
    assert (await client.post("/webhooks/founder/whatsapp", content=raw, headers=headers)).json() == {"handled": 1}
    async with services.db.tenant(bid) as s:
        assert (await s.get(Decision, first)).status == "pending"  # type: ignore[union-attr]
    bad = await client.post("/webhooks/founder/whatsapp", content=raw, headers={"x-hub-signature-256": "sha256=00"})
    assert bad.status_code == 403
    assert await fc.handle_whatsapp(services, DIGITS, "yes ZZZZZZ") == "unknown_code"
    assert await fc.handle_whatsapp(services, DIGITS, "hello there") == "unrecognised"

    assert await fc.handle_whatsapp(services, DIGITS, f"YES {reply_code.lower()}") == "approved"
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, first)
        assert d is not None and d.status in ("approved", "executing", "executed", "done") and d.decided_by is not None
    assert await fc.handle_whatsapp(services, DIGITS, f"YES {reply_code}") == "closed"  # a code works once
    assert "Approved: Raise the price" in _texts(route)[-2]

    second = await _card(services, bid, "Cut the price")
    await Worker(services).run_until_idle()
    second_code = await _code(services, second)
    assert await fc.handle_whatsapp(services, DIGITS, f"no {second_code} too cheap") == "rejected"
    async with services.db.tenant(bid) as s:
        d2 = await s.get(Decision, second)
        assert d2 is not None and d2.status == "rejected" and "too cheap" in (d2.note or "")


@respx.mock
async def test_money_waits_for_the_app_and_stop_turns_it_off(
    services: Services, founder: Any, business: dict[str, Any], on: Any
) -> None:
    bid = uuid.UUID(business["id"])
    base = f"/api/v1/b/{bid}/founder-channels"
    route = respx.post(GRAPH).mock(return_value=httpx.Response(200, json={}))
    added = (await founder.post(f"{base}/whatsapp", json={"phone": PHONE})).json()
    await Worker(services).run_until_idle()
    code = _texts(route)[0].split("code is ")[1].split(".")[0]
    await founder.post(f"{base}/{added['id']}/confirm", json={"code": code})

    money = await _card(services, bid, "Pay Acme 4,000", action="test.pay_out")
    await Worker(services).run_until_idle()
    assert "Open the app to decide this one." in _texts(route)[-1] and "Reply YES" not in _texts(route)[-1]
    async with services.db.session() as s:
        assert await s.scalar(select(fc.FounderPrompt.id).where(fc.FounderPrompt.decision_id == money)) is None

    ordinary = await _card(services, bid, "Post the update")
    await Worker(services).run_until_idle()
    assert await fc.handle_whatsapp(services, DIGITS, "stop") == "stopped"
    listing = (await founder.get(base)).json()["channels"]
    assert listing == []  # the number is no longer connected
    assert await fc.handle_whatsapp(services, DIGITS, f"yes {await _code(services, ordinary)}") in (
        "unknown_code",
        "not_allowed",
    )
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, ordinary)
        assert d is not None and d.status == "pending"


@respx.mock
async def test_the_daily_cap_keeps_prompts_few(
    services: Services, founder: Any, business: dict[str, Any], on: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    base = f"/api/v1/b/{bid}/founder-channels"
    monkeypatch.setattr(services.settings, "founder_prompts_per_day", 1)
    route = respx.post(GRAPH).mock(return_value=httpx.Response(200, json={}))
    added = (await founder.post(f"{base}/whatsapp", json={"phone": PHONE})).json()
    await Worker(services).run_until_idle()
    await founder.post(
        f"{base}/{added['id']}/confirm", json={"code": _texts(route)[0].split("code is ")[1].split(".")[0]}
    )
    before = len(route.calls)
    await _card(services, bid, "First")
    await _card(services, bid, "Second")
    await Worker(services).run_until_idle()
    assert len(route.calls) - before == 1  # the second waits for the morning brief

    monkeypatch.setattr(services.settings, "founder_prompts_per_day", 8)
    monkeypatch.setattr(fc, "in_quiet_hours", lambda prefs, local: True)
    before = len(route.calls)
    await _card(services, bid, "Third")
    await Worker(services).run_until_idle()
    assert len(route.calls) == before, "nobody is messaged at night"


async def test_push_sends_an_empty_signed_look_now(
    services: Services, founder: Any, business: dict[str, Any], on: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    base = f"/api/v1/b/{bid}/founder-channels"
    sent: list[tuple[str, dict[str, str]]] = []

    async def fake_post(url: str, *, headers: dict[str, str], **_: Any) -> int:
        sent.append((url, headers))
        return 201 if "gone" not in url else 410

    monkeypatch.setattr(fc, "post_public", fake_post)
    assert (await founder.post(f"{base}/push", json={"endpoint": "http://insecure.example/x"})).status_code == 422
    live = (
        await founder.post(f"{base}/push", json={"endpoint": "https://push.example/live", "label": "My phone"})
    ).json()
    dead = (await founder.post(f"{base}/push", json={"endpoint": "https://push.example/gone"})).json()
    assert live["verified"] is True and live["label"] == "My phone"
    await _card(services, bid, "Wake up")
    await Worker(services).run_until_idle()
    assert {u for u, _ in sent} == {"https://push.example/live", "https://push.example/gone"}
    auth = dict(sent)["https://push.example/live"]["Authorization"]
    assert auth.startswith("vapid t=") and dict(sent)["https://push.example/live"]["Content-Length"] == "0"
    _, public = on
    head, claims, sig = auth.removeprefix("vapid t=").split(", k=")[0].split(".")
    raw_sig = base64.urlsafe_b64decode(sig + "==")
    der = utils.encode_dss_signature(int.from_bytes(raw_sig[:32], "big"), int.from_bytes(raw_sig[32:], "big"))
    point = base64.urlsafe_b64decode(public + "==")
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point).verify(
        der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())
    )  # raises if the signature is wrong
    assert orjson.loads(base64.urlsafe_b64decode(claims + "=="))["aud"] == "https://push.example"
    ids = {c["id"] for c in (await founder.get(base)).json()["channels"]}
    assert live["id"] in ids and dead["id"] not in ids  # a gone subscription is dropped
    assert (await founder.delete(f"{base}/{live['id']}")).status_code == 204


async def test_the_whatsapp_handshake(client: httpx.AsyncClient, on: Any) -> None:
    ok = await client.get(
        "/webhooks/founder/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "1234"},
    )
    assert ok.status_code == 200 and ok.text == "1234"
    no = await client.get("/webhooks/founder/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "x"})
    assert no.status_code == 403
