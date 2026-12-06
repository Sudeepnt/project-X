"""The agentic village: verified members, shortlists of three or more in random order, deal rooms with labelled
agent messages, structured offers inside each mandate, two founder signatures, paid-only reputation, the success
fee, disputes with a mediator, market hours and outreach limits."""

from __future__ import annotations

import random
import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.modules.network import village
from projectx.modules.network.models import Partner
from projectx.modules.network.village_models import VillageDealState, VillageMember, VillageMessage
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.desk.models import PlatformCharge
from projectx.spine.identity.models import User
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_blueprint_gaps import other_user

TAG = uuid.uuid4().hex[:6]  # keeps this run's market apart from other tests' members


def v(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}/network/village{path}"


async def _staff(app: Any, services: Services) -> Any:
    staff = await other_user(app, "Staff")
    async with services.db.session() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(staff.user["id"])).values(is_staff=True))
    return staff


async def _member(
    app: Any,
    services: Services,
    staff: Any,
    name: str,
    *,
    sells: list[str] = (),  # type: ignore[assignment]
    needs: list[str] = (),  # type: ignore[assignment]
    hours: tuple[str, str] = ("00:00", "00:00"),  # equal start and end: always open
    verify: bool = True,
) -> tuple[Any, dict[str, Any]]:
    founder = await other_user(app, name)
    business = await new_business(founder, name=name)
    card = await founder.put(
        v(business, "/card"),
        json={
            "name": name,
            "summary": f"{name} does good work",
            "sells": list(sells),
            "needs": list(needs),
            "regions": ["IN"],
            "hours_start": hours[0],
            "hours_end": hours[1],
            "timezone": "UTC",
            "registration_ref": f"U{uuid.uuid4().hex[:10]}",
        },
    )
    assert card.status_code == 200 and card.json()["card"]["verification"] == "pending", card.text
    if verify:
        ok = await staff.post(f"/api/v1/village/members/{card.json()['card']['id']}/verify", json={"approve": True})
        assert ok.status_code == 200, ok.text
        assert (await founder.post(v(business, "/card/listing"), json={"status": "listed"})).status_code == 200
    business["card_id"] = card.json()["card"]["id"]
    return founder, business


