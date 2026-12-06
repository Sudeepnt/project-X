"""Sales: lead research and first emails, meeting briefs and notes, pipeline hygiene, proposals and the price guide,
partner commissions, and the scorecard (win rate, days to deal, loss reasons)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.modules.gtm import sales
from projectx.services import Services
from projectx.spine.calendar.service import schedule_event
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.service import Actor
from projectx.spine.safe_fetch import FetchResult
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact, Deal


def s_(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}/gtm/sales{path}"


def g_(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}/gtm{path}"


async def _deal(
    services: Services, founder: Any, business: dict[str, Any], *, value: int = 90_000, source: str | None = None
) -> tuple[str, str]:
    pipelines = (await founder.get(g_(business, "/pipelines"))).json()["items"]
    pipe = next(p for p in pipelines if p["key"] == "advertisers")
    contact = (
        await founder.post(
            g_(business, "/contacts"),
            json={"email": f"c-{uuid.uuid4().hex[:6]}@client.example", "name": "Mira Client", "stage": "lead"},
        )
    ).json()
    if source:
        bid = uuid.UUID(business["id"])
        async with services.db.tenant(bid) as s:
            c = await s.get(Contact, uuid.UUID(contact["id"]))
            assert c is not None
            c.source = source
    deal = (
        await founder.post(
            g_(business, "/deals"),
            json={
                "pipeline_id": pipe["id"],
                "title": "Launch campaign",
                "contact_id": contact["id"],
                "value_minor": value,
            },
        )
    ).json()
    return contact["id"], deal["id"]


async def _approve(founder: Any, business: dict[str, Any], decision_id: str) -> None:
    r = await founder.post(f"/api/v1/b/{business['id']}/decisions/{decision_id}/approve", json={})
    assert r.status_code == 200, r.text


async def test_research_card_and_a_first_email_that_respects_opt_outs(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    page = (
        "<html><head><title>Acme Bakery | Fresh bread</title>"
        '<meta name="description" content="Fresh bread delivered across town every morning."></head></html>'
    )

    async def fake_fetch(url: str, **_: Any) -> FetchResult:
        assert url == "https://acmebakery.example"
        return FetchResult(url=url, status=200, content_type="text/html", text=page)

    monkeypatch.setattr(sales, "FETCH", fake_fetch)
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        biz.settings = {**(biz.settings or {}), "sales": {"icp": {"titles": ["marketing"], "keywords": ["bread"]}}}
        c = Contact(
            business_id=bid,
            name="Rosa Diaz",
            email="rosa@acmebakery.example",
            job_title="Head of Marketing",
            stage="lead",
        )
        s.add(c)
        await s.flush()
        cid = str(c.id)
    card = (await founder.post(s_(business, f"/research/{cid}"))).json()
    assert card["company"] == "Acme Bakery" and card["fit_score"] == 100
    assert any(f["source"] == "https://acmebakery.example" and "Fresh bread" in f["fact"] for f in card["facts"])

    draft = await founder.post(s_(business, f"/outreach/{cid}"))
    assert draft.status_code == 201 and "Fresh bread delivered" in draft.json()["body"]
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    await _approve(founder, business, draft.json()["decision_id"])
    await Worker(services).run_until_idle()
    sent = [m for m in services.sent_emails[before:] if m["to"] == "rosa@acmebakery.example"]  # type: ignore[attr-defined]
    assert len(sent) == 1 and "Unsubscribe" in sent[0]["text"]
    assert (await founder.post(s_(business, f"/outreach/{cid}"))).status_code == 422  # not twice in 90 days

    async with services.db.tenant(bid) as s:
        other = Contact(business_id=bid, email="no@x.example", stage="lead", side_state="do_not_contact")
        s.add(other)
        await s.flush()
        oid = str(other.id)
    assert (await founder.post(s_(business, f"/outreach/{oid}"))).status_code == 422


async def test_meeting_brief_and_notes_become_next_steps(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid, did = await _deal(services, founder, business)
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        ev, _ = await schedule_event(
            s,
            biz,
            title="Intro call",
            starts_at=utcnow() + timedelta(days=2),
            duration_minutes=30,
            contact_id=uuid.UUID(cid),
            actor=Actor.agent("test"),
        )
        eid = ev.id
    await Worker(services).run_until_idle()
    brief = (await founder.get(s_(business, f"/meetings/{eid}/brief"))).json()
    assert brief["who"]["name"] == "Mira Client" and brief["open_deals"][0]["title"] == "Launch campaign"

    text = "Good call.\n- [ ] Send the case study\nAction: book a follow-up for March\nThey liked the pricing."
    n = (await founder.post(s_(business, "/notes"), json={"text": text, "event_id": str(eid)})).json()
    assert [a["text"] for a in n["actions"]] == ["Send the case study", "book a follow-up for March"]
    assert n["deal_id"] == did
    async with services.db.tenant(bid) as s:
        deal = await s.get(Deal, uuid.UUID(did))
        assert deal is not None and deal.next_action == "Send the case study"


async def test_pipeline_hygiene_lists_problems_until_fixed(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    _, did = await _deal(services, founder, business, value=0)
    first = (await founder.post(s_(business, "/pipeline/check"))).json()
    kinds = {
        i["kind"] for i in (await founder.get(s_(business, "/pipeline/issues"))).json()["items"] if i["deal_id"] == did
    }
    assert {"no_value", "no_next_step"} <= kinds and first["new"] >= 2
    async with services.db.tenant(bid) as s:
        deal = await s.get(Deal, uuid.UUID(did))
        assert deal is not None
        deal.value_minor, deal.next_action, deal.next_action_at = 50_000, "Call back", utcnow() + timedelta(days=2)
    second = (await founder.post(s_(business, "/pipeline/check"))).json()
    assert second["fixed"] >= 2
    left = [i for i in (await founder.get(s_(business, "/pipeline/issues"))).json()["items"] if i["deal_id"] == did]
    assert left == []


async def test_proposals_price_guide_and_scorecard(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        biz.settings = {**(biz.settings or {}), "sales": {"price_book": {"Monthly retainer": 200_000}}}
    _, did = await _deal(services, founder, business, value=0)
    p = await founder.post(
        s_(business, f"/deals/{did}/proposal"),
        json={"lines": [{"description": "Monthly retainer", "quantity": 3}], "discount_bp": 1000},
    )
    assert p.status_code == 201, p.text
    titles = [x["title"] for x in p.json()["sections"]]
    assert titles == ["Summary", "What we'll do", "Price", "Terms", "Why us"]
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        deal = await s.get(Deal, uuid.UUID(did))
        assert deal is not None and deal.value_minor == 540_000  # 3 x 2,000.00 less 10%
        assert await s.scalar(select(Decision.id).where(Decision.action_type == "finance.send_quote"))
        with pytest.raises(ValidationFailed):
            await sales.write_proposal(s, biz, deal.id, lines=[{"description": "Monthly retainer"}], discount_bp=3000)
        with pytest.raises(ValidationFailed):
            await sales.write_proposal(s, biz, deal.id, lines=[{"description": "Unknown thing"}])

    for value, outcome in ((80_000, "advertiser"), (120_000, "advertiser"), (300_000, "lost"), (90_000, "lost")):
        _, d = await _deal(services, founder, business, value=value)
        body: dict[str, Any] = {"stage_key": outcome}
        if outcome == "lost":
            body["lost_reason"] = "Too expensive"
        assert (await founder.patch(g_(business, f"/deals/{d}"), json=body)).status_code == 200
    guide = (await founder.get(s_(business, "/price-guide"))).json()
    assert guide["won"] == 2 and guide["median_won_minor"] == 100_000 and guide["bands"]
    card = (await founder.get(s_(business, "/scorecard"))).json()
    assert card["win_rate"] == 0.5 and card["loss_reasons"] == {"too expensive": 2}
    assert card["days_lead_to_deal"] is not None


async def test_a_partner_referral_earns_a_commission_that_asks_to_be_paid(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    partner = await founder.post(
        s_(business, "/partners"),
        json={"name": "Studio North", "email": "hi@studionorth.example", "commission_bp": 1000},
    )
    _, did = await _deal(services, founder, business, value=150_000, source=partner.json()["source"])
    await founder.patch(g_(business, f"/deals/{did}"), json={"stage_key": "advertiser"})
    await Worker(services).run_until_idle()
    bills = (await founder.get(f"/api/v1/b/{bid}/finance/bills")).json()["items"]
    assert any(b["supplier"] == "Studio North" and b["amount_minor"] == 15_000 for b in bills)
    async with services.db.tenant(bid) as s:
        pay = await s.scalar(select(Decision).where(Decision.action_type == "finance.pay_bill"))
        assert pay is not None and pay.status == "pending"
    stats = (await founder.get(s_(business, "/partners"))).json()["items"][0]
    assert stats["leads"] == 1 and stats["won_deals"] == 1 and stats["commission_minor"] == 15_000
