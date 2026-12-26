"""The pricing test for our own plans (blueprint §14 stage 3: "a pricing test").

Staff start a test on one plan with two or more price arms (the first is the current price). A business that looks at
that plan's price is put in one arm, for good, by a hash of the test and the business, so nobody sees the price move.
Businesses already on the plan, and any business that was already paying for it, are never put in a test. A
business that subscribes to the plan while in a test counts as a conversion for its arm, at that arm's price.

The answer is revenue per visitor (price times how many who looked went on to subscribe), compared by simulation from
the counts alone (seeded by the test, so it gives the same answer every time). A winner needs every arm to have at
least ``min_per_arm`` visitors and the best arm to be best in at least 95% of simulated worlds. Concluding a test
never changes anything by itself; applying the winner (staff) makes its product the one new checkouts use.

An arm may name a ``product_id`` (the billing provider's product at that price). Without one, checkout uses the
plan's usual product and the arm is a price display test only, which the evaluation says in plain words.
"""

from __future__ import annotations

import hashlib
import random
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import utcnow
from projectx.settings import Settings
from projectx.spine.billing.plans import PLAN_ORDER, plan_for

DRAWS = 20_000
CONFIDENCE = 0.95


class PlanPriceTest(IdMixin, TimestampMixin, Base):
    """Platform-wide: our own plans, not any business's data."""

    __tablename__ = "plan_price_tests"
    __table_args__ = (Index("ix_plan_price_tests_plan", "plan_key", "status"),)

    plan_key: Mapped[str] = mapped_column(String(30))
    arms: Mapped[list[Any]] = mapped_column(default=list)  # [{name, price_usd_month, product_id?}], control first
    status: Mapped[str] = mapped_column(String(10), default="running")  # running | concluded
    min_per_arm: Mapped[int] = mapped_column(Integer, default=100)
    started_by: Mapped[uuid.UUID | None]
    concluded_at: Mapped[datetime | None]
    winner: Mapped[str | None] = mapped_column(String(40))
    applied: Mapped[bool] = mapped_column(default=False)


class PlanPriceAssignment(IdMixin, TimestampMixin, Base):
    """Which arm a business saw. Its column isn't called business_id on purpose: staff read all of them."""

    __tablename__ = "plan_price_assignments"
    __table_args__ = (Index("uq_plan_price_assignment", "test_id", "for_business_id", unique=True),)

    test_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_price_tests.id", ondelete="CASCADE"))
    for_business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    arm: Mapped[str] = mapped_column(String(40))
    subscribed_at: Mapped[datetime | None]
    price_usd_month: Mapped[int | None] = mapped_column(Integer)


def _arm_names(arms: list[dict[str, Any]]) -> list[str]:
    return [a["name"] for a in arms]


async def start(
    session: AsyncSession,
    *,
    plan_key: str,
    arms: list[dict[str, Any]],
    min_per_arm: int = 100,
    staff_id: uuid.UUID | None = None,
) -> PlanPriceTest:
    if plan_key not in PLAN_ORDER or plan_key == "free":
        raise ValidationFailed("Test a paid plan")
    if not 2 <= len(arms) <= 4:
        raise ValidationFailed("A test has two to four prices")
    clean: list[dict[str, Any]] = []
    for a in arms:
        name, price = str(a.get("name", "")).strip()[:40], a.get("price_usd_month")
        if not name or not isinstance(price, int) or not 1 <= price <= 100_000:
            raise ValidationFailed("Each price needs a name and a whole-dollar monthly price")
        clean.append({"name": name, "price_usd_month": price, "product_id": (a.get("product_id") or None)})
    if len(set(_arm_names(clean))) != len(clean):
        raise ValidationFailed("Arm names must differ")
    today = await current_price(session, plan_key)
    if clean[0]["price_usd_month"] != today["price_usd_month"]:
        raise ValidationFailed("The first arm is the current price")
    clean[0]["product_id"] = clean[0]["product_id"] or today["product_id"]  # an earlier winner's price stays charged
    if min_per_arm < 20:
        raise ValidationFailed("Wait for at least 20 visitors per price")
    if await session.scalar(
        select(PlanPriceTest.id).where(PlanPriceTest.plan_key == plan_key, PlanPriceTest.status == "running")
    ):
        raise Conflict("A test is already running on this plan")
    t = PlanPriceTest(plan_key=plan_key, arms=clean, min_per_arm=min_per_arm, started_by=staff_id)
    session.add(t)
    await session.flush()
    return t