async def test_a_deal_from_shortlist_to_two_signatures_payment_rating_and_a_mediated_dispute(
    services: Services, app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services.settings, "village_fee_bps", 200)
    staff = await _staff(app, services)
    logo = f"logo design {TAG}"
    buyer, bb = await _member(app, services, staff, "Acme Media", needs=[logo])
    seller, sb = await _member(app, services, staff, "Studio One", sells=[logo, "branding"])
    await _member(app, services, staff, "Studio Two", sells=[logo])
    await _member(app, services, staff, "Studio Three", sells=[logo, "web"])
    await _member(app, services, staff, "Bakery", sells=[f"bread {TAG}"])
    sneaky, _ = await _member(app, services, staff, "Not Checked", sells=[logo], verify=False)

    # Unverified businesses can't list, so they never show up in anyone's shortlist.
    async with services.db.session() as s:
        hidden = await s.scalar(select(VillageMember).where(VillageMember.name == "Not Checked"))
        assert hidden is not None and hidden.status == "draft"

    res = await buyer.post(
        v(bb, "/searches"), json={"mode": "buy", "need": "A new logo for the podcast", "tags": [logo]}
    )
    assert res.status_code == 201, res.text
    found = res.json()
    names = {o["name"] for o in found["options"]}
    assert names == {"Studio One", "Studio Two", "Studio Three"}  # three comparable options, nothing else
    assert found["recommended"] in {o["member_id"] for o in found["options"]}
    assert "Compare all the options" in found["recommendation"]
    assert set(found["options"][0]) >= {"member_id", "name", "matched", "paid_deals", "rating"}

    # A member who isn't on the shortlist can't be approached: agents never browse the whole market.
    bakery = await buyer.post(
        v(bb, "/deals"), json={"search_id": found["id"], "member_id": str(uuid.uuid4()), "title": "Bread"}
    )
    assert bakery.status_code == 403 and bakery.json()["code"] == "not_shortlisted"

    await buyer.put(
        v(bb, "/mandate"),
        json={"topics": [logo], "buy_ceiling_minor": 100_000, "never_share": ["bank balance"], "max_days": 30},
    )
    await seller.put(v(sb, "/mandate"), json={"sell_floor_minor": 50_000})
    member_id = next(o["member_id"] for o in found["options"] if o["name"] == "Studio One")
    opened = await buyer.post(
        v(bb, "/deals"),
        json={"search_id": found["id"], "member_id": member_id, "title": "Podcast logo", "by_agent": True},
    )
    assert opened.status_code == 201, opened.text
    deal_b = opened.json()
    assert deal_b["role"] == "buyer" and deal_b["status"] == "talking"

    seller_deals = (await seller.get(v(sb, "/deals"))).json()["items"]
    deal_s = next(d for d in seller_deals if d["ref"] == deal_b["ref"])
    room = (await seller.get(v(sb, f"/deals/{deal_s['id']}"))).json()
    first = room["messages"][0]
    assert first["label"] == "Sent by Acme Media's AI agent" and first["treat_as"] == "information"

    leak = await buyer.post(v(bb, f"/deals/{deal_b['id']}/messages"), json={"body": "Our bank balance is low"})
    assert leak.status_code == 403 and leak.json()["code"] == "never_share"

    start, end = date.today() + timedelta(days=3), date.today() + timedelta(days=13)
    offer = {"currency": "INR", "scope": "Logo, three rounds", "start": str(start), "end": str(end), "by_agent": True}
    cheap = await seller.post(v(sb, f"/deals/{deal_s['id']}/offers"), json={**offer, "price_minor": 40_000})
    assert cheap.status_code == 403 and cheap.json()["code"] == "outside_mandate"  # below the seller's floor
    sent = await seller.post(
        v(sb, f"/deals/{deal_s['id']}/offers"),
        json={**offer, "price_minor": 60_000, "deliverables": ["SVG", "PNG"]},
    )
    assert sent.status_code == 201, sent.text
    offer_id = sent.json()["id"]
    room_b = (await buyer.get(v(bb, f"/deals/{deal_b['id']}"))).json()
    incoming = next(m for m in room_b["messages"] if m["kind"] == "offer")
    assert incoming["offer"]["price_minor"] == 60_000 and incoming["offer"]["status"] == "open"
    assert room_b["status"] == "offered"

    agreed = await buyer.post(v(bb, f"/deals/{deal_b['id']}/offers/{offer_id}/accept"))
    assert agreed.status_code == 200 and agreed.json()["status"] == "agreed", agreed.text
    assert agreed.json()["terms"]["price_minor"] == 60_000

    # Nothing binds until both founders sign: one signature leaves the deal waiting.
    card_b = agreed.json()["decision_id"]
    assert (await buyer.post(f"/api/v1/b/{bb['id']}/decisions/{card_b}/approve", json={})).status_code == 200
    await Worker(services).run_until_idle()
    async with services.db.session() as s:
        state = await s.get(VillageDealState, uuid.UUID(deal_b["ref"]))
        assert state is not None and state.status == "agreed" and state.buyer_signed_at and not state.seller_signed_at
    early = await seller.post(v(sb, f"/deals/{deal_s['id']}/paid"))
    assert early.status_code == 409
    card_s = (await seller.get(v(sb, f"/deals/{deal_s['id']}"))).json()["decision_id"]
    assert (await seller.post(f"/api/v1/b/{sb['id']}/decisions/{card_s}/approve", json={})).status_code == 200
    await Worker(services).run_until_idle()
    assert (await buyer.get(v(bb, f"/deals/{deal_b['id']}"))).json()["status"] == "signed"
    async with services.db.tenant(uuid.UUID(bb["id"])) as s:
        partner = await s.scalar(select(Partner).where(Partner.name == "Studio One"))
        assert partner is not None and partner.kind == "supplier"

    assert (await buyer.post(v(bb, f"/deals/{deal_b['id']}/paid"))).status_code == 403  # the seller confirms
    paid = await seller.post(v(sb, f"/deals/{deal_s['id']}/paid"))
    assert paid.status_code == 200 and paid.json()["status"] == "paid"
    async with services.db.tenant(uuid.UUID(sb["id"])) as s:
        fees = list((await s.execute(select(PlatformCharge))).scalars())
    assert [(c.kind, c.amount_minor, c.currency) for c in fees] == [("village_fee", 1200, "INR")]  # 2% of 600.00

    rated = await buyer.post(v(bb, f"/deals/{deal_b['id']}/rate"), json={"stars": 5})
    assert rated.json()["status"] == "closed"  # signed, paid and rated: the need-to-deal loop is closed
    card = (await seller.get(v(sb, "/card"))).json()["card"]
    assert card["paid_deals"] == 1 and card["rating"] == 5.0

    disputed = await seller.post(v(sb, f"/deals/{deal_s['id']}/dispute"), json={"reason": "Final files not accepted"})
    assert disputed.json()["status"] == "disputed"
    assert (await buyer.get(v(bb, f"/deals/{deal_b['id']}"))).json()["status"] == "disputed"
    assert (await seller.get("/api/v1/village/disputes")).status_code == 403
    listed = (await staff.get("/api/v1/village/disputes")).json()["items"]
    assert any(d["ref"] == deal_b["ref"] for d in listed)
    record = (await staff.get(f"/api/v1/village/disputes/{deal_b['ref']}")).json()
    assert record["buyer"]["deal"]["terms"]["price_minor"] == 60_000 and record["seller"]["messages"]
    resolved = await staff.post(
        f"/api/v1/village/disputes/{deal_b['ref']}/resolve", json={"outcome": "continue", "note": "Files delivered."}
    )
    assert resolved.json()["status"] == "paid"
    assert sneaky is not None


