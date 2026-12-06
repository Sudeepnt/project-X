"""Referrals and reputation: a verified member introduces two others, a yes opens a deal room from that single named
option, a paid deal converts the referral, and reputation reads it all from records."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from tests.test_village import TAG, _member, _staff, v


async def test_an_introduction_leads_to_a_paid_deal_and_counts_for_the_referrer(services: Services, app: Any) -> None:
    staff = await _staff(app, services)
    logo = f"brand logo {TAG}"
    ref_f, rb = await _member(app, services, staff, "Connector Co")
    buy_f, bb = await _member(app, services, staff, "Bakery Two", needs=[logo])
    sell_f, sb = await _member(app, services, staff, "Studio Three", sells=[logo])
    _, ub = await _member(app, services, staff, "Unverified Ltd", verify=False)

    bad = await ref_f.post(
        v(rb, "/referrals"), json={"to_member_id": bb["card_id"], "introduced_member_id": ub["card_id"]}
    )
    assert bad.status_code == 404  # only listed members can be introduced
    self_intro = await ref_f.post(
        v(rb, "/referrals"), json={"to_member_id": rb["card_id"], "introduced_member_id": sb["card_id"]}
    )
    assert self_intro.status_code == 422
    intro = await ref_f.post(
        v(rb, "/referrals"),
        json={"to_member_id": bb["card_id"], "introduced_member_id": sb["card_id"], "note": "They did our logo"},
    )
    assert intro.status_code == 201, intro.text
    again = await ref_f.post(
        v(rb, "/referrals"), json={"to_member_id": bb["card_id"], "introduced_member_id": sb["card_id"]}
    )
    assert again.status_code == 409

    seen = (await buy_f.get(v(bb, "/referrals"))).json()["items"][0]
    assert seen["role"] == "to" and seen["referrer"] == "Connector Co" and seen["note"] == "They did our logo"
    assert (await ref_f.get(v(rb, "/referrals"))).json()["items"][0]["note"] is None
    ans = await buy_f.post(v(bb, f"/referrals/{intro.json()['id']}/answer"), json={"accept": True})
    assert ans.json()["status"] == "accepted" and ans.json()["search_id"]

    opened = await buy_f.post(
        v(bb, "/deals"), json={"search_id": ans.json()["search_id"], "member_id": sb["card_id"], "title": "Logo"}
    )
    assert opened.status_code == 201, opened.text
    deal_b = opened.json()
    deal_s = next(d for d in (await sell_f.get(v(sb, "/deals"))).json()["items"] if d["ref"] == deal_b["ref"])
    start, end = date.today() + timedelta(days=3), date.today() + timedelta(days=10)
    offer = await sell_f.post(
        v(sb, f"/deals/{deal_s['id']}/offers"),
        json={"currency": "INR", "scope": "Logo", "start": str(start), "end": str(end), "price_minor": 60_000},
    )
    assert offer.status_code == 201, offer.text
    agreed = await buy_f.post(v(bb, f"/deals/{deal_b['id']}/offers/{offer.json()['id']}/accept"))
    assert agreed.status_code == 200, agreed.text
    await buy_f.post(f"/api/v1/b/{bb['id']}/decisions/{agreed.json()['decision_id']}/approve", json={})
    card_s = (await sell_f.get(v(sb, f"/deals/{deal_s['id']}"))).json()["decision_id"]
    await sell_f.post(f"/api/v1/b/{sb['id']}/decisions/{card_s}/approve", json={})
    await Worker(services).run_until_idle()
    paid = await sell_f.post(v(sb, f"/deals/{deal_s['id']}/paid"))
    assert paid.status_code == 200, paid.text
    await Worker(services).run_until_idle()

    mine = (await ref_f.get(v(rb, "/referrals"))).json()["items"][0]
    assert mine["status"] == "converted"
    rep = (await ref_f.get(v(rb, f"/members/{rb['card_id']}/reputation"))).json()
    assert rep["introductions_made"] == 1 and rep["introductions_converted"] == 1 and rep["verified"] is True
    seller_rep = (await buy_f.get(v(bb, f"/members/{sb['card_id']}/reputation"))).json()
    assert seller_rep["paid_deals"] == 1 and seller_rep["disputes"] == 0 and 0 < seller_rep["score"] <= 100
    assert (await buy_f.get(v(bb, f"/members/{uuid.uuid4()}/reputation"))).status_code == 404
