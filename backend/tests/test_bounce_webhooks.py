"""Bounce reports from a mail provider's webhook (Resend, Postmark, SendGrid, Mailgun): checked as the provider's own
library checks them, and counted only for an address the platform mailed, for the business whose mail it was."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.mailbox.bounce_webhooks import check_sendgrid
from projectx.spine.mailbox.platform_bounces import PlatformMail, note_sent
from projectx.spine.twin.models import Contact
from tests.conftest import new_business

# From @sendgrid/eventwebhook 8.0.0, src/eventwebhook.spec.js (SendGrid's own test of its check).
SG_KEY = (
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE83T4O/n84iotIvIW4mdBgQ/7dAfSmpqIM8kF9mN1flpVKS3GRqe62gw+2fNNRaINXvVpiglSI8eNEc"
    "6wEA3F+g=="
)
SG_SIGNATURE = "MEUCIGHQVtGj+Y3LkG9fLcxf3qfI10QysgDWmMOVmxG0u6ZUAiEAyBiXDWzM+uOe5W0JuG+luQAbPIqHh89M15TluLtEZtM="
SG_TIMESTAMP = "1600112502"
SG_PAYLOAD = (
    '[{"email":"hello@world.com","event":"dropped","reason":"Bounced Address",'
    '"sg_event_id":"ZHJvcC0xMDk5NDkxOS1MUnpYbF9OSFN0T0doUTRrb2ZTbV9BLTA",'
    '"sg_message_id":"LRzXl_NHStOGhQ4kofSm_A.filterdrecv-p3mdw1-756b745b58-kmzbl-18-5F5FC76C-9.0",'
    '"smtp-id":"<LRzXl_NHStOGhQ4kofSm_A@ismtpd0039p1iad1.sendgrid.net>","timestamp":1600112492}]\r\n'
)
SG_KEY_2 = (
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEQ4LIFtWztlsF7skFqOncjD1lun4H5w8XOhyOArHW9RcIx/FfEzx6cikC/yPfUvwaX/JScE7Fc9CJD2"
    "afQ9Ok3Q=="
)
SG_SIGNATURE_2 = "MEYCIQC/I4o6vCgqRYrTljjoVWB/GRWNtxeePlLMHr3x9ETeRQIhAIpV+03nREPTTHWSW0wIOA0EoMPdcNgXa70yCaqDJlu5"
SG_PAYLOAD_2 = (
    '[{"email":"invalid@gmail.com","event":"processed","send_at":0,'
    '"sg_event_id":"cHJvY2Vzc2VkLTE5OTQyMTEyLXFOd0JMZ1BRUWpXNkRKdktRd1NBYnctMA",'
    '"sg_message_id":"qNwBLgPQQjW6DJvKQwSAbw.filterdrecv-canary-547b64655b-cw6zx-1-6089EA4A-56.0",'
    '"smtp-id":"<qNwBLgPQQjW6DJvKQwSAbw@ismtpd0178p1mdw1.sendgrid.net>","timestamp":1619651146},\r\n'
    '{"email":"invalid@gmail.com","event":"bounce","ip":"167.89.101.76","reason":"552 5.2.2 The email account that '
    "you tried to reach is over quota and inactive. Please direct the recipient to "
    'https://support.google.com/mail/?p=OverQuotaPerm c17si1130468pgv.34 - gsmtp",'
    '"sg_event_id":"Ym91bmNlLTAtMTk5NDIxMTItcU53QkxnUFFRalc2REp2S1F3U0Fidy0w",'
    '"sg_message_id":"qNwBLgPQQjW6DJvKQwSAbw.filterdrecv-canary-547b64655b-cw6zx-1-6089EA4A-56.0",'
    '"smtp-id":"<qNwBLgPQQjW6DJvKQwSAbw@ismtpd0178p1mdw1.sendgrid.net>","status":"5.2.2","timestamp":1619651147,'
    '"tls":1,"type":"blocked"}]\r\n'
)


def _sg(signature: str, timestamp: str) -> dict[str, str]:
    return {
        "x-twilio-email-event-webhook-signature": signature,
        "x-twilio-email-event-webhook-timestamp": timestamp,
    }


def test_sendgrid_signatures_are_checked_as_sendgrids_own_library_does() -> None:
    assert check_sendgrid(SG_PAYLOAD.encode(), _sg(SG_SIGNATURE, SG_TIMESTAMP), SG_KEY)
    assert check_sendgrid(SG_PAYLOAD_2.encode(), _sg(SG_SIGNATURE_2, "1619651159"), SG_KEY_2)
    pem = f"-----BEGIN PUBLIC KEY-----\n{SG_KEY}\n-----END PUBLIC KEY-----"
    assert check_sendgrid(SG_PAYLOAD.encode(), _sg(SG_SIGNATURE, SG_TIMESTAMP), pem)
    other = (
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEqTxd43gyp8IOEto2LdIfjRQrIbsd4SXZkLW6jDutdhXSJCWHw8REntlo7aNDthvj+y7GjUuFD"
        "b/R1NGe1OPzpA=="
    )
    assert not check_sendgrid(SG_PAYLOAD.encode(), _sg(SG_SIGNATURE, SG_TIMESTAMP), other)
    assert not check_sendgrid(b"payload", _sg(SG_SIGNATURE, SG_TIMESTAMP), SG_KEY)
    assert not check_sendgrid(SG_PAYLOAD.encode(), _sg(SG_SIGNATURE, "1600112503"), SG_KEY)
    assert not check_sendgrid(SG_PAYLOAD.encode(), _sg("not base64!", SG_TIMESTAMP), SG_KEY)
    assert not check_sendgrid(SG_PAYLOAD.encode(), {}, SG_KEY)


# ---------------------------------------------------------------- signing as each provider


class Providers:
    """Secrets set on the install, and requests signed the way each provider signs them."""

    def __init__(self, services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
        self.resend_key = base64.b64encode(b"r" * 24).decode()
        self.mailgun_key = "key-mailgun-signing"
        self.postmark_password = "pm-" + uuid.uuid4().hex
        self.sendgrid = ec.generate_private_key(ec.SECP256R1())
        public = self.sendgrid.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        s = services.settings
        monkeypatch.setattr(s, "resend_webhook_secret", SecretStr("whsec_" + self.resend_key))
        monkeypatch.setattr(s, "mailgun_webhook_signing_key", SecretStr(self.mailgun_key))
        monkeypatch.setattr(s, "postmark_webhook_password", SecretStr(self.postmark_password))
        monkeypatch.setattr(s, "sendgrid_webhook_public_key", base64.b64encode(public).decode())

    def resend(self, event: dict[str, Any], *, svix: bool = True) -> tuple[bytes, dict[str, str]]:
        body, msg_id, ts = json.dumps(event).encode(), "msg_" + uuid.uuid4().hex, str(int(time.time()))
        digest = hmac.new(base64.b64decode(self.resend_key), f"{msg_id}.{ts}.".encode() + body, hashlib.sha256)
        prefix = "svix" if svix else "webhook"
        signature = "v1," + base64.b64encode(digest.digest()).decode()
        return body, {f"{prefix}-id": msg_id, f"{prefix}-timestamp": ts, f"{prefix}-signature": signature}

    def postmark(self, event: dict[str, Any], password: str | None = None) -> tuple[bytes, dict[str, str]]:
        auth = base64.b64encode(f"postmark:{password or self.postmark_password}".encode()).decode()
        return json.dumps(event).encode(), {"authorization": f"Basic {auth}"}

    def sendgrid_events(self, events: list[dict[str, Any]]) -> tuple[bytes, dict[str, str]]:
        body, ts = (json.dumps(events) + "\r\n").encode(), str(int(time.time()))
        signature = self.sendgrid.sign(ts.encode() + body, ec.ECDSA(hashes.SHA256()))
        return body, _sg(base64.b64encode(signature).decode(), ts)

    def mailgun(self, data: dict[str, Any], *, age_s: int = 0, key: str | None = None) -> tuple[bytes, dict[str, str]]:
        ts, token = str(int(time.time()) - age_s), uuid.uuid4().hex
        signature = hmac.new((key or self.mailgun_key).encode(), f"{ts}{token}".encode(), hashlib.sha256).hexdigest()
        envelope = {"signature": {"timestamp": ts, "token": token, "signature": signature}, "event-data": data}
        return json.dumps(envelope).encode(), {}


def _resend_bounce(to: str, kind: str = "Permanent", message_id: str = "") -> dict[str, Any]:
    data = {
        "created_at": utcnow().isoformat(),
        "email_id": str(uuid.uuid4()),
        "message_id": message_id,
        "from": "Acme <no-reply@platform.example>",
        "to": [to],
        "subject": "Hello",
        "bounce": {"message": "The address does not exist", "subType": "General", "type": kind},
    }
    return {"type": "email.bounced", "created_at": data["created_at"], "data": data}


def _postmark_bounce(to: str, kind: str = "HardBounce") -> dict[str, Any]:
    return {
        "RecordType": "Bounce",
        "ID": 42,
        "Type": kind,
        "TypeCode": 1 if kind == "HardBounce" else 4096,
        "Name": "Hard bounce",
        "MessageID": str(uuid.uuid4()),
        "ServerID": 1,
        "MessageStream": "outbound",
        "Description": "The server was unable to deliver your message",
        "Details": "smtp;550 5.1.1 The email account that you tried to reach does not exist",
        "Email": to,
        "From": "no-reply@platform.example",
        "BouncedAt": utcnow().strftime("%Y-%m-%dT%H:%M:%S.") + "1234567Z",  # .NET's seven decimals
        "DumpAvailable": True,
        "Inactive": True,
        "CanActivate": True,
        "Subject": "Hello",
        "Metadata": {},
    }


def _mailgun_failure(to: str, severity: str = "permanent", message_id: str = "") -> dict[str, Any]:
    return {
        "event": "failed",
        "severity": severity,
        "recipient": to,
        "timestamp": time.time(),
        "reason": "bounce",
        "message": {"headers": {"to": to, "message-id": message_id, "from": "x", "subject": "Hello"}},
    }


async def _contacts(founder: Any, business: dict[str, Any], *emails: str) -> None:
    for email in emails:
        made = await founder.post(f"/api/v1/b/{business['id']}/gtm/contacts", json={"email": email, "name": "Someone"})
        assert made.status_code == 201, made.text


async def _status(services: Services, business: dict[str, Any], email: str) -> str | None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        return await s.scalar(select(Contact.email_status).where(Contact.email == email))


async def _post(client: httpx.AsyncClient, provider: str, signed: tuple[bytes, dict[str, str]]) -> httpx.Response:
    body, headers = signed
    return await client.post(f"/webhooks/mail/{provider}", content=body, headers=headers)


async def test_each_providers_report_marks_the_address_dead_for_the_business_that_mailed_it(
    services: Services,
    client: httpx.AsyncClient,
    founder: Any,
    business: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p = Providers(services, monkeypatch)
    bid, tag = uuid.UUID(business["id"]), uuid.uuid4().hex[:8]
    dead = {name: f"gone-{name}-{tag}@x.example" for name in ("resend", "postmark", "sendgrid", "mailgun")}
    soft = f"full-{tag}@x.example"
    await _contacts(founder, business, *dead.values(), soft)
    for name, address in dead.items():
        await note_sent(services, bid, f"<{name}-{tag}@platform.example>", address)
    await note_sent(services, bid, f"<soft-{tag}@platform.example>", soft)

    # A mailbox that is full, or a refusal for now, is not a dead address.
    for provider, signed in (
        ("resend", p.resend(_resend_bounce(soft, "Transient"))),
        ("postmark", p.postmark(_postmark_bounce(soft, "SoftBounce"))),
        ("sendgrid", p.sendgrid_events([{"email": soft, "event": "bounce", "type": "blocked", "timestamp": 1}])),
        ("sendgrid", p.sendgrid_events([{"email": soft, "event": "deferred", "timestamp": 1}])),
        ("mailgun", p.mailgun(_mailgun_failure(soft, "temporary"))),
    ):
        res = await _post(client, provider, signed)
        assert res.status_code == 200 and res.json()["marked"] == 0, (provider, res.text)
    assert await _status(services, business, soft) != "bounced"

    for provider, signed in (
        ("resend", p.resend(_resend_bounce(dead["resend"], message_id=f"<resend-{tag}@platform.example>"))),
        ("postmark", p.postmark(_postmark_bounce(dead["postmark"]))),
        (
            "sendgrid",
            p.sendgrid_events(
                [
                    {"email": dead["sendgrid"], "event": "processed", "timestamp": int(time.time())},
                    {"email": dead["sendgrid"], "event": "bounce", "type": "bounce", "timestamp": int(time.time())},
                ]
            ),
        ),
        ("mailgun", p.mailgun(_mailgun_failure(dead["mailgun"], message_id=f"mailgun-{tag}@platform.example"))),
    ):
        res = await _post(client, provider, signed)
        assert res.status_code == 200 and res.json() == {"ok": True, "reports": 1, "marked": 1}, (provider, res.text)
        again = await _post(client, provider, signed)  # providers send again when unsure: nothing changes
        assert again.status_code == 200 and again.json()["marked"] == 0, (provider, again.text)
    for address in dead.values():
        assert await _status(services, business, address) == "bounced", address
    # Resend's standard header names are taken too.
    plain = p.resend(_resend_bounce(soft, "Transient"), svix=False)
    assert (await _post(client, "resend", plain)).status_code == 200


async def test_reports_are_refused_unless_the_provider_is_set_up_and_signed(
    services: Services, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    for provider in ("resend", "postmark", "sendgrid", "mailgun", "nobody"):
        res = await client.post(f"/webhooks/mail/{provider}", content=b"{}")
        assert res.status_code == 404, provider  # nothing set: nothing listens
    p = Providers(services, monkeypatch)
    to = "someone@x.example"
    body, headers = p.resend(_resend_bounce(to))
    assert (await _post(client, "resend", (body + b" ", headers))).status_code == 401  # changed after signing
    assert (await _post(client, "postmark", p.postmark(_postmark_bounce(to), password="guess"))).status_code == 401
    assert (await _post(client, "postmark", (b"{}", {"authorization": "Bearer x"}))).status_code == 401
    body, headers = p.sendgrid_events([{"email": to, "event": "bounce", "timestamp": 1}])
    assert (await _post(client, "sendgrid", (body.replace(b"bounce", b"bounc3"), headers))).status_code == 401
    assert (await _post(client, "mailgun", p.mailgun(_mailgun_failure(to), key="other"))).status_code == 401
    assert (await _post(client, "mailgun", p.mailgun(_mailgun_failure(to), age_s=1000))).status_code == 401
    assert (await _post(client, "mailgun", (b"not json", {}))).status_code == 401
    assert (await _post(client, "postmark", p.postmark({"RecordType": "Delivery"}))).json()["reports"] == 0


async def test_a_report_counts_only_for_mail_the_platform_sent_to_that_address(
    services: Services,
    client: httpx.AsyncClient,
    founder: Any,
    business: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p = Providers(services, monkeypatch)
    other = await new_business(founder)
    first, second = uuid.UUID(business["id"]), uuid.UUID(other["id"])
    tag = uuid.uuid4().hex[:8]
    shared, never, old = f"shared-{tag}@x.example", f"never-{tag}@x.example", f"old-{tag}@x.example"
    for b in (business, other):
        await _contacts(founder, b, shared, never, old)

    # Never mailed by the platform: a signed report about it changes nothing.
    res = await _post(client, "postmark", p.postmark(_postmark_bounce(never)))
    assert res.json() == {"ok": True, "reports": 1, "marked": 0}

    # Mailed more than a week before the report: too old to be what it is about.
    await note_sent(services, first, f"<old-{tag}@platform.example>", old)
    async with services.db.session() as s:
        await s.execute(
            update(PlatformMail)
            .where(PlatformMail.message_id == f"<old-{tag}@platform.example>")
            .values(sent_at=utcnow() - timedelta(days=8))
        )
    assert (await _post(client, "postmark", p.postmark(_postmark_bounce(old)))).json()["marked"] == 0

    # Both businesses mailed the same address: the report's Message-ID says whose mail it was...
    await note_sent(services, first, f"<a-{tag}@platform.example>", shared)
    await note_sent(services, second, f"<b-{tag}@platform.example>", shared)
    named = p.resend(_resend_bounce(shared, message_id=f"<a-{tag}@platform.example>"))
    assert (await _post(client, "resend", named)).json()["marked"] == 1
    assert await _status(services, business, shared) == "bounced"
    assert await _status(services, other, shared) != "bounced"
    # ...a Message-ID sent to another address doesn't count, and without one the latest mail to it does.
    async with services.db.session() as s:
        await s.execute(
            update(PlatformMail)
            .where(PlatformMail.message_id == f"<a-{tag}@platform.example>")
            .values(sent_at=utcnow() - timedelta(hours=2))
        )
    await note_sent(services, first, f"<c-{tag}@platform.example>", never)
    wrong = p.mailgun(_mailgun_failure(shared, message_id=f"c-{tag}@platform.example"))
    assert (await _post(client, "mailgun", wrong)).json()["marked"] == 1
    assert await _status(services, other, shared) == "bounced"  # the latest mail to that address was the other's
    assert await _status(services, business, never) != "bounced"
