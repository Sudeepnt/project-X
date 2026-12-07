"""The pricing test for our own plans: staff start a test with two or more monthly prices, each business that looks
is put in one price for good, a business that subscribes counts for its price, and the answer comes from the counts
by a seeded simulation. Nothing changes for anyone until staff conclude and apply."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import orjson
import pytest
import respx
from pydantic import SecretStr
from sqlalchemy import select, update

from projectx.services import Services
from projectx.spine.billing import pricing_test as pt
from projectx.spine.billing.models import Subscription
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_billing import DODO, PRODUCTS, SECRET, _event, _signed
from tests.test_village import _staff

P = "/api/v1/pricing-tests"
LOW = "pdt_growth_79"


@pytest.fixture
def dodo(services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(services.settings, "dodo_api_key", SecretStr("sk_test"))
    monkeypatch.setattr(services.settings, "dodo_webhook_secret", SecretStr(SECRET))
    monkeypatch.setattr(services.settings, "dodo_product_ids", PRODUCTS)


def test_the_simulation_is_seeded_and_needs_a_clear_gap() -> None:
    prices = {"a": 99, "b": 79}
    clear = pt.best_probability({"a": (200, 4), "b": (200, 40)}, prices, seed=1)
    assert clear["b"] > 0.99 and clear == pt.best_probability({"a": (200, 4), "b": (200, 40)}, prices, seed=1)
    close = pt.best_probability({"a": (50, 10), "b": (50, 12)}, prices, seed=1)
    assert max(close.values()) < pt.CONFIDENCE
    assert abs(sum(clear.values()) - 1) < 1e-9


@respx.mock
async def test_a_price_test_from_start_to_applied_winner(
    services: Services, app: Any, client: httpx.AsyncClient, founder: Any, dodo: None
) -> None:
    staff = await _staff(app, services)
    assert (await founder.get(P)).status_code == 403

    def arms(first: int = 99) -> dict[str, Any]:
        return {
            "plan": "growth",
            "arms": [
                {"name": "current", "price_usd_month": first},
                {"name": "lower", "price_usd_month": 79, "product_id": LOW},
            ],
            "min_per_arm": 20,
        }

    assert (await staff.post(P, json={**arms(), "plan": "free"})).status_code == 422
    assert (await staff.post(P, json=arms(first=89))).status_code == 422  # the first arm is today's price
    started = await staff.post(P, json=arms())
    assert started.status_code == 201, started.text
    test_id = started.json()["test_id"]
    assert (await staff.post(P, json=arms())).status_code == 409  # one running test per plan

    # businesses look at the prices: each stays in one arm
    biz = [await new_business(founder, name=f"Shopper {i}") for i in range(16)]
    seen: dict[str, int] = {}
    for b in biz:
        url = f"/api/v1/b/{b['id']}/billing/prices"
        first = {x["plan"]: x["price_usd_month"] for x in (await founder.get(url)).json()["items"]}
        again = {x["plan"]: x["price_usd_month"] for x in (await founder.get(url)).json()["items"]}
        assert first == again and first["autopilot"] == 29  # other plans untouched
        seen[b["id"]] = first["growth"]
    assert set(seen.values()) == {99, 79}

    # one in the lower arm subscribes: checkout uses the lower product, the webhook counts the conversion
    cheap = next(b for b in biz if seen[b["id"]] == 79)
    route = respx.post(f"{DODO}/checkouts").mock(
        return_value=httpx.Response(200, json={"session_id": "c1", "checkout_url": "https://checkout.example/c1"})
    )
    res = await founder.post(f"/api/v1/b/{cheap['id']}/billing/checkout", json={"plan": "growth"})
    assert res.status_code == 200, res.text
    assert orjson.loads(route.calls[0].request.content)["product_cart"][0]["product_id"] == LOW
    raw, headers = _signed(_event("subscription.active", cheap["id"], product=LOW))
    assert (await client.post("/webhooks/billing/dodo", content=raw, headers=headers)).json()["outcome"] == (
        "subscription.active:growth"  # a test price's product is understood
    )
    dear = next(b for b in biz if seen[b["id"]] == 99)
    full = respx.post(f"{DODO}/checkouts").mock(
        return_value=httpx.Response(200, json={"session_id": "c2", "checkout_url": "https://checkout.example/c2"})
    )
    await founder.post(f"/api/v1/b/{dear['id']}/billing/checkout", json={"plan": "growth"})
    assert orjson.loads(full.calls[-1].request.content)["product_cart"][0]["product_id"] == "pdt_growth"

    # a business already paying for the plan is never put in a test
    paying = await new_business(founder, name="Already Growth")
    async with services.db.tenant(uuid.UUID(paying["id"])) as s:
        await s.execute(update(Business).where(Business.id == uuid.UUID(paying["id"])).values(plan="growth"))
        await s.execute(
            update(Subscription).where(Subscription.business_id == uuid.UUID(paying["id"])).values(plan="growth")
        )
    prices = (await founder.get(f"/api/v1/b/{paying['id']}/billing/prices")).json()["items"]
    assert next(x for x in prices if x["plan"] == "growth")["price_usd_month"] == 99
    async with services.db.session() as s:
        n = (
            (
                await s.execute(
                    select(pt.PlanPriceAssignment).where(
                        pt.PlanPriceAssignment.for_business_id == uuid.UUID(paying["id"])
                    )
                )
            )
            .scalars()
            .all()
        )
        assert n == []

    early = (await staff.get(f"{P}/{test_id}")).json()
    assert early["ready"] is False and early["winner"] is None and "visitors" in early["why"]
    arm = {a["name"]: a for a in early["arms"]}
    assert arm["lower"]["subscribed"] == 1 and arm["lower"]["charges_this_price"] is True
    assert (await staff.post(f"{P}/{test_id}/conclude", json={})).status_code == 422  # no clear winner
    assert (await staff.post(f"{P}/{test_id}/conclude", json={"winner": "lower"})).status_code == 422

    # craft the outcome: every lower-price visitor subscribed, no current-price visitor did
    async with services.db.session() as s:
        rows = list(
            (
                await s.execute(
                    select(pt.PlanPriceAssignment).where(pt.PlanPriceAssignment.test_id == uuid.UUID(test_id))
                )
            ).scalars()
        )
        for r in rows:
            if r.arm == "lower":
                r.subscribed_at = r.subscribed_at or pt.utcnow()
                r.price_usd_month = 79
        t = await s.get(pt.PlanPriceTest, uuid.UUID(test_id))
        assert t is not None
        # Arms are assigned by a hash of a random business id, so a 16-business split can be lopsided: one visitor
        # per arm is enough here, and the crafted outcome (every lower visitor subscribed, no current one) is clear.
        t.min_per_arm = 1
    ready = (await staff.get(f"{P}/{test_id}")).json()
    assert ready["ready"] is True and ready["winner"] == "lower" and ready["applied"] is False
    assert (await staff.post(f"{P}/{test_id}/apply")).status_code == 404  # conclude first
    done = await staff.post(f"{P}/{test_id}/conclude", json={})
    assert done.status_code == 200 and done.json()["status"] == "concluded"
    assert (await staff.post(f"{P}/{test_id}/conclude", json={})).status_code == 409
    applied = await staff.post(f"{P}/{test_id}/apply")
    assert applied.json()["applied"] is True

    # new shoppers now see the winning price, and checkout uses its product
    late = await new_business(founder, name="Latecomer")
    prices = (await founder.get(f"/api/v1/b/{late['id']}/billing/prices")).json()["items"]
    assert next(x for x in prices if x["plan"] == "growth")["price_usd_month"] == 79
    last = respx.post(f"{DODO}/checkouts").mock(
        return_value=httpx.Response(200, json={"session_id": "c3", "checkout_url": "https://checkout.example/c3"})
    )
    await founder.post(f"/api/v1/b/{late['id']}/billing/checkout", json={"plan": "growth"})
    assert orjson.loads(last.calls[0].request.content)["product_cart"][0]["product_id"] == LOW

    # a subscriber after the winner was applied is recorded at the winner's price, so the platform's numbers match
    raw, headers = _signed(_event("subscription.active", late["id"], product=LOW))
    assert (await client.post("/webhooks/billing/dodo", content=raw, headers=headers)).status_code == 200
    async with services.db.session() as s:
        paid = await pt.paid_prices(s)
    assert paid[uuid.UUID(late["id"])] == ("growth", 79)
    assert paid[uuid.UUID(cheap["id"])] == ("growth", 79)
    assert uuid.UUID(dear["id"]) not in paid  # never subscribed
    numbers = (await staff.get("/api/v1/platform/numbers")).json()
    assert numbers["revenue"]["subscriptions_usd"] >= 79 * 2
