"""Plans, limits and feature gates. One bill per business, whatever modules it uses.

GTM tiers follow the GTM plan: Autopilot (AI makes and posts the content), Growth (goals,
campaign library, CRM, nurture, learning) and Scale (ads, outreach, partnerships, deeper
attribution). Ad spend is never inside the price: Meta and Google bill the customer directly;
Scale adds a small management share of ad spend. Prices are starting points to test.

Every plan includes a number of checks by our people a month (``checks_per_month``): the client pays so that we take
care of most things, so sending work to us works from the first day. After those, each one comes from the prepaid help
balance (`bench/wallet.py`). ``None`` there means as many as they like.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import QuotaExceeded
from projectx.spine.billing.models import UsageCounter
from projectx.spine.tenancy.models import Business

UNLIMITED = None


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    tagline: str
    price_usd_month: int
    limits: dict[str, int | None]
    features: frozenset[str]
    ad_spend_share_bps: int = 0
    highlights: tuple[str, ...] = field(default_factory=tuple)


_BASE = frozenset({"brand_book", "content_calendar", "publishing", "basic_analytics", "approvals", "landing_pages"})
_AUTOPILOT = _BASE | {"repurposing", "newsletter", "link_tracking", "holiday_calendar"}
_GROWTH = _AUTOPILOT | {
    "goals",
    "campaign_library",
    "pacing",
    "crm",
    "sequences",
    "whatsapp",
    "discord_bot",
    "learning",
    "experiments",
    "inbox",
    "weekly_report",
    "public_dashboard",
    "media_kit",
}
_SCALE = _GROWTH | {"ads", "retargeting", "outreach", "partnerships", "attribution_advanced", "priority_review"}

PLANS: dict[str, Plan] = {
    "free": Plan(
        "free",
        "Free",
        "Try it on one channel",
        0,
        {
            "platforms": 1,
            "posts_per_month": 10,
            "ai_daily_cents": 25,
            "contacts": 250,
            "seats": 1,
            "checks_per_month": 5,
            "landing_pages": 1,
            "emails_per_month": 500,
        },
        _BASE,
        highlights=("1 channel", "About 10 posts a month", "Brand book and calendar", "5 checks by our people a month"),
    ),
    "autopilot": Plan(
        "autopilot",
        "Autopilot",
        "AI makes and posts your content",
        29,
        {
            "platforms": 3,
            "posts_per_month": 90,
            "ai_daily_cents": 100,
            "contacts": 1_000,
            "seats": 2,
            "checks_per_month": 20,
            "landing_pages": 3,
            "emails_per_month": 5_000,
        },
        _AUTOPILOT,
        highlights=(
            "3 channels",
            "90 posts a month",
            "Newsletter and tracked links",
            "20 checks by our people a month",
        ),
    ),
    "growth": Plan(
        "growth",
        "Growth",
        "Goals, campaigns, CRM and nurture that learn",
        99,
        {
            "platforms": 8,
            "posts_per_month": 400,
            "ai_daily_cents": 400,
            "contacts": 10_000,
            "seats": 5,
            "checks_per_month": 80,
            "landing_pages": 25,
            "emails_per_month": 50_000,
        },
        _GROWTH,
        highlights=(
            "Goal engine and pacing",
            "Campaign library",
            "CRM, sequences, Discord bot",
            "80 checks by our people a month",
        ),
    ),
    "scale": Plan(
        "scale",
        "Scale",
        "Ads, outreach and partnerships on top",
        299,
        {
            "platforms": UNLIMITED,
            "posts_per_month": 2_000,
            "ai_daily_cents": 1_500,
            "contacts": 100_000,
            "seats": 15,
            "checks_per_month": 300,
            "landing_pages": UNLIMITED,
            "emails_per_month": 250_000,
        },
        _SCALE,
        ad_spend_share_bps=700,
        highlights=("Meta and Google ads with caps", "Outreach and partnerships", "300 checks by our people a month"),
    ),
}

PLAN_ORDER = ("free", "autopilot", "growth", "scale")


def plan_for(key: str) -> Plan:
    return PLANS.get(key, PLANS["free"])


def entitlements(business: Business) -> Plan:
    """What this business has: its plan, with anything agreed for it alone (``Business.terms``) on top. Every limit,
    feature and price of a business is read through here, so a new way of charging is a change in one place.

    Terms: ``{"price_usd_month": 79, "limits": {"seats": 40}, "features": ["ads"], "ad_spend_share_bps": 0}``."""
    plan = plan_for(business.plan)
    terms = business.terms
    if not terms:
        return plan
    return replace(
        plan,
        price_usd_month=int(terms.get("price_usd_month", plan.price_usd_month)),
        limits={**plan.limits, **(terms.get("limits") or {})},
        features=plan.features | frozenset(terms.get("features") or ()),
        ad_spend_share_bps=int(terms.get("ad_spend_share_bps", plan.ad_spend_share_bps)),
    )


def cheapest_plan_with(feature: str) -> Plan | None:
    for key in PLAN_ORDER:
        if feature in PLANS[key].features:
            return PLANS[key]
    return None


def require_feature(business: Business, feature: str) -> None:
    plan = entitlements(business)
    if feature not in plan.features:
        upgrade = cheapest_plan_with(feature)
        hint = f" Upgrade to {upgrade.name} to use it." if upgrade else ""
        raise QuotaExceeded(
            f"Your {plan.name} plan doesn't include this.{hint}",
            extra={"feature": feature, "upgrade_to": upgrade.key if upgrade else None},
        )


def current_period(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m")


async def usage(session: AsyncSession, business_id: uuid.UUID, metric: str, period: str | None = None) -> int:
    value = await session.scalar(
        select(UsageCounter.value).where(
            UsageCounter.business_id == business_id,
            UsageCounter.metric == metric,
            UsageCounter.period == (period or current_period()),
        )
    )
    return int(value or 0)


# Limits on how many of something exist (checked against live counts), not how many happened this month.
STOCK_METRICS = frozenset({"platforms", "contacts", "landing_pages", "seats"})


async def current_counts(session: AsyncSession, business_id: uuid.UUID) -> dict[str, int]:
    from sqlalchemy import func

    from projectx.spine.modules import modules
    from projectx.spine.tenancy.models import Membership

    counts = {
        "seats": int(
            await session.scalar(
                select(func.count()).select_from(Membership).where(Membership.business_id == business_id)
            )
            or 0
        )
    }
    for module in modules():
        if module.usage_counts is not None:
            counts.update(await module.usage_counts(session, business_id))
    return counts


async def used(session: AsyncSession, business_id: uuid.UUID, metric: str) -> int:
    if metric in STOCK_METRICS:
        return (await current_counts(session, business_id)).get(metric, 0)
    return await usage(session, business_id, metric)


async def remaining(session: AsyncSession, business: Business, metric: str) -> int | None:
    """How many more the plan allows; None means unlimited."""
    limit = entitlements(business).limits.get(metric)
    if limit is None:
        return None
    return max(limit - await used(session, business.id, metric), 0)


async def check_quota(session: AsyncSession, business: Business, metric: str, amount: int = 1) -> None:
    plan = entitlements(business)
    limit = plan.limits.get(metric)
    if limit is None:
        return
    current = await used(session, business.id, metric)
    if current + amount > limit:
        nxt = next(
            (
                PLANS[k]
                for k in PLAN_ORDER[PLAN_ORDER.index(plan.key) + 1 :]
                if (PLANS[k].limits.get(metric) or 10**12) > limit
            ),
            None,
        )
        when = "" if metric in STOCK_METRICS else " this month"
        raise QuotaExceeded(
            f"Your {plan.name} plan allows {limit} {metric.replace('_', ' ')}{when}; you're at {current}."
            + (f" {nxt.name} raises it." if nxt else ""),
            extra={"metric": metric, "limit": limit, "used": current, "upgrade_to": nxt.key if nxt else None},
        )


NUDGE_AT = 0.8


async def add_usage(session: AsyncSession, business_id: uuid.UUID, metric: str, amount: int = 1) -> int:
    stmt = insert(UsageCounter).values(business_id=business_id, metric=metric, period=current_period(), value=amount)
    stmt = stmt.on_conflict_do_update(
        index_elements=[UsageCounter.business_id, UsageCounter.metric, UsageCounter.period],
        set_={"value": UsageCounter.value + amount},
    )
    await session.execute(stmt)
    used = await usage(session, business_id, metric)
    await _nudge_if_crossed(session, business_id, metric, before=used - amount, after=used)
    return used


async def _nudge_if_crossed(
    session: AsyncSession, business_id: uuid.UUID, metric: str, *, before: int, after: int
) -> None:
    """One heads-up per metric per month, the moment usage crosses 80% of the plan's limit."""
    business = await session.get(Business, business_id)
    if business is None:
        return
    plan = entitlements(business)
    limit = plan.limits.get(metric)
    if not limit or not (before < limit * NUDGE_AT <= after):
        return
    from projectx.spine.notifications.service import notify

    nxt = next((PLANS[k] for k in PLAN_ORDER[PLAN_ORDER.index(plan.key) + 1 :]), None)
    label = metric.replace("_", " ")
    await notify(
        session,
        business_id,
        kind="billing.usage_nudge",
        level="warning",
        title=f"You've used {after} of {limit} {label} this month",
        body=f"{nxt.name} raises the limit." if nxt else "Limits reset at the start of next month.",
        link="/settings?tab=plan",
    )
