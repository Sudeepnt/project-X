"""The demand check and the entry rule (blueprint sections 12 and 13).

Before building a business, prove someone wants it: a simple page collects sign-ups (a GTM landing page, so
views and sign-ups are counted by the page itself), and the founder logs real conversations with possible
buyers or sponsors. It passes when both targets are met by the deadline (100 sign-ups and 3 interested
conversations by default) and fails if the deadline passes first. Counting is code; no model decides.

The entry rule: the platform admits businesses that already earn, or that passed a demand check.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.modules.strategy.models import DemandCheck
from projectx.spine.brain.words import count
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business

OUTCOMES = ("interested", "committed", "not_interested")
COUNTS = ("interested", "committed")


class DemandChecked(EventData):
    check_id: str
    status: str
    signups: int
    conversations: int


register_event("strategy.demand.decided", "A demand check passed or failed", DemandChecked)


async def _page(session: AsyncSession, page_id: uuid.UUID | None) -> Any:
    from projectx.modules.gtm.models import LandingPage

    return await session.get(LandingPage, page_id) if page_id else None


async def progress(session: AsyncSession, c: DemandCheck, today: date) -> dict[str, Any]:
    page = await _page(session, c.landing_page_id)
    signups = int(page.submissions) if page else 0
    views = int(page.views) if page else 0
    good = sum(1 for x in c.conversations if x.get("outcome") in COUNTS)
    met = signups >= c.target_signups and good >= c.target_conversations
    return {
        "signups": signups,
        "views": views,
        "signup_rate": round(signups / views, 3) if views else None,
        "conversations": good,
        "conversations_logged": len(c.conversations),
        "signups_needed": max(c.target_signups - signups, 0),
        "conversations_needed": max(c.target_conversations - good, 0),
        "days_left": (c.deadline - today).days,
        "met": met,
    }


async def start(
    session: AsyncSession,
    business: Business,
    *,
    idea: str,
    promise: str,
    page_id: uuid.UUID | None,
    target_signups: int,
    target_conversations: int,
    days: int,
    user_id: uuid.UUID,
) -> DemandCheck:
    if page_id is not None and await _page(session, page_id) is None:
        raise ValidationFailed("That landing page doesn't exist")
    if not 7 <= days <= 180:
        raise ValidationFailed("Give the check 7 to 180 days")
    c = DemandCheck(
        business_id=business.id,
        idea=idea,
        promise=promise,
        landing_page_id=page_id,
        target_signups=target_signups,
        target_conversations=target_conversations,
        deadline=today_in(business.timezone) + timedelta(days=days),
    )
    session.add(c)
    await session.flush()
    return c


async def change(session: AsyncSession, c: DemandCheck, *, page_id: uuid.UUID | None, stop: bool) -> None:
    if c.status != "running":
        raise ValidationFailed(f"This check is {c.status}")
    if page_id is not None:
        if await _page(session, page_id) is None:
            raise ValidationFailed("That landing page doesn't exist")
        c.landing_page_id = page_id
    if stop:
        c.status = "stopped"


async def log_conversation(session: AsyncSession, c: DemandCheck, *, who: str, outcome: str, note: str) -> None:
    if outcome not in OUTCOMES:
        raise ValidationFailed(f"Outcome is one of: {', '.join(OUTCOMES)}")
    if c.status != "running":
        raise ValidationFailed(f"This check is {c.status}")
    c.conversations = [
        *c.conversations,
        {"at": utcnow().isoformat(), "who": who[:200], "outcome": outcome, "note": note[:2000]},
    ]


async def evaluate(session: AsyncSession, business: Business, c: DemandCheck) -> dict[str, Any]:
    """Pass as soon as both targets are met; fail once the deadline passes without them."""
    today = today_in(business.timezone)
    p = await progress(session, c, today)
    if c.status == "running" and (p["met"] or today > c.deadline):
        c.status = "passed" if p["met"] else "failed"
        c.result = {**p, "decided_on": today.isoformat()}
        data = {"check_id": str(c.id), "status": c.status, "signups": p["signups"], "conversations": p["conversations"]}
        await append(
            session,
            business_id=business.id,
            type="strategy.demand.decided",
            actor=Actor.system("demand"),
            subject=("demand_check", c.id),
            data=data,
        )
        verdict = (
            "Both targets are met: build it."
            if c.status == "passed"
            else ("The time is up. Change the promise or the audience before building.")
        )
        await notify(
            session,
            business.id,
            kind="strategy.demand",
            level="success" if c.status == "passed" else "warning",
            title=f"{'People want it' if c.status == 'passed' else 'Not enough interest'}: {c.idea[:120]}",
            body=f"{count(p['signups'], 'sign-up', 'sign-ups')} and "
            f"{count(p['conversations'], 'good conversation', 'good conversations')}. {verdict}",
            link=f"/strategy/{c.id}",
        )
    return p


async def daily(session: AsyncSession, business: Business) -> None:
    for c in (await session.execute(select(DemandCheck).where(DemandCheck.status == "running"))).scalars():
        await evaluate(session, business, c)


async def get(session: AsyncSession, check_id: uuid.UUID) -> DemandCheck:
    c = await session.get(DemandCheck, check_id, with_for_update=True)
    if c is None:
        raise NotFound("Demand check not found")
    return c


async def entry(session: AsyncSession, business: Business) -> dict[str, Any]:
    """Already earning, or passed a demand check: the rule that protects churn."""
    from projectx.modules.finance.models import Invoice
    from projectx.spine.twin.models import Payment

    since = utcnow() - timedelta(days=90)
    paid = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
            Payment.status == "succeeded", Payment.paid_at >= since
        )
    )
    invoiced = await session.scalar(
        select(func.coalesce(func.sum(Invoice.paid_minor), 0)).where(Invoice.paid_at >= since)
    )
    passed = await session.scalar(select(func.count()).select_from(DemandCheck).where(DemandCheck.status == "passed"))
    earning = int(paid or 0) + int(invoiced or 0) > 0
    return {
        "admitted": earning or bool(passed),
        "earning": earning,
        "demand_checks_passed": int(passed or 0),
        "why": "Earning in the last 90 days."
        if earning
        else "Passed a demand check."
        if passed
        else "Not yet: start earning or pass a demand check (a page with 100 sign-ups and 3 real conversations).",
    }


def view(c: DemandCheck) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "idea": c.idea,
        "promise": c.promise,
        "landing_page_id": str(c.landing_page_id) if c.landing_page_id else None,
        "target_signups": c.target_signups,
        "target_conversations": c.target_conversations,
        "deadline": c.deadline.isoformat(),
        "status": c.status,
        "conversations": c.conversations,
        "result": c.result,
    }
