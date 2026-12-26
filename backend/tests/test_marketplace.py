"""The partner pack kit and marketplace: a partner writes a manifest, the kit checks it, staff approve it, a business
installs it, its triggers turn ledger events into proposals through the policy engine, a country pack adds its
compliance rules, a paid pack is charged monthly only after the cost is confirmed, and partners' systems send
signed signals that reach the ledger as kind and status only."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import UTC, datetime
from typing import Any

import orjson
from sqlalchemy import select

from projectx.modules.compliance.service import ComplianceRule
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.desk.models import PlatformCharge
from projectx.spine.jobs.models import Job
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.ledger.service import Actor, append
from projectx.spine.marketplace import kit
from projectx.spine.marketplace import service as mp
from tests.test_blueprint_gaps import other_user
from tests.test_village import _staff

M = "/api/v1/marketplace"


def _manifest(slug: str, **over: Any) -> dict[str, Any]:
    base = {
        "key": f"{slug}.ticket-helper",
        "title": "Ticket helper",
        "description": "Writes a help article when a new kind of question arrives.",
        "module": "ops",
        "loop": "support",
        "playbook": [
            "Read each new support ticket as it arrives.",
            "Draft a help article for questions that have no answer yet.",
            "Hand the draft to the founder to publish.",
        ],
        "tools": ["help articles"],
        "graded_by": "tickets answered from articles",
        "proofs": [{"event": "ops.ticket.solved"}],
        "triggers": [
            {
                "event": "ops.ticket.created",
                "where": {"kind": "question"},
                "propose": {
                    "action": "success.write_article",
                    "title": "Write an article for ticket {ticket_id}",
                    "payload": {"ticket_id": "{ticket_id}"},
                },
            }
        ],
        "tests": [
            {
                "event": "ops.ticket.created",
                "data": {"kind": "question", "ticket_id": "t1"},
                "expect": "success.write_article",
            },
            {"event": "ops.ticket.created", "data": {"kind": "bug"}, "expect": None},
        ],
    }
    return {**base, **over}


def test_the_kit_catches_what_would_break_a_business() -> None:
    from projectx.spine.packs.registry import LOOPS

    loop = next(iter(LOOPS))
    good = kit.check(_manifest("acme", loop=loop), partner_slug="acme")
    assert good["ok"], good["problems"]
    bad = kit.check(
        _manifest(
            "acme",
            key="other.thing",
            module="spine",
            loop="nope",
            proofs=[{"event": "made.up"}],
            triggers=[{"event": "ops.ticket.created", "propose": {"action": "no.such", "title": "Hi {secret}"}}],
            tests=[],
        ),
        partner_slug="acme",
    )
    text = " | ".join(bad["problems"])
    for expected in ("key must look like", "module", "loop", "made.up", "no.such", "secret", "add tests"):
        assert expected in text, (expected, text)
    country = kit.check(
        _manifest(
            "acme",
            loop=loop,
            country="KE",
            triggers=[],
            tests=[],
            compliance_rules=[{"key": "vat_ke", "title": "VAT return", "monthly_day": 20}],
        ),
        partner_slug="acme",
    )
    assert any("local professional" in p for p in country["problems"])
    failing = kit.check(
        _manifest(
            "acme", loop=loop, tests=[{"event": "ops.ticket.created", "data": {"kind": "question"}, "expect": None}]
        ),
        partner_slug="acme",
    )
    assert any("expected None" in p for p in failing["problems"])


async def test_partner_pack_from_manifest_to_proposals(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine.packs.registry import LOOPS

    loop = next(iter(LOOPS))
    staff = await _staff(app, services)
    partner = await other_user(app, "Pack Builder")
    assert (await partner.post(f"{M}/kit/check", json={"manifest": {}})).status_code == 403  # sign up first
    me = await partner.post(f"{M}/partners", json={"name": f"Builder {uuid.uuid4().hex[:6]}"})
    assert me.status_code == 201, me.text
    slug = me.json()["slug"]
    ref = (await partner.get(f"{M}/kit")).json()
    assert "ops.ticket.created" in ref["events"] and "spine" not in ref["modules"]

    broken = await partner.post(f"{M}/listings", json={"manifest": _manifest(slug, loop="nope")})
    assert broken.status_code == 201 and broken.json()["version"]["ok"] is False
    listing_id = broken.json()["id"]
    assert (await partner.post(f"{M}/listings/{listing_id}/submit")).status_code == 422
    fixed = await partner.post(f"{M}/listings", json={"manifest": _manifest(slug, loop=loop)})
    assert fixed.json()["version"]["ok"] and fixed.json()["version"]["version"] == 1  # same draft, rechecked
    assert (await partner.post(f"{M}/listings/{listing_id}/submit")).json()["status"] == "in_review"
    assert (await founder.get(f"{M}/review")).status_code == 403
    queue = (await staff.get(f"{M}/review")).json()["items"]
    vid = next(x["id"] for x in queue if x["key"] == f"{slug}.ticket-helper")
    assert (await staff.post(f"{M}/versions/{vid}/review", json={"approve": True})).json()["status"] == "approved"

    packs = (await founder.get(f"{M}/packs", params={"module": "ops"})).json()["items"]
    assert any(p["id"] == listing_id for p in packs)
    detail = (await founder.get(f"{M}/packs/{listing_id}")).json()
    assert detail["proposes"] == ["success.write_article"]

    bid = uuid.UUID(business["id"])
    inst = await founder.post(f"/api/v1/b/{bid}/marketplace/installs", json={"listing_id": listing_id})
    assert inst.status_code == 201, inst.text
    install_id = uuid.UUID(inst.json()["id"])
    assert (
        await founder.post(f"/api/v1/b/{bid}/marketplace/installs", json={"listing_id": listing_id})
    ).status_code == 409

    async with services.db.tenant(bid) as s:
        for kind in ("question", "bug"):
            tid = uuid.uuid4()
            await append(
                s,
                business_id=bid,
                type="ops.ticket.created",
                actor=Actor.system(),
                subject=("ticket", tid),
                data={"ticket_id": str(tid), "status": "open", "kind": kind, "priority": "normal", "contact_id": None},
            )
    assert await mp.run_install(services, bid, install_id) == 1  # only the question fires
    assert await mp.run_install(services, bid, install_id) == 0  # read once
    async with services.db.tenant(bid) as s:
        d = await s.scalar(select(Decision).where(Decision.requested_by == f"partner:{slug}.ticket-helper"))
        assert d is not None and d.action_type == "success.write_article" and "Write an article" in d.title

    signal_info = inst.json()["signals"]
    body = orjson.dumps({"kind": "Shipment", "ref": "PO-7", "status": "left", "data": {"driver": "Asha"}})
    sig = hmac.new(signal_info["secret"].encode(), body, hashlib.sha256).hexdigest()
    path = signal_info["url"].split("http://localhost:8010")[-1].replace(services.settings.base_url, "")
    bad = await partner.client.post(path, content=body, headers={"X-Signature": "00" * 32})
    assert bad.status_code == 403
    ok = await partner.client.post(path, content=body, headers={"X-Signature": sig})
    assert ok.status_code == 200, ok.text
    async with services.db.tenant(bid) as s:
        ev = await s.scalar(select(LedgerEvent).where(LedgerEvent.type == "marketplace.partner.signal"))
        assert ev is not None and ev.data["kind"] == "shipment" and "driver" not in str(ev.data)  # no details
    seen = (await founder.get(f"/api/v1/b/{bid}/marketplace/installs/{install_id}/signals")).json()["items"]
    assert seen[0]["data"] == {"driver": "Asha"}

    assert (
        await founder.post(f"/api/v1/b/{bid}/marketplace/installs/{install_id}/rating", json={"stars": 4})
    ).status_code == 200
    assert (await founder.get(f"{M}/packs/{listing_id}")).json()["rating"] == 4
    assert (await founder.delete(f"/api/v1/b/{bid}/marketplace/installs/{install_id}")).status_code == 204
    assert await mp.run_install(services, bid, install_id) == 0


async def test_a_paid_country_pack_needs_the_cost_confirmed_and_adds_its_rules(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine.packs.registry import LOOPS

    loop = next(iter(LOOPS))
    staff = await _staff(app, services)
    partner = await other_user(app, "Tax Partner")
    slug = (await partner.post(f"{M}/partners", json={"name": f"Tax {uuid.uuid4().hex[:6]}"})).json()["slug"]
    manifest = _manifest(
        slug,
        key=f"{slug}.kenya-tax",
        title="Kenya tax calendar",
        module="compliance",
        loop=loop,
        country="KE",
        handshake="tax",
        triggers=[],
        tests=[],
        compliance_rules=[
            {"key": "vat_ke", "title": "VAT return (KRA)", "authority": "KRA", "monthly_day": 20},
            {
                "key": "income_tax_ke",
                "title": "Income tax return",
                "authority": "KRA",
                "kind": "year_end",
                "yearly": [[6, 28]],
            },
        ],
    )
    saved = await partner.post(f"{M}/listings", json={"manifest": manifest, "price_minor": 900})
    assert saved.json()["version"]["ok"], saved.json()
    listing_id = saved.json()["id"]
    await partner.post(f"{M}/listings/{listing_id}/submit")
    vid = next(x["id"] for x in (await staff.get(f"{M}/review")).json()["items"] if x["key"] == manifest["key"])
    await staff.post(f"{M}/versions/{vid}/review", json={"approve": True})
    assert any(
        p["id"] == listing_id for p in (await founder.get(f"{M}/packs", params={"country": "ke"})).json()["items"]
    )
    assert not any(
        p["id"] == listing_id for p in (await founder.get(f"{M}/packs", params={"country": "IN"})).json()["items"]
    )

    bid = uuid.UUID(business["id"])
    url = f"/api/v1/b/{bid}/marketplace/installs"
    unconfirmed = await founder.post(url, json={"listing_id": listing_id})
    assert unconfirmed.status_code == 422 and "9.00 USD a month" in unconfirmed.text
    inst = await founder.post(url, json={"listing_id": listing_id, "confirm_cost": True})
    assert inst.status_code == 201 and sorted(inst.json()["rules_added"]) == ["p_income_tax_ke", "p_vat_ke"]
    async with services.db.tenant(bid) as s:
        keys = set((await s.execute(select(ComplianceRule.key))).scalars())
        assert {"p_vat_ke", "p_income_tax_ke"} <= keys
        charges = list((await s.execute(select(PlatformCharge).where(PlatformCharge.kind == "marketplace"))).scalars())
        assert len(charges) == 1 and charges[0].amount_minor == 900
    later = datetime(2099, 1, 15, tzinfo=UTC)
    await mp.monthly_charges(services, later)
    await mp.monthly_charges(services, later)  # once per month
    async with services.db.tenant(bid) as s:
        periods = sorted(
            (await s.execute(select(PlatformCharge.period).where(PlatformCharge.kind == "marketplace"))).scalars()
        )
        assert len(periods) == 2 and periods[-1] == "2099-01"

    # The partner's 70% of both months is owed until staff say it was paid; the amount must be the one owed.
    mine = (await partner.get(f"{M}/partners/me")).json()["earnings"]
    assert mine["owed_minor"] == 1260 and [m["amount_minor"] for m in mine["months"]] == [630, 630]
    assert business["name"] not in str(mine)
    assert (await partner.get(f"{M}/payouts")).status_code == 403
    due = next(x for x in (await staff.get(f"{M}/payouts")).json()["items"] if x["owed_minor"] == 1260)
    pay = f"{M}/payouts/{due['partner_id']}/paid"
    assert (await staff.post(pay, json={"through": "2099-01", "amount_minor": 900})).status_code == 409
    done = await staff.post(pay, json={"through": due["through"], "amount_minor": 1260, "reference": "Bank 77"})
    assert done.json() == {"paid_minor": 1260}
    assert (await partner.get(f"{M}/partners/me")).json()["earnings"]["owed_minor"] == 0
    async with services.db.session() as s:
        mails = (await s.execute(select(Job.payload).where(Job.kind == "spine.send_email"))).scalars()
        subjects = [str(m.get("subject")) for m in mails]
    assert "We paid you" in subjects and "“Kenya tax calendar” is on offer" in subjects
    await founder.delete(f"{url}/{inst.json()['id']}")
    async with services.db.tenant(bid) as s:
        keys = set((await s.execute(select(ComplianceRule.key))).scalars())
        assert "p_vat_ke" not in keys  # removing the pack removes its rules


async def test_stage_six_counts_live_partner_and_country_packs(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine.stages import gates

    await test_a_paid_country_pack_needs_the_cost_confirmed_and_adds_its_rules(services, app, founder, business)
    six = next(g for g in (await gates(services))["gates"] if g["stage"] == 6)
    assert six["proof"] == {"partner_packs_published": True, "country_packs_live": True}
    assert "KE" in six["evidence"]["country_packs"]
    assert any(k.endswith(".kenya-tax") for k in six["evidence"]["partner_packs"])
