"""The risk register (blueprint §5 Strategy and steering: "risk register").

Every week the steering review finds risks from plain cross-department rules (``service.find_risks``). The register
keeps each one from then on: when it was first seen, how likely and how bad, who owns it, what is being done, and
whether it has gone. People can also write a risk down themselves. Nothing here is a model's opinion: severity of a
found risk starts from its rule, and the score is likelihood x impact.

- A found risk that is still true stays open and has its last-seen date moved on; one that is no longer true closes by
  itself, with the reason "no longer detected".
- A risk the founder accepts stays quiet until its review date (90 days by default), then comes back as open.
- A risk someone wrote down comes back on its review date too, and the business is told.
- A closed found risk that returns is reopened, not duplicated.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.modules.strategy.models import RiskEntry
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify

AGENT = Actor.agent("strategy")
STATUSES = ("open", "mitigating", "accepted", "closed")
SEVERITY_SCORE = {"high": (4, 4), "medium": (3, 3), "low": (2, 2)}  # starting (likelihood, impact) for a found risk
ACCEPT_DAYS = 90


class RiskChanged(EventData):
    risk_id: str
    key: str
    status: str
    severity: str
    score: int


register_event("strategy.risk.registered", "A risk was added to, changed in or closed in the register", RiskChanged)


def score(r: RiskEntry) -> int:
    return r.likelihood * r.impact


def view(r: RiskEntry) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "key": r.key,
        "title": r.title,
        "source": r.source,
        "module": r.module,
        "severity": r.severity,
        "likelihood": r.likelihood,
        "impact": r.impact,
        "score": score(r),
        "status": r.status,
        "mitigation": r.mitigation,
        "owner_user_id": str(r.owner_user_id) if r.owner_user_id else None,
        "first_seen": r.first_seen.isoformat(),
        "last_seen": r.last_seen.isoformat(),
        "review_by": r.review_by.isoformat() if r.review_by else None,
        "closed_at": r.closed_at.isoformat() if r.closed_at else None,
        "closed_reason": r.closed_reason,
    }


async def _record(session: AsyncSession, business_id: uuid.UUID, r: RiskEntry, actor: Actor) -> None:
    await append(
        session,
        business_id=business_id,
        type="strategy.risk.registered",
        actor=actor,
        subject=("risk", r.id),
        data={"risk_id": str(r.id), "key": r.key, "status": r.status, "severity": r.severity, "score": score(r)},
    )


async def sync(session: AsyncSession, business_id: uuid.UUID, found: list[Any], today: date) -> dict[str, int]:
    """Bring the register in line with what the weekly review found. ``found`` are ``service.Risk`` rows."""
    counts = {"added": 0, "reopened": 0, "closed": 0, "kept": 0}
    now_keys = {r.key for r in found}
    existing = {
        r.key: r
        for r in (
            await session.execute(
                select(RiskEntry)
                .where(RiskEntry.business_id == business_id, RiskEntry.source == "found")
                .with_for_update()
            )
        ).scalars()
    }
    for f in found:
        row = existing.get(f.key)
        likelihood, impact = SEVERITY_SCORE.get(f.severity, (3, 3))
        if row is None:
            row = RiskEntry(
                business_id=business_id,
                key=f.key,
                title=f.message[:300],
                source="found",
                module=f.module,
                severity=f.severity,
                likelihood=likelihood,
                impact=impact,
                first_seen=today,
                last_seen=today,
            )
            session.add(row)
            await session.flush()
            counts["added"] += 1
            await _record(session, business_id, row, AGENT)
            continue
        row.last_seen, row.title, row.module = today, f.message[:300], f.module
        if row.status == "closed":
            row.status, row.closed_at, row.closed_reason = "open", None, ""
            counts["reopened"] += 1
            await _record(session, business_id, row, AGENT)
        elif row.status == "accepted" and row.review_by is not None and row.review_by <= today:
            row.status, row.review_by = "open", None  # the pause is over
            counts["reopened"] += 1
            await _record(session, business_id, row, AGENT)
        else:
            counts["kept"] += 1
    for key, row in existing.items():
        if key not in now_keys and row.status in ("open", "mitigating"):
            row.status, row.closed_at, row.closed_reason = "closed", today, "no longer detected"
            counts["closed"] += 1
            await _record(session, business_id, row, AGENT)
    written = select(RiskEntry).where(
        RiskEntry.business_id == business_id,
        RiskEntry.source == "manual",
        RiskEntry.status == "accepted",
        RiskEntry.review_by <= today,
    )
    for row in (await session.execute(written.with_for_update())).scalars():
        row.status, row.review_by = "open", None
        counts["reopened"] += 1
        await _record(session, business_id, row, AGENT)
        await notify(
            session,
            business_id,
            kind="strategy.risk_back",
            level="warning" if row.severity == "high" else "info",
            title=f"Time to look again: {row.title}"[:200],
            body="You chose to live with this until today. Is that still right?",
            link=f"/strategy/{row.id}",
        )
    return counts


async def _check_owner(session: AsyncSession, business_id: uuid.UUID, user_id: uuid.UUID | None) -> uuid.UUID | None:
    from projectx.spine.tenancy.models import Membership

    if user_id is not None and await session.get(Membership, (user_id, business_id)) is None:
        raise ValidationFailed("Pick someone who works in this business", extra={"field": "owner_user_id"})
    return user_id


def _check_module(module: str) -> str:
    from projectx.spine.brain.words import NAMES
    from projectx.spine.modules import modules

    if module and module not in NAMES and module not in {m.key for m in modules()}:
        raise ValidationFailed("There is no department by that name", extra={"field": "module"})
    return module


def _check_scale(name: str, value: int) -> int:
    if not 1 <= value <= 5:
        raise ValidationFailed(f"{name} is 1 to 5", extra={"field": name})
    return value


async def add(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    title: str,
    today: date,
    user_id: uuid.UUID,
    module: str = "",
    likelihood: int = 3,
    impact: int = 3,
    mitigation: str = "",
    owner_user_id: uuid.UUID | None = None,
) -> RiskEntry:
    r = RiskEntry(
        business_id=business_id,
        key=f"manual:{uuid.uuid4().hex[:12]}",
        title=title.strip()[:300],
        source="manual",
        module=_check_module(module),
        severity="medium",
        likelihood=_check_scale("likelihood", likelihood),
        impact=_check_scale("impact", impact),
        mitigation=mitigation[:1000],
        owner_user_id=await _check_owner(session, business_id, owner_user_id),
        first_seen=today,
        last_seen=today,
    )
    r.severity = severity_for(r)
    session.add(r)
    await session.flush()
    await _record(session, business_id, r, Actor.user(user_id))
    return r


def severity_for(r: RiskEntry) -> str:
    s = score(r)
    return "high" if s >= 15 else "medium" if s >= 8 else "low"


async def get(session: AsyncSession, risk_id: uuid.UUID) -> RiskEntry:
    r = await session.get(RiskEntry, risk_id, with_for_update=True)
    if r is None:
        raise NotFound("Risk not found")
    return r


async def update(
    session: AsyncSession,
    business_id: uuid.UUID,
    r: RiskEntry,
    *,
    user_id: uuid.UUID,
    today: date,
    changes: dict[str, Any],
) -> RiskEntry:
    # An empty score or status means "leave it"; an empty owner or plan means "nobody", "nothing".
    changes = {k: v for k, v in changes.items() if v is not None or k in ("owner_user_id", "mitigation")}
    if r.source == "found" and ("title" in changes or "module" in changes):
        raise ValidationFailed("This one was found by the system, which keeps its words up to date")
    if "title" in changes:
        r.title = str(changes["title"]).strip()[:300]
    if "module" in changes:
        r.module = _check_module(str(changes["module"]))
    if "likelihood" in changes:
        r.likelihood = _check_scale("likelihood", changes["likelihood"])
    if "impact" in changes:
        r.impact = _check_scale("impact", changes["impact"])
    if "mitigation" in changes:
        r.mitigation = str(changes["mitigation"] or "")[:1000]
    if "owner_user_id" in changes:
        r.owner_user_id = await _check_owner(session, business_id, changes["owner_user_id"])
    if "likelihood" in changes or "impact" in changes:
        r.severity = severity_for(r)
    status = changes.get("status")
    if status is not None:
        if status not in STATUSES:
            raise ValidationFailed("Status is open, mitigating, accepted or closed", extra={"field": "status"})
        r.status = status
        r.review_by = (
            today + timedelta(days=int(changes.get("review_days") or ACCEPT_DAYS)) if status == "accepted" else None
        )
        r.closed_at, r.closed_reason = (
            (today, str(changes.get("reason") or "closed by a person")[:200]) if status == "closed" else (None, "")
        )
    await _record(session, business_id, r, Actor.user(user_id))
    return r


async def register(session: AsyncSession, *, include_closed: bool = False) -> list[RiskEntry]:
    q = select(RiskEntry)
    if not include_closed:
        q = q.where(RiskEntry.status != "closed")
    rows = list((await session.execute(q)).scalars())
    return sorted(rows, key=lambda r: (-score(r), r.first_seen))


def summary(rows: list[RiskEntry]) -> dict[str, Any]:
    open_rows = [r for r in rows if r.status in ("open", "mitigating")]
    return {
        "open": len(open_rows),
        "unowned": sum(1 for r in open_rows if r.owner_user_id is None),
        "top_score": max((score(r) for r in open_rows), default=0),
    }