def pick_arm(test_id: uuid.UUID, business_id: uuid.UUID, arms: list[dict[str, Any]]) -> dict[str, Any]:
    digest = hashlib.sha256(test_id.bytes + business_id.bytes).digest()
    return arms[int.from_bytes(digest[:8], "big") % len(arms)]


async def _paid_before(session: AsyncSession, business_id: uuid.UUID, plan_key: str) -> bool:
    from projectx.spine.billing.models import Subscription

    sub = await session.get(Subscription, business_id)
    return bool(sub and sub.provider_subscription_id) or plan_key == (sub.plan if sub else "free")


async def price_seen(session: AsyncSession, business_id: uuid.UUID, plan_key: str) -> dict[str, Any]:
    """What this business sees for a plan; puts it in an arm the first time if a test is running."""
    plan = plan_for(plan_key)
    base = {"plan": plan.key, "price_usd_month": plan.price_usd_month, "test": None, "product_id": None}
    winner = await _applied_winner(session, plan_key)
    t = await session.scalar(
        select(PlanPriceTest).where(PlanPriceTest.plan_key == plan_key, PlanPriceTest.status == "running")
    )
    if t is None:
        if winner is not None:
            return {**base, "price_usd_month": winner["price_usd_month"], "product_id": winner["product_id"]}
        return base
    seen = await session.scalar(
        select(PlanPriceAssignment).where(
            PlanPriceAssignment.test_id == t.id, PlanPriceAssignment.for_business_id == business_id
        )
    )
    if seen is None:
        if await _paid_before(session, business_id, plan_key):
            return base  # existing customers keep what they pay
        arm = pick_arm(t.id, business_id, t.arms)
        session.add(PlanPriceAssignment(test_id=t.id, for_business_id=business_id, arm=arm["name"]))
        await session.flush()
    else:
        arm = next((a for a in t.arms if a["name"] == seen.arm), t.arms[0])
    return {**base, "price_usd_month": arm["price_usd_month"], "product_id": arm["product_id"], "test": str(t.id)}


async def current_price(session: AsyncSession, plan_key: str) -> dict[str, Any]:
    """What a new business pays for this plan today: an earlier test's applied winner, or the plan's own price."""
    winner = await _applied_winner(session, plan_key)
    if winner is not None:
        return {"price_usd_month": winner["price_usd_month"], "product_id": winner["product_id"]}
    return {"price_usd_month": plan_for(plan_key).price_usd_month, "product_id": None}


async def plans(session: AsyncSession) -> list[dict[str, Any]]:
    """For staff: every paid plan with today's price and how many businesses pay for it now (they keep their price)."""
    from projectx.spine.billing.models import Subscription
    from projectx.spine.tenancy.models import Business

    paying = {
        str(plan): int(n)
        for plan, n in await session.execute(
            select(Subscription.plan, func.count())
            .join(Business, Business.id == Subscription.business_id)
            .where(Subscription.status.in_(("active", "past_due")), Business.practice_mode.is_(False))
            .group_by(Subscription.plan)
        )
    }
    return [
        {
            "key": key,
            "name": plan_for(key).name,
            "price_usd_month": (await current_price(session, key))["price_usd_month"],
            "paying_now": paying.get(key, 0),
        }
        for key in PLAN_ORDER
        if key != "free"
    ]


async def _applied_winner(session: AsyncSession, plan_key: str) -> dict[str, Any] | None:
    t = await session.scalar(
        select(PlanPriceTest)
        .where(PlanPriceTest.plan_key == plan_key, PlanPriceTest.applied.is_(True))
        .order_by(PlanPriceTest.concluded_at.desc())
        .limit(1)
    )
    if t is None:
        return None
    return next((a for a in t.arms if a["name"] == t.winner), None)


