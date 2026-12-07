"""Cost to win a customer and months to earn it back, worked from records."""

from __future__ import annotations

import uuid
from typing import Any

from projectx.modules.gtm.economics import compute
from projectx.services import Services
from tests.test_sim_engine_api import seed_sales


def test_cost_to_win_is_spend_over_customers_and_payback_is_on_revenue() -> None:
    out = compute(
        ad_spend=600_000,
        customers=6,
        paid_customers=3,
        retainer_fees=[40_000, 60_000],
        one_time_values=[100_000, 300_000],
        days=90,
        currency="USD",
    )
    assert out["cost_to_win_blended_minor"] == 100_000 and out["cost_to_win_paid_minor"] == 200_000
    assert out["months_to_earn_back"] == {"retainer_months": 4.0, "one_time": "on the first deal"}  # 200,000 / 50,000
    small = compute(
        ad_spend=600_000,
        customers=3,
        paid_customers=3,
        retainer_fees=[],
        one_time_values=[50_000],
        days=90,
        currency="USD",
    )
    assert small["months_to_earn_back"]["one_time"] == "needs a repeat sale"


def test_nothing_is_invented_when_nobody_was_won() -> None:
    out = compute(
        ad_spend=500_000, customers=0, paid_customers=0, retainer_fees=[], one_time_values=[], days=90, currency="USD"
    )
    assert out["cost_to_win_blended_minor"] is None and out["cost_to_win_paid_minor"] is None
    assert any("No customer was won" in n for n in out["notes"])
    no_paid = compute(
        ad_spend=500_000, customers=2, paid_customers=0, retainer_fees=[], one_time_values=[10], days=90, currency="USD"
    )
    assert no_paid["cost_to_win_paid_minor"] is None and any("paid cost is unknown" in n for n in no_paid["notes"])


async def test_the_endpoint_reads_the_businesss_own_deals(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    empty = (await founder.get(f"/api/v1/b/{bid}/gtm/economics")).json()
    assert empty["customers_won"] == 0 and empty["cost_to_win_blended_minor"] is None
    await seed_sales(services, bid, goal=False)  # six deals won about 30 days ago
    res = await founder.get(f"/api/v1/b/{bid}/gtm/economics?days=90")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["customers_won"] == 6 and body["ad_spend_minor"] == 0
    assert body["cost_to_win_blended_minor"] == 0 and body["currency"] == "INR"
    assert (await founder.get(f"/api/v1/b/{bid}/gtm/economics?days=1")).status_code == 422
