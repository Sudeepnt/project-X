"""The prediction model's first version: next month's revenue for a business, read from what happened to businesses
whose growth was shaped the same way, only from businesses that share for learning, never from fewer than five."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from projectx.services import Services
from projectx.spine.brain import predict as pm
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_blueprint_gaps import other_user

NOW = datetime(2026, 12, 6, tzinfo=UTC)


async def _history(services: Services, bid: uuid.UUID, amounts: list[int], *, share: bool) -> None:
    starts = pm.month_starts(NOW, len(amounts))[:-1]
    async with services.db.tenant(bid) as s:
        b = await s.get(Business, bid)
        assert b is not None
        b.settings = {**(b.settings or {}), "learning": {"share_for_training": share}}
        for start, amount in zip(starts, amounts, strict=True):
            inv = uuid.uuid4()
            await append(
                s,
                business_id=bid,
                type="finance.invoice.paid",
                actor=Actor.system(),
                subject=("invoice", inv),
                occurred_at=start.replace(day=10),
                data={
                    "invoice_id": str(inv),
                    "status": "paid",
                    "total_minor": amount,
                    "currency": "USD",
                    "contact_id": None,
                    "deal_id": None,
                },
            )


def test_windows_and_month_maths() -> None:
    starts = pm.month_starts(NOW, 3)
    assert [s.month for s in starts] == [9, 10, 11, 12]
    ws = pm.windows(uuid.uuid4(), [100, 110, 121, 133, 146])
    assert len(ws) == 1 and len(ws[0].shape) == pm.LOOKBACK and ws[0].then > 0


async def test_growing_businesses_predict_growth_and_privacy_holds(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    # Five sharing businesses that grew 10% a month, one that shares nothing and collapsed.
    for i in range(pm.MIN_BUSINESSES):
        f = await other_user(app, f"Grower {i}")
        b = await new_business(f, name=f"Grower {i}")
        base = 1000 * (i + 1)
        await _history(services, uuid.UUID(b["id"]), [round(base * 1.1**m) for m in range(8)], share=True)
    f = await other_user(app, "Private")
    b = await new_business(f, name="Private")
    await _history(services, uuid.UUID(b["id"]), [5000, 5500, 6050, 6655, 10, 10, 10, 10], share=False)

    bid = uuid.UUID(business["id"])
    early = await pm.predict(services, bid, NOW)
    assert early["ready"] is False and "months" in early["why"]
    await _history(services, bid, [2000, 2200, 2420, 2662], share=False)
    got = await pm.predict(services, bid, NOW)
    assert got["ready"], got
    assert got["low_minor"] <= got["likely_minor"] <= got["high_minor"]
    assert 2662 < got["likely_minor"] < 2662 * 1.2  # about 10% more, like the businesses shaped the same way
    assert got["based_on"]["businesses"] >= pm.MIN_BUSINESSES
    assert "Private" not in str(got) and "Grower" not in str(got)  # nothing identifying comes back


async def test_too_few_sharing_businesses_means_no_answer() -> None:
    pool = [pm.Window(uuid.uuid4(), (0.1, 0.1, 0.1), 0.1) for _ in range(3)]
    assert pm.forecast(100.0, (0.1, 0.1, 0.1), pool, uuid.uuid4()) is None
    assert pm.skill(pool)["checked"] == 0
