"""The coach: once a week, a short note to the founder on what changed in the business, why, and what it means
(blueprint section 10: the founder gets better at business while the system gets better at their business).

Written by code from the week's records, so every number in it is real and it costs nothing to send:
the scorecard against last week, shifts the change detector saw, forecasts that came true or missed, and
the founder's own corrections (the reasons they gave for turning cards down).
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from projectx.kernel.money import format_money
from projectx.spine.brain.models import Forecast, Signal
from projectx.spine.brain.scorecard import scorecard
from projectx.spine.brain.words import count, department
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import REJECT_REASONS
from projectx.spine.notifications.service import notify
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def points(row: dict[str, Any]) -> int:
    return round(float(row["score"]) * 100)


async def note(session: AsyncSession, business_id: uuid.UUID, plan_price_usd: float, now: datetime) -> dict[str, Any]:
    from projectx.spine.brain.detector import LABELS
    from projectx.spine.brain.forecasts import measure_of

    week_ago = now - timedelta(days=7)
    lines: list[str] = []
    meaning: list[str] = []

    card = await scorecard(session, business_id, plan_price_usd, now, weeks=2)
    scored = [m for m in card["modules"] if m["actions"]]
    if scored:
        best = max(scored, key=lambda m: m["score"])
        worst = min(scored, key=lambda m: m["score"])
        lines.append(f"Best run this week: {department(best['module'])}, {points(best)} out of 100.")
        if worst["module"] != best["module"]:
            lines.append(f"Weakest: {department(worst['module'])}, {points(worst)} out of 100.")
            if worst["failures"] < 1:
                meaning.append(
                    f"Something went wrong in {department(worst['module'])}: look at it before you say yes there."
                )
            elif worst["throughput"] < 0.8:
                meaning.append(f"Work is waiting in {department(worst['module'])}: a few cards there need your answer.")
        for m in scored:
            if len(m["weeks"]) > 1:
                change = m["score"] - m["weeks"][1]["score"]
                if abs(change) >= 0.1:
                    lines.append(
                        f"{department(m['module'])} {'improved' if change > 0 else 'slipped'} by "
                        f"{round(abs(change) * 100)} points."
                    )

    shifted = list(
        (await session.execute(select(Signal).where(Signal.status == "shifted", Signal.since >= week_ago))).scalars()
    )
    for s in shifted:
        way = "up" if (s.recent or 0) > (s.usual or 0) else "down"
        lines.append(
            f"Something changed. {LABELS.get(s.key, s.key.replace('_', ' '))} went {way}: {s.recent or 0:,.1f} lately "
            f"against a usual {s.usual or 0:,.1f}."
        )
    if shifted:
        meaning.append("When something changes, the AI asks before it acts there until you say you have looked.")

    checked = list(
        (
            await session.execute(
                select(Forecast).where(Forecast.checked_at >= week_ago, Forecast.status.in_(("hit", "miss")))
            )
        ).scalars()
    )
    if checked:
        hits = sum(f.status == "hit" for f in checked)
        lines.append(f"Forecasts due this week: {hits} of {len(checked)} came true.")
        missed = [f for f in checked if f.status == "miss"]
        if missed:
            f = missed[0]
            business = await session.get(Business, business_id)
            m = measure_of(f.metric)

            def said(value: float | None) -> str:
                if m.unit == "money" and business is not None:
                    return format_money(round(value or 0), business.currency)
                return f"{value or 0:.0%}" if m.unit == "share" else f"{value or 0:,.0f}"

            meaning.append(
                f"The plan expected “{m.label}” to reach {said(f.expected)}; it reached {said(f.actual)}. "
                "The next plans start from the real number."
            )

    rejected = (
        (
            await session.execute(
                select(Decision.reason_code).where(Decision.status == "rejected", Decision.decided_at >= week_ago)
            )
        )
        .scalars()
        .all()
    )
    edited = await session.scalar(
        select(Decision.id).where(Decision.edited.is_(True), Decision.decided_at >= week_ago).limit(1)
    )
    if rejected:
        top, n = Counter(r or "other" for r in rejected).most_common(1)[0]
        lines.append(
            f"You turned down {count(len(rejected), 'card', 'cards')}"
            + (f", mostly as {REJECT_REASONS.get(top, top).lower()}." if n > 1 else ".")
        )
        meaning.append("Each reason you gave is now a lesson the AI reads before it tries again.")
    elif edited:
        meaning.append("You edited cards this week: your edits are kept as lessons too.")

    from projectx.spine.brain.steer import inputs

    steer_in = await inputs(session, business_id, plan_price_usd, now)
    if not steer_in["compute_within_rule"]:
        lines.append(f"AI cost ${steer_in['compute_usd_30d']:.2f} in 30 days, over 20% of your plan.")
        meaning.append("The ten costliest tasks are listed under usage: those are the ones to move to cheaper models.")
    if not lines:
        lines.append("A quiet week: nothing scored, shifted or came due.")
    title = "Your week, in short"
    body = " ".join(lines) + ("\n\nWhat it means: " + " ".join(meaning) if meaning else "")
    return {"title": title, "body": body, "lines": lines, "meaning": meaning, "overall": card["overall"]}


async def send(session: AsyncSession, business_id: uuid.UUID, plan_price_usd: float, now: datetime) -> dict[str, Any]:
    out = await note(session, business_id, plan_price_usd, now)
    await notify(
        session, business_id, kind="coach.weekly", title=out["title"], body=out["body"], link="/strategy?tab=week"
    )
    return out
