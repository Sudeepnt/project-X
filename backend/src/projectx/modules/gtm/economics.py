"""What it costs to win a customer, and how long to earn it back (blueprint §6, marketing and growth, graded by
"cost to win a customer; months to earn it back").

Worked out from records, never estimated:
- Cost to win = ad spend in the window divided by customers won in it. Two views: all customers (blended) and only
  those whose lead came from paid ads (paid). Ad spend is the only marketing cost the books carry as its own line, so
  that is what is counted; the answer says so.
- Months to earn it back, on revenue (the books don't split direct costs by customer): for retainer customers, the
  cost to win divided by the average monthly fee; for one-time customers, "on the first deal" when the average deal
  covers the cost, otherwise it needs a repeat sale and no month count is invented.
With nobody won in the window there is no cost to win, and the answer says that instead of a number.
"""

from __future__ import annotations

from datetime import date, timedelta
from statistics import fmean
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import BusinessDep
from projectx.kernel.time import today_in
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/gtm", tags=["gtm: economics"])

PAID_SOURCES = frozenset({"ads", "ad", "paid", "paid_ads", "meta_ads", "google_ads", "facebook_ads", "instagram_ads"})


def compute(
    *,
    ad_spend: int,
    customers: int,
    paid_customers: int,
    retainer_fees: list[int],
    one_time_values: list[int],
    days: int,
    currency: str,
) -> dict[str, Any]:
    notes = ["Counts ad spend, the only marketing cost the books carry on its own line; other costs aren't included."]
    blended = ad_spend / customers if customers else None
    paid = ad_spend / paid_customers if paid_customers else None
    if not customers:
        notes.append(f"No customer was won in the last {days} days, so there is no cost to win yet.")
    elif not ad_spend:
        notes.append("No ad spend was recorded in the window, so winning customers cost nothing in ads.")
    if customers and not paid_customers and ad_spend:
        notes.append("Ad money was spent but no won customer's lead came from paid ads: the paid cost is unknown.")
    cost = paid if paid is not None else blended
    payback: dict[str, Any] = {"retainer_months": None, "one_time": None}
    if cost is not None:
        if retainer_fees:
            payback["retainer_months"] = round(cost / fmean(retainer_fees), 2) if fmean(retainer_fees) else None
        if one_time_values:
            payback["one_time"] = "on the first deal" if fmean(one_time_values) >= cost else "needs a repeat sale"
        if not retainer_fees and not one_time_values:
            notes.append("No won deal had a value, so the payback can't be worked out.")
    return {
        "window_days": days,
        "currency": currency,
        "ad_spend_minor": ad_spend,
        "customers_won": customers,
        "paid_customers_won": paid_customers,
        "cost_to_win_blended_minor": None if blended is None else round(blended),
        "cost_to_win_paid_minor": None if paid is None else round(paid),
        "months_to_earn_back": payback,
        "notes": notes,
    }


async def economics(
    session: AsyncSession, business: Business, days: int = 90, today: date | None = None
) -> dict[str, Any]:
    from projectx.modules.gtm.models.ads import AdMetricDaily
    from projectx.spine.twin.models import Contact, Deal

    today = today or today_in(business.timezone)
    since = today - timedelta(days=days)
    spend = await session.scalar(
        select(func.coalesce(func.sum(AdMetricDaily.spend_minor), 0)).where(
            AdMetricDaily.day > since, AdMetricDaily.day <= today
        )
    )
    rows = (
        await session.execute(
            select(Deal.contact_id, Deal.deal_type, Deal.value_minor, Contact.source)
            .join(Contact, Contact.id == Deal.contact_id)
            .where(Deal.status == "won", func.date(Deal.won_at) > since, func.date(Deal.won_at) <= today)
        )
    ).all()
    customers = {r[0] for r in rows}
    paid = {r[0] for r in rows if (r[3] or "").lower() in PAID_SOURCES}
    return compute(
        ad_spend=int(spend or 0),
        customers=len(customers),
        paid_customers=len(paid),
        retainer_fees=[int(r[2]) for r in rows if r[1] == "retainer" and r[2] > 0],
        one_time_values=[int(r[2]) for r in rows if r[1] != "retainer" and r[2] > 0],
        days=days,
        currency=business.currency,
    )


@router.get("/economics")
async def acquisition_economics(ctx: BusinessDep, days: int = Query(default=90, ge=7, le=365)) -> dict[str, Any]:
    """Cost to win a customer and months to earn it back, from the business's own records."""
    return await economics(ctx.session, ctx.business, days)
