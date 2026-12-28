"""Every plan includes checks by our people each month: they pay before the help balance, only finished work counts,
and what waited for want of them goes over by itself when new ones come."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.bench import service as bench
from projectx.spine.bench import wallet
from projectx.spine.bench.models import Wallet
from projectx.spine.billing import service as billing
from projectx.spine.billing.models import UsageCounter
from projectx.spine.billing.plans import PLANS, current_period, usage
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b
from tests.test_human_help import _card, _item_for, _operator, _staff, _top_up


async def _includes(services: Services, bid: uuid.UUID, checks: int | None) -> None:
    async with services.db.session() as s:
        await s.execute(
            update(Business).where(Business.id == bid).values(terms={"limits": {"checks_per_month": checks}})
        )


async def _terms(who: Any, business: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = (await who.get(b(business, "/decisions/terms"))).json()
    return out


async def _send(who: Any, business: dict[str, Any], card: Any, **body: Any) -> Any:
    return await who.post(b(business, f"/decisions/{card}/review"), json={"to": "projectx", **body})


async def _told(services: Services, bid: uuid.UUID, kind: str) -> list[Notification]:
    async with services.db.tenant(bid) as s:
        return list(await s.scalars(select(Notification).where(Notification.kind == kind)))


async def _used(services: Services, bid: uuid.UUID) -> int:
    async with services.db.tenant(bid) as s:
        return await usage(s, bid, wallet.INCLUDED)


async def test_sending_works_from_the_first_day_and_only_finished_work_counts(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _includes(services, bid, 2)
    one, two, three = [await _card(services, bid) for _ in range(3)]
    t = await _terms(founder, business)
    assert t["included"] == {"a_month": 2, "used": 0, "left": 2, "next_on": wallet.next_month().isoformat()}
    assert t["enough_for"] == 2  # nothing was ever paid in

    assert (await _send(founder, business, one)).status_code == 200
    item = await _item_for(services, bid, one)
    assert item.handler == "projectx" and item.included_in == current_period() and item.charge_minor == 0
    async with services.db.tenant(bid) as s:
        assert await s.get(Wallet, bid) is None  # the balance has no part in it

    # Taken back by the client, or handed back by us: it is theirs again.
    assert (await founder.post(b(business, "/decisions/take-back"), json={"ids": [str(one)]})).json() == {"back": 1}
    assert await _used(services, bid) == 0
    assert (await _send(founder, business, one)).status_code == 200
    asha = await _operator(app, services, await _staff(app, services))
    claim = f"/api/v1/bench/items/{bid}/{item.id}"
    assert (await asha.post(f"{claim}/claim")).status_code == 200
    assert (await asha.post(f"{claim}/return", json={"reason": "Only you know this"})).status_code == 200
    assert await _used(services, bid) == 0

    # Finished by us: it counts, and nothing is charged.
    assert (await _send(founder, business, two)).status_code == 200
    item = await _item_for(services, bid, two)
    claim = f"/api/v1/bench/items/{bid}/{item.id}"
    assert (await asha.post(f"{claim}/claim")).status_code == 200
    assert (await asha.post(f"{claim}/approve", json={})).status_code == 200
    done = (await founder.get(b(business, f"/help/{item.id}"))).json()
    assert done["finished_as"] == "projectx" and done["included"] is True and done["charge_minor"] == 0
    assert await _used(services, bid) == 1 and (await founder.get(b(business, "/wallet"))).json()["entries"] == []

    # The last one goes, they hear it once, and the next press says so instead of quietly staying.
    assert (await _send(founder, business, three)).status_code == 200
    refused = await _send(founder, business, one)
    assert refused.status_code == 409 and refused.json()["code"] == "wallet_empty"
    (note,) = await _told(services, bid, "help.included_used")
    assert note.title == "This month's 2 checks by our people are all in use" and "New ones come on 1 " in note.body


async def test_the_balance_pays_once_the_included_ones_are_used(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _includes(services, bid, 2)
    await _top_up(services, settings, bid, 1500)
    cards = [await _card(services, bid) for _ in range(4)]
    assert (await _terms(founder, business))["enough_for"] == 62
    res = (await founder.post(b(business, "/decisions/send"), json={})).json()
    assert res["sent"] == 4 and res["left"] == 0
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["included"]["left"] == 0 and w["held_minor"] == 50 and w["touches_left"] == 58
    paid_by_the_plan = [c for c in cards if (await _item_for(services, bid, c)).included_in]
    assert len(paid_by_the_plan) == 2
    (note,) = await _told(services, bid, "help.included_used")
    assert "from your help balance" in note.body
    # Undo gives back both kinds.
    assert (await founder.post(b(business, "/decisions/take-back"), json=res["undo"])).json() == {"back": 4}
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["included"]["left"] == 2 and w["held_minor"] == 0 and w["balance_minor"] == 1500


async def test_what_waited_goes_over_when_the_new_month_brings_new_checks(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _includes(services, bid, 1)
    cards = [await _card(services, bid) for _ in range(3)]
    res = (await founder.post(b(business, "/decisions/send"), json={"when_paid": True})).json()
    assert res["sent"] == 1 and res["left"] == 2
    await bench.reconcile(services)
    assert not await _told(services, bid, "help.went_over")  # still the same month: nothing moves

    async with services.db.tenant(bid) as s:  # that was last month
        await s.execute(update(UsageCounter).where(UsageCounter.business_id == bid).values(period="2001-01"))
    await bench.reconcile(services)
    with_us = [c for c in cards if (await _item_for(services, bid, c)).handler == "projectx"]
    assert len(with_us) == 2 and await _used(services, bid) == 1
    (note,) = await _told(services, bid, "help.went_over")
    assert note.title == "1 thing that waited is with the Project X team now"


async def test_a_bigger_plan_brings_its_checks_at_once(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.session() as s:
        await s.execute(update(Business).where(Business.id == bid).values(plan="free"))
        await billing.subscription_of(s, bid)
    async with services.db.tenant(bid) as s:
        await wallet_used_up(s, bid, 5)
    card = await _card(services, bid)
    assert (await _send(founder, business, card)).status_code == 409
    assert (await _send(founder, business, card, when_paid=True)).status_code == 200
    shop = settings.model_copy(update={"dodo_product_ids": {"growth": "pdt_g"}})
    event = {
        "type": "subscription.active",
        "data": {"subscription_id": "sub_1", "product_id": "pdt_g", "metadata": {"business_id": str(bid)}},
    }
    async with services.db.tenant(bid) as s:
        await billing.apply_dodo_event(s, shop, f"evt_{uuid.uuid4().hex}", event, bid)
    assert (await _item_for(services, bid, card)).handler == "projectx"
    assert (await _terms(founder, business))["included"]["left"] == PLANS["growth"].limits["checks_per_month"] - 6  # type: ignore[operator]


async def wallet_used_up(session: Any, bid: uuid.UUID, n: int) -> None:
    session.add(UsageCounter(business_id=bid, metric=wallet.INCLUDED, period=current_period(), value=n))
    await session.flush()


async def test_two_presses_at_once_never_take_the_same_last_one(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _includes(services, bid, 1)
    cards = [await _card(services, bid) for _ in range(4)]
    said = await asyncio.gather(*(_send(founder, business, c) for c in cards))
    assert {r.status_code for r in said} <= {200, 409}
    with_us = [c for c in cards if (await _item_for(services, bid, c)).handler == "projectx"]
    assert len(with_us) == 1 and await _used(services, bid) == 1


async def test_a_plan_can_include_as_many_as_they_like(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _includes(services, bid, None)
    for _ in range(3):
        await _card(services, bid)
    t = await _terms(founder, business)
    assert t["enough_for"] is None and t["included"]["left"] is None
    assert (await founder.post(b(business, "/decisions/send"), json={})).json()["sent"] == 3
    assert not await _told(services, bid, "help.included_used")


@pytest.mark.parametrize(
    ("today", "then"), [(date(2026, 12, 28), date(2027, 1, 1)), (date(2026, 1, 31), date(2026, 2, 1))]
)
def test_new_ones_come_on_the_first(today: date, then: date) -> None:
    now = utcnow().replace(year=today.year, month=today.month, day=today.day)
    assert wallet.next_month(now) == then and wallet.next_month(now - timedelta(days=1)) == then


async def test_every_plan_includes_some_and_says_so(founder: Any, business: dict[str, Any]) -> None:
    counts = [PLANS[k].limits["checks_per_month"] for k in ("free", "autopilot", "growth", "scale")]
    assert all(counts) and counts == sorted(counts)  # type: ignore[type-var]
    for p in (await founder.get("/api/v1/plans")).json():
        assert f"{p['limits']['checks_per_month']} checks by our people a month" in p["highlights"]
    usage_now = (await founder.get(b(business, "/usage"))).json()["metrics"]["checks_per_month"]
    assert usage_now == {"used": 0, "limit": PLANS["scale"].limits["checks_per_month"]}
