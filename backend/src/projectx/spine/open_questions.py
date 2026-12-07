"""The four things nobody knows yet (blueprint §15), measured from the platform's own records so each gate in §14 can
answer its question cheaply instead of by argument.

1. Do supervised loops keep customers for years, not weeks?
   Businesses that are old enough, read from subscriptions: the share still paying after 6 months and after 12, and the
   monthly churn that implies. The target is under 5% a month.
2. Do small models become reliable enough for finance-type work, or stay on the upper rungs?
   Model calls for money-adjacent tasks (finance, legal, compliance, people, strategy) over 90 days: how many were
   answered on the cheapest rung, how often a cheap answer failed its check, and what our own trained models scored.
3. Do deals between agents create real value outside a simulation?
   Village deals that both founders signed and that were paid, their total value and the share of deals that closed.
4. Which legal structure for the professional desk holds in each country?
   Staff record, per country, whether a lawyer confirmed the structure (software fee from us, the professional bills the
   client for professional work, who is liable for what). The report shows each country's professionals and engagements
   next to it, and flags a country that is serving work without a confirmed structure.

Each answer carries a verdict: ``not_enough_data`` until the minimum is reached, then ``holding`` or ``failing`` against
the blueprint's target. Nothing here changes behaviour; it is the instrument the gates read.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, TimestampMixin
from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.services import Services

MIN_COHORT = 30  # businesses old enough to say anything about retention
MIN_CALLS = 200  # model calls before a reliability rate means something
MIN_DEALS = 10
CHURN_TARGET = 0.05
CHEAP_FAIL_LIMIT = 0.05
OWN_MODEL_PASS = 0.95
MONEY_TASKS = ("finance.", "legal.", "compliance.", "people.", "strategy.")
DEFAULT_FEE_MODEL = (
    "We charge the business a software fee; the professional bills the client for professional work. "
    "The professional is liable for what they sign, the platform for software faults, each with its own insurance."
)
STATUSES = ("unreviewed", "confirmed", "rejected")


class DeskCountryStructure(TimestampMixin, Base):
    """A lawyer's answer, per country, on how the professional desk may be structured. Not a tenant table."""

    __tablename__ = "desk_country_structures"

    country: Mapped[str] = mapped_column(String(2), primary_key=True)
    status: Mapped[str] = mapped_column(String(12), default="unreviewed")  # unreviewed | confirmed | rejected
    counsel: Mapped[str] = mapped_column(String(200), default="")
    confirmed_on: Mapped[date | None] = mapped_column(Date)
    fee_model: Mapped[str] = mapped_column(Text, default=DEFAULT_FEE_MODEL)
    liability_note: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[uuid.UUID | None]


def _verdict(n: int, needed: int, holding: bool) -> str:
    return "not_enough_data" if n < needed else ("holding" if holding else "failing")


async def retention(session: AsyncSession, now: datetime) -> dict[str, Any]:
    from projectx.spine.billing.models import Subscription
    from projectx.spine.tenancy.models import Business

    rows = (
        await session.execute(
            select(Business.created_at, Subscription.plan, Subscription.status)
            .join(Subscription, Subscription.business_id == Business.id)
            .where(Business.practice_mode.is_(False), Business.status != "deleted")
        )
    ).all()

    def cohort(months: int) -> tuple[int, int]:
        old = [r for r in rows if r.created_at <= now - timedelta(days=30 * months)]
        kept = [r for r in old if r.plan != "free" and r.status in ("active", "past_due")]
        return len(old), len(kept)

    out: dict[str, Any] = {}
    for months in (6, 12):
        n, kept = cohort(months)
        share = round(kept / n, 3) if n else None
        out[f"after_{months}_months"] = {
            "businesses": n,
            "still_paying": kept,
            "share": share,
            "monthly_churn": round(1 - (share ** (1 / months)), 4) if share else (1.0 if n else None),
        }
    n6 = out["after_6_months"]
    churn = n6["monthly_churn"]
    return {
        "question": "Do supervised loops keep customers for years, not weeks?",
        "target": f"monthly churn under {CHURN_TARGET:.0%}",
        **out,
        "verdict": _verdict(n6["businesses"], MIN_COHORT, churn is not None and churn < CHURN_TARGET),
        "needs": f"{MIN_COHORT} businesses at least 6 months old",
    }


async def small_models(services: Services, now: datetime) -> dict[str, Any]:
    from sqlalchemy import or_

    from projectx.spine.gateway.models import ModelCall
    from projectx.spine.gateway.own_models import TaskModel
    from projectx.spine.tenancy.models import Business

    since = now - timedelta(days=90)
    money = [ModelCall.task.like(f"{p}%") for p in MONEY_TASKS]
    async with services.db.session() as session:
        ids = list((await session.execute(select(Business.id).where(Business.status != "deleted"))).scalars())
    counts: dict[tuple[str, str], int] = {}
    for bid in ids:  # model calls are tenant data: read each business's own, add up only counts
        async with services.db.tenant(bid) as session:
            for rung, status, n in await session.execute(
                select(ModelCall.rung, ModelCall.status, func.count())
                .where(ModelCall.created_at >= since, ModelCall.cached.is_(False), or_(*money))
                .group_by(ModelCall.rung, ModelCall.status)
            ):
                counts[(str(rung), str(status))] = counts.get((str(rung), str(status)), 0) + int(n)
    total = sum(counts.values())
    cheap = [(s, n) for (r, s), n in counts.items() if r == "small"]
    cheap_n = sum(n for _, n in cheap)
    cheap_failed = sum(n for s, n in cheap if s in ("verifier_failed", "second_look_failed", "error"))
    async with services.db.session() as session:
        models = (
            await session.execute(
                select(TaskModel.task, TaskModel.status, TaskModel.pass_rate).where(
                    or_(*[TaskModel.task.like(f"{p}%") for p in MONEY_TASKS])
                )
            )
        ).all()
    live = [(t, p) for t, s, p in models if s == "live" and p is not None]
    rate = round(cheap_failed / cheap_n, 4) if cheap_n else None
    own_ok = all(p >= OWN_MODEL_PASS for _, p in live) if live else True
    return {
        "question": "Do small models become reliable enough for finance-type work, or stay on the upper rungs?",
        "target": f"a cheap answer fails its check under {CHEAP_FAIL_LIMIT:.0%} of the time; "
        f"own models pass {OWN_MODEL_PASS:.0%}",
        "calls_90_days": total,
        "answered_on_cheapest_rung": cheap_n,
        "cheap_failure_rate": rate,
        "own_models_live": [{"task": t, "pass_rate": p} for t, p in live],
        "verdict": _verdict(cheap_n, MIN_CALLS, rate is not None and rate < CHEAP_FAIL_LIMIT and own_ok),
        "needs": f"{MIN_CALLS} cheapest-rung calls on money-adjacent tasks in 90 days",
    }


