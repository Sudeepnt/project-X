"""The platform's own numbers, for staff (blueprint §12 business model, §15 "compute outruns revenue").

Revenue (subscriptions at plan price, plus desk fees, village fees and the success share), compute cost, margin,
business churn, and unit economics per plan against the 20% rule: compute must stay under a fifth of what a
business pays. Tenant data is read one business at a time, under that business's row security.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from projectx.services import Services

COMPUTE_SHARE = 0.2


async def compute(services: Services, now: datetime) -> dict[str, Any]:
    from projectx.spine.billing.models import Subscription
    from projectx.spine.billing.plans import plan_for
    from projectx.spine.desk.models import PlatformCharge
    from projectx.spine.gateway.models import ModelCall
    from projectx.spine.tenancy.models import Business

    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_ago = now - timedelta(days=30)
    async with services.db.session() as session:
        businesses = (
            await session.execute(select(Business.id, Business.plan, Business.practice_mode, Business.status))
        ).all()
        subs = {s.business_id: s for s in (await session.execute(select(Subscription))).scalars()}
        from projectx.spine.billing.pricing_test import paid_prices

        paid = await paid_prices(session)  # what price-test arms and applied winners really charge

    charges: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    per_plan: dict[str, dict[str, Any]] = defaultdict(lambda: {"businesses": 0, "compute_usd": 0.0, "over_20pct": 0})
    total_compute = 0.0
    mrr = 0.0
    paying = cancelled_30d = active = 0
    for bid, plan_key, practice, status in businesses:
        sub = subs.get(bid)
        if sub is not None and sub.status == "cancelled" and sub.updated_at >= month_ago and sub.plan == "free":
            cancelled_30d += 1
        if status != "active" or practice:
            continue
        active += 1
        plan = plan_for(plan_key)
        price = float(plan.price_usd_month)
        if bid in paid and paid[bid][0] == plan.key:
            price = float(paid[bid][1])
        if price > 0 and sub is not None and sub.status in ("active", "past_due"):
            paying += 1
            mrr += price
        async with services.db.tenant(bid) as session:
            micro = await session.scalar(
                select(func.coalesce(func.sum(ModelCall.cost_micro_usd), 0)).where(ModelCall.created_at >= month_start)
            )
            rows = (
                await session.execute(
                    select(PlatformCharge.kind, PlatformCharge.currency, func.sum(PlatformCharge.amount_minor))
                    .where(PlatformCharge.created_at >= month_start, PlatformCharge.status != "waived")
                    .group_by(PlatformCharge.kind, PlatformCharge.currency)
                )
            ).all()
        usd = int(micro or 0) / 1e6
        total_compute += usd
        p = per_plan[plan.key]
        p["businesses"] += 1
        p["compute_usd"] += usd
        p["price_usd"] = price
        if price > 0 and usd > price * COMPUTE_SHARE:
            p["over_20pct"] += 1
        elif price == 0 and usd > 0:
            p["over_20pct"] += 1  # a free business costs us something
        for kind, currency, amount in rows:
            charges[kind][currency] += int(amount or 0)

    fees_usd = sum(v.get("USD", 0) for v in charges.values()) / 100
    revenue = mrr + fees_usd
    return {
        "month": month_start.strftime("%Y-%m"),
        "businesses": {"active": active, "paying": paying},
        "revenue": {
            "subscriptions_usd": round(mrr, 2),
            "fees_by_kind_minor": {k: dict(v) for k, v in charges.items()},  # desk, village, success share
            "total_usd": round(revenue, 2),  # fees in other currencies are listed above, not converted
        },
        "compute_usd_this_month": round(total_compute, 4),
        "gross_margin_usd": round(revenue - total_compute, 2),
        "compute_share_of_revenue": round(total_compute / revenue, 3) if revenue else None,
        "churn_30d": round(cancelled_30d / (paying + cancelled_30d), 3) if paying + cancelled_30d else None,
        "unit_economics": [
            {
                "plan": key,
                "businesses": p["businesses"],
                "price_usd": p.get("price_usd", 0.0),
                "compute_usd_per_business": round(p["compute_usd"] / p["businesses"], 4) if p["businesses"] else 0,
                "compute_share": round(p["compute_usd"] / p["businesses"] / p["price_usd"], 3)
                if p["businesses"] and p.get("price_usd")
                else None,
                "businesses_over_20pct": p["over_20pct"],
            }
            for key, p in sorted(per_plan.items())
        ],
        "as_of": now.isoformat(),
    }