async def product_for(session: AsyncSession, settings: Settings, business_id: uuid.UUID, plan_key: str) -> str:
    """The billing product a new checkout should use: the arm's, an applied winner's, or the plan's usual one."""
    from projectx.spine.billing.service import product_for as usual

    seen = await price_seen(session, business_id, plan_key)
    return str(seen["product_id"]) if seen["product_id"] else usual(settings, plan_key)


async def paid_prices(session: AsyncSession) -> dict[uuid.UUID, tuple[str, int]]:
    """business -> (plan key, USD a month it actually pays): businesses that subscribed inside a test arm or after a
    winner was applied (recorded by ``on_subscribed``), so the platform's numbers match what Dodo bills."""
    out: dict[uuid.UUID, tuple[str, int]] = {}
    rows = await session.execute(
        select(PlanPriceAssignment.for_business_id, PlanPriceTest.plan_key, PlanPriceAssignment.price_usd_month)
        .join(PlanPriceTest, PlanPriceTest.id == PlanPriceAssignment.test_id)
        .where(PlanPriceAssignment.subscribed_at.is_not(None), PlanPriceAssignment.price_usd_month.is_not(None))
    )
    for bid, plan_key, price in rows:
        out[bid] = (plan_key, int(price))
    return out


async def known_products(session: AsyncSession) -> dict[str, str]:
    """product id -> plan key, for every arm of every test, so a webhook for a test price is understood."""
    out: dict[str, str] = {}
    for t in (await session.execute(select(PlanPriceTest))).scalars():
        for a in t.arms:
            if a.get("product_id"):
                out[a["product_id"]] = t.plan_key
    return out


async def on_subscribed(session: AsyncSession, business_id: uuid.UUID, plan_key: str) -> None:
    """Called when a business's plan becomes ``plan_key``: counts for the arm it was in."""
    row = (
        await session.execute(
            select(PlanPriceAssignment, PlanPriceTest)
            .join(PlanPriceTest, PlanPriceTest.id == PlanPriceAssignment.test_id)
            .where(
                PlanPriceAssignment.for_business_id == business_id,
                PlanPriceTest.plan_key == plan_key,
                PlanPriceAssignment.subscribed_at.is_(None),
            )
            .with_for_update(of=PlanPriceAssignment)
        )
    ).first()
    if row is None:
        winner = await session.scalar(
            select(PlanPriceTest)
            .where(PlanPriceTest.plan_key == plan_key, PlanPriceTest.applied.is_(True))
            .order_by(PlanPriceTest.concluded_at.desc())
            .limit(1)
        )
        arm = next((x for x in winner.arms if x["name"] == winner.winner), None) if winner else None
        if winner is not None and arm is not None:  # joined after a winner was applied: it pays the winner's price
            existing = await session.scalar(
                select(PlanPriceAssignment).where(
                    PlanPriceAssignment.test_id == winner.id, PlanPriceAssignment.for_business_id == business_id
                )
            )
            if existing is None:
                session.add(
                    PlanPriceAssignment(
                        test_id=winner.id,
                        for_business_id=business_id,
                        arm=str(arm["name"]),
                        subscribed_at=utcnow(),
                        price_usd_month=arm["price_usd_month"],
                    )
                )
        return
    a, t = row
    if t.status != "running":
        return
    a.subscribed_at = utcnow()
    a.price_usd_month = next((x["price_usd_month"] for x in t.arms if x["name"] == a.arm), None)


def best_probability(counts: dict[str, tuple[int, int]], prices: dict[str, int], seed: int) -> dict[str, float]:
    """For each arm, the share of simulated worlds in which it earns the most per visitor."""
    rng = random.Random(seed)  # noqa: S311 - a seeded simulation, not security
    wins = dict.fromkeys(counts, 0)
    for _ in range(DRAWS):
        draws = {
            name: prices[name] * rng.betavariate(1 + conv, 1 + max(shown - conv, 0))
            for name, (shown, conv) in counts.items()
        }
        wins[max(draws, key=lambda k: draws[k])] += 1
    return {k: v / DRAWS for k, v in wins.items()}


