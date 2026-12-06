"""The success share counts only money collected through the platform and stops at its monthly cap; the cost
review says, from the records, how to push each costly task down a rung."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from projectx.modules.gtm.crm.payments import record_payment
from projectx.services import Services
from projectx.spine.desk.models import PlatformCharge
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest
from projectx.spine.gateway.review import suggestion
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b


async def _pay(services: Services, bid: uuid.UUID, provider: str, amount: int) -> None:
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        await record_payment(
            s, biz, provider=provider, external_id=uuid.uuid4().hex, amount_minor=amount, currency="INR"
        )
    await Worker(services).run_until_idle()


async def test_the_success_share_counts_platform_payments_only_and_stops_at_the_cap(
    services: Services, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    await _pay(services, bid, "stripe", 100_000)  # off by default: nothing is charged
    monkeypatch.setattr(services.settings, "success_share_bps", 300)
    monkeypatch.setattr(services.settings, "success_share_cap_minor", {"INR": 5_000})
    await _pay(services, bid, "manual", 100_000)  # recorded by hand: not collected through the platform
    await _pay(services, bid, "stripe", 100_000)  # 3% = 3,000
    await _pay(services, bid, "razorpay", 100_000)  # 3,000 more would pass the 5,000 cap: 2,000
    await _pay(services, bid, "stripe", 100_000)  # cap reached: nothing
    async with services.db.tenant(bid) as s:
        rows = list(
            (
                await s.execute(
                    select(PlatformCharge)
                    .where(PlatformCharge.kind == "success_share")
                    .order_by(PlatformCharge.created_at)
                )
            ).scalars()
        )
    assert [(c.amount_minor, c.currency) for c in rows] == [(3_000, "INR"), (2_000, "INR")]


def test_the_cost_review_suggests_the_next_rung_from_the_records() -> None:
    assert suggestion({}, {}) is None
    assert "Start it on mid" in (suggestion({"frontier": 40, "mid": 2}, {}) or "")
    assert "fails its check 6 times in 8" in (suggestion({"frontier": 30, "mid": 2}, {"mid": 6}) or "")
    assert "cheapest rung" in (suggestion({"small": 9}, {"small": 1}) or "")
    assert suggestion({"cache": 5}, {}) is None


async def test_usage_shows_the_costliest_tasks_with_what_to_push_down(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    for i in range(2):
        await services.gateway.run(
            bid,
            ModelRequest(
                task="test.costly", system="s", messages=[ChatMessage("user", f"q{i}")], rung="mid", cache=False
            ),
        )
    tasks = (await founder.get(b(business, "/usage"))).json()["compute"]["costliest_tasks"]
    costly = next(t for t in tasks if t["task"] == "test.costly")
    assert costly["calls"] == 2 and set(costly) >= {"rungs", "checks_failed", "suggestion"}