async def village(session: AsyncSession) -> dict[str, Any]:
    from projectx.modules.network.village_models import VillageDealState

    rows = (await session.execute(select(VillageDealState))).scalars().all()
    started = len(rows)
    paid = [d for d in rows if d.paid_at is not None]
    signed = [d for d in rows if d.buyer_signed_at and d.seller_signed_at]
    by_currency: dict[str, int] = {}
    for d in paid:
        by_currency[d.currency or "?"] = by_currency.get(d.currency or "?", 0) + int(d.price_minor or 0)
    share = round(len(paid) / started, 3) if started else None
    return {
        "question": "Do deals between agents create real value outside a simulation?",
        "target": "deals that both founders sign get paid through the platform",
        "deals_started": started,
        "signed_by_both": len(signed),
        "paid": len(paid),
        "paid_value_minor": by_currency,
        "paid_share_of_started": share,
        "verdict": _verdict(started, MIN_DEALS, len(paid) >= 1 and (len(paid) / max(len(signed), 1)) >= 0.5),
        "needs": f"{MIN_DEALS} deals started between members",
    }


async def desk(session: AsyncSession) -> dict[str, Any]:
    from projectx.spine.desk.models import DeskQueueItem, Professional

    structures = {s.country: s for s in (await session.execute(select(DeskCountryStructure))).scalars()}
    pros: dict[str, int] = {}
    for country, n in await session.execute(
        select(Professional.country, func.count())
        .where(Professional.status == "verified")
        .group_by(Professional.country)
    ):
        pros[str(country)] = int(n)
    served: dict[str, int] = {}
    for country, n in await session.execute(
        select(DeskQueueItem.country, func.count()).group_by(DeskQueueItem.country)
    ):
        served[str(country)] = int(n)
    countries = sorted(set(structures) | set(pros) | set(served))
    items = []
    for c in countries:
        st = structures.get(c)
        status = st.status if st else "unreviewed"
        items.append(
            {
                "country": c,
                "structure": status,
                "counsel": st.counsel if st else "",
                "confirmed_on": st.confirmed_on.isoformat() if st and st.confirmed_on else None,
                "verified_professionals": pros.get(c, 0),
                "engagements": served.get(c, 0),
                "serving_without_confirmation": status != "confirmed" and (served.get(c, 0) > 0 or pros.get(c, 0) > 0),
            }
        )
    flagged = [i["country"] for i in items if i["serving_without_confirmation"]]
    confirmed = [i for i in items if i["structure"] == "confirmed"]
    return {
        "question": "Which legal structure for the professional desk holds in each country?",
        "target": "a lawyer has confirmed the structure in every country that has professionals or engagements",
        "default_structure": DEFAULT_FEE_MODEL,
        "countries": items,
        "without_confirmation": flagged,
        "verdict": _verdict(len(items), 1, not flagged and bool(confirmed)),
        "needs": "at least one country with a professional or an engagement",
    }


async def report(services: Services, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    small = await small_models(services, now)
    async with services.db.session() as session:
        return {
            "retention": await retention(session, now),
            "small_models": small,
            "village": await village(session),
            "desk_structure": await desk(session),
            "note": "Each gate in the build sequence exists to answer one of these cheaply.",
        }


async def set_structure(
    session: AsyncSession,
    country: str,
    *,
    status: str,
    counsel: str,
    user_id: uuid.UUID,
    liability_note: str = "",
    notes: str = "",
    fee_model: str | None = None,
) -> DeskCountryStructure:
    country = country.strip().upper()
    if len(country) != 2 or not country.isalpha():
        raise ValidationFailed("A country is its two-letter code", extra={"field": "country"})
    if status not in STATUSES:
        raise ValidationFailed("Status is unreviewed, confirmed or rejected", extra={"field": "status"})
    if status == "confirmed" and not counsel.strip():
        raise ValidationFailed("Say which lawyer confirmed it", extra={"field": "counsel"})
    row = await session.get(DeskCountryStructure, country, with_for_update=True)
    if row is None:
        row = DeskCountryStructure(country=country)
        session.add(row)
    row.status, row.counsel = status, counsel.strip()[:200]
    row.confirmed_on = utcnow().date() if status == "confirmed" else None
    row.liability_note, row.notes, row.updated_by = liability_note[:4000], notes[:4000], user_id
    if fee_model:
        row.fee_model = fee_model[:4000]
    await session.flush()
    return row
