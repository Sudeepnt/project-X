"""The public dashboard: six numbers from the records, off until the owner publishes it, and founder minutes
measured from time active in the product."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select, update

from projectx.services import Services
from projectx.spine.dashboard import FounderActivity
from projectx.spine.decisions.service import Proposal, propose
from tests.conftest import new_business
from tests.test_blueprint_gaps import b

SIX = {
    "revenue_minor",
    "profit_minor",
    "subscriber_churn_rate",
    "founder_minutes_per_day",
    "compute_usd_per_day",
    "approved_without_edits",
}


async def _activity(services: Services, bid: uuid.UUID) -> FounderActivity:
    async with services.db.tenant(bid) as s:
        row = await s.scalar(select(FounderActivity).where(FounderActivity.business_id == bid))
    assert row is not None
    return row


async def test_founder_minutes_count_active_time_and_skip_background_refreshes(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await founder.get(b(business, "/cockpit"))
    first = await _activity(services, bid)
    assert first.seconds >= 30

    async with services.db.tenant(bid) as s:  # two minutes later, still working
        await s.execute(
            update(FounderActivity)
            .where(FounderActivity.business_id == bid)
            .values(last_seen=FounderActivity.last_seen - timedelta(minutes=2))
        )
    await founder.get(b(business, "/cockpit"))
    second = await _activity(services, bid)
    assert 110 <= second.seconds - first.seconds <= 140

    await founder.get(b(business, "/cockpit"), headers={"X-PX-Background": "1"})
    assert (await _activity(services, bid)).seconds == second.seconds

    async with services.db.tenant(bid) as s:  # back after an hour away: a fresh touch, not the hour
        await s.execute(
            update(FounderActivity)
            .where(FounderActivity.business_id == bid)
            .values(last_seen=FounderActivity.last_seen - timedelta(hours=1))
        )
    await founder.get(b(business, "/cockpit"))
    assert (await _activity(services, bid)).seconds - second.seconds == 30


async def test_the_dashboard_is_off_until_the_owner_publishes_it_and_reads_the_records(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        cards = [
            (await propose(s, bid, Proposal(action_type="test.forecasted", title=f"Idea {i}"))).decision_id
            for i in range(2)
        ]
    await founder.post(b(business, f"/decisions/{cards[0]}/approve"), json={})
    await founder.post(b(business, f"/decisions/{cards[1]}/reject"), json={"reason_code": "not_needed"})

    preview = (await founder.get(b(business, "/public-dashboard"))).json()
    assert preview["enabled"] is False and set(preview["preview"]) >= SIX
    assert preview["preview"]["approved_without_edits"] == 0.5
    assert preview["preview"]["founder_minutes_per_day"] >= 0

    slug = f"zero-{uuid.uuid4().hex[:6]}"
    anon = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    assert (await anon.get(f"/api/v1/public/dashboards/{slug}")).status_code == 404
    assert (
        await founder.put(b(business, "/public-dashboard"), json={"enabled": True, "slug": "Bad Slug!"})
    ).status_code == 422
    on = await founder.put(b(business, "/public-dashboard"), json={"enabled": True, "slug": slug})
    assert on.status_code == 200 and on.json()["enabled"] is True, on.text

    public = await anon.get(f"/api/v1/public/dashboards/{slug}")
    assert public.status_code == 200, public.text
    assert set(public.json()["numbers"]) >= SIX and public.json()["name"] == business["name"]

    other = await new_business(founder)
    taken = await founder.put(b(other, "/public-dashboard"), json={"enabled": True, "slug": slug})
    assert taken.status_code == 409

    off = await founder.put(b(business, "/public-dashboard"), json={"enabled": False, "slug": slug})
    assert off.json()["enabled"] is False
    assert (await anon.get(f"/api/v1/public/dashboards/{slug}")).status_code == 404