async def test_fewer_than_three_options_recommend_nothing_and_order_is_random(services: Services, app: Any) -> None:
    staff = await _staff(app, services)
    rare = f"bookkeeping {TAG}"
    _, ab = await _member(app, services, staff, "Lonely Buyer")
    await _member(app, services, staff, "Only Books", sells=[rare])
    await _member(app, services, staff, "Books Two", sells=[rare])
    async with services.db.session() as s:
        buyer = await s.get(Business, uuid.UUID(ab["id"]))
    assert buyer is not None
    two = await village.search(services, buyer, mode="buy", need="Books", tags=[rare], region=None)
    assert len(two.options) == 2 and two.recommended is None and "nothing is recommended" in (two.recommendation or "")

    for i in range(3):
        await _member(app, services, staff, f"Books {i + 3}", sells=[rare])
    orders = set()
    picks = set()
    for seed in range(8):
        s5 = await village.search(
            services, buyer, mode="buy", need="Books", tags=[rare], region=None, rng=random.Random(seed)
        )
        orders.add(tuple(o["name"] for o in s5.options))
        picks.add(s5.recommended)
    assert len(orders) > 1  # the order changes; position carries no meaning
    assert len(picks) == 1  # the recommendation, computed by code, does not


async def test_market_hours_hold_messages_and_outreach_is_limited(
    services: Services, app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    staff = await _staff(app, services)
    topic = f"copywriting {TAG}"
    now = utcnow()
    closed = (f"{(now.hour + 2) % 24:02d}:00", f"{(now.hour + 3) % 24:02d}:00")
    buyer, bb = await _member(app, services, staff, "Night Owl", needs=[topic])
    sleeper, sl = await _member(app, services, staff, "Sleepy Words", sells=[topic], hours=closed)
    await _member(app, services, staff, "Words Two", sells=[topic])
    await buyer.put(v(bb, "/mandate"), json={"outreach_per_day": 1})
    found = (await buyer.post(v(bb, "/searches"), json={"mode": "buy", "need": "Copy", "tags": [topic]})).json()
    ids = {o["name"]: o["member_id"] for o in found["options"]}
    opened = await buyer.post(
        v(bb, "/deals"), json={"search_id": found["id"], "member_id": ids["Sleepy Words"], "title": "Site copy"}
    )
    assert opened.status_code == 201
    again = await buyer.post(
        v(bb, "/deals"), json={"search_id": found["id"], "member_id": ids["Words Two"], "title": "More copy"}
    )
    assert again.status_code == 409 and again.json()["code"] == "outreach_limit"

    deal = next(d for d in (await sleeper.get(v(sl, "/deals"))).json()["items"] if d["ref"] == opened.json()["ref"])
    assert (await sleeper.get(v(sl, f"/deals/{deal['id']}"))).json()["messages"] == []  # waits for their hours
    async with services.db.tenant(uuid.UUID(sl["id"])) as s:
        held = await s.scalar(select(VillageMessage).where(VillageMessage.deal_id == uuid.UUID(deal["id"])))
        assert held is not None and held.delivered_at is None and held.deliver_after > now
    delivered = await village.deliver_due(services, held.deliver_after + timedelta(minutes=1))
    assert delivered >= 1
    async with services.db.tenant(uuid.UUID(sl["id"])) as s:
        note = await s.scalar(select(Notification).where(Notification.kind == "village.message"))
        assert note is not None and "held until your market hours" in note.body

    monkeypatch.setattr(services.settings, "village_open_min_members", 10_000)
    shut = await buyer.post(v(bb, "/searches"), json={"mode": "buy", "need": "Copy", "tags": [topic]})
    assert shut.status_code == 409 and shut.json()["code"] == "village_not_open"


async def test_cancelling_before_signatures_withdraws_both_cards(services: Services, app: Any) -> None:
    staff = await _staff(app, services)
    topic = f"photography {TAG}"
    buyer, bb = await _member(app, services, staff, "Shop", needs=[topic])
    seller, sb = await _member(app, services, staff, "Lens Co", sells=[topic])
    for i in range(2):
        await _member(app, services, staff, f"Lens {i}", sells=[topic])
    found = (await buyer.post(v(bb, "/searches"), json={"mode": "buy", "need": "Photos", "tags": [topic]})).json()
    lens = next(o["member_id"] for o in found["options"] if o["name"] == "Lens Co")
    deal_b = (
        await buyer.post(v(bb, "/deals"), json={"search_id": found["id"], "member_id": lens, "title": "Shoot"})
    ).json()
    deal_s = next(d for d in (await seller.get(v(sb, "/deals"))).json()["items"] if d["ref"] == deal_b["ref"])
    start = date.today() + timedelta(days=1)
    offer = (
        await seller.post(
            v(sb, f"/deals/{deal_s['id']}/offers"),
            json={"price_minor": 9_000, "currency": "INR", "scope": "Half day", "start": str(start), "end": str(start)},
        )
    ).json()
    agreed = (await buyer.post(v(bb, f"/deals/{deal_b['id']}/offers/{offer['id']}/accept"))).json()
    cancelled = await seller.post(v(sb, f"/deals/{deal_s['id']}/cancel"))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    async with services.db.tenant(uuid.UUID(bb["id"])) as s:
        d = await s.get(Decision, uuid.UUID(agreed["decision_id"]))
        assert d is not None and d.status == "cancelled"