async def evaluate(session: AsyncSession, test_id: uuid.UUID) -> dict[str, Any]:
    t = await session.get(PlanPriceTest, test_id)
    if t is None:
        raise NotFound("Test not found")
    rows = list(
        (await session.execute(select(PlanPriceAssignment).where(PlanPriceAssignment.test_id == t.id))).scalars()
    )
    counts = {a["name"]: (0, 0) for a in t.arms}
    for r in rows:
        shown, conv = counts.get(r.arm, (0, 0))
        counts[r.arm] = (shown + 1, conv + (1 if r.subscribed_at else 0))
    prices = {a["name"]: int(a["price_usd_month"]) for a in t.arms}
    seed = int.from_bytes(t.id.bytes[:8], "big")
    probs = best_probability(counts, prices, seed) if any(c[0] for c in counts.values()) else dict.fromkeys(counts, 0.0)
    arms_out = []
    for a in t.arms:
        shown, conv = counts[a["name"]]
        rate = conv / shown if shown else 0.0
        arms_out.append(
            {
                "name": a["name"],
                "price_usd_month": prices[a["name"]],
                "visitors": shown,
                "subscribed": conv,
                "conversion": round(rate, 4),
                "revenue_per_visitor_usd": round(rate * prices[a["name"]], 4),
                "chance_best": round(probs[a["name"]], 3),
                "charges_this_price": bool(a.get("product_id")),
            }
        )
    enough = all(c[0] >= t.min_per_arm for c in counts.values())
    leader = max(arms_out, key=lambda x: x["chance_best"])
    ready = enough and leader["chance_best"] >= CONFIDENCE
    if not enough:
        short = [n for n, c in counts.items() if c[0] < t.min_per_arm]
        why = f"Not enough visitors yet in: {', '.join(short)} (needs {t.min_per_arm} each)."
    elif not ready:
        why = f"No price is clearly best yet (the best is best in {leader['chance_best']:.0%} of simulations)."
    else:
        why = f"{leader['name']} earns the most per visitor, in {leader['chance_best']:.0%} of simulations."
    return {
        "test_id": str(t.id),
        "plan": t.plan_key,
        "started_at": t.created_at.isoformat(),
        "concluded_at": t.concluded_at.isoformat() if t.concluded_at else None,
        "needed_per_price": t.min_per_arm,
        "status": t.status,
        "arms": arms_out,
        "ready": ready,
        "winner": t.winner or (leader["name"] if ready else None),
        "applied": t.applied,
        "why": why,
        "note": None
        if all(x["charges_this_price"] for x in arms_out[1:])
        else "Some prices have no billing product: they change what people see, not what they are charged.",
    }


async def conclude(session: AsyncSession, test_id: uuid.UUID, *, winner: str | None = None) -> PlanPriceTest:
    t = await session.get(PlanPriceTest, test_id, with_for_update=True)
    if t is None:
        raise NotFound("Test not found")
    if t.status != "running":
        raise Conflict("Already concluded")
    ev = await evaluate(session, test_id)
    chosen = winner or ev["winner"]
    if chosen is None or chosen not in _arm_names(t.arms):
        raise ValidationFailed("No clear winner yet; name one to end the test anyway")
    if winner and not ev["ready"] and winner != t.arms[0]["name"]:
        raise ValidationFailed("The data doesn't support this price yet; keep the current price or keep testing")
    t.status, t.winner, t.concluded_at = "concluded", chosen, utcnow()
    return t


async def apply(session: AsyncSession, test_id: uuid.UUID) -> PlanPriceTest:
    t = await session.get(PlanPriceTest, test_id, with_for_update=True)
    if t is None or t.status != "concluded" or t.winner is None:
        raise NotFound("No concluded test")
    arm = next(a for a in t.arms if a["name"] == t.winner)
    if arm["price_usd_month"] != plan_for(t.plan_key).price_usd_month and not arm.get("product_id"):
        raise ValidationFailed("Add a billing product for the winning price first, so people are charged it")
    t.applied = True
    return t
