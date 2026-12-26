"""The incident register (blueprint §7 scorekeeper, §14 weekly review, §15 incident plan).

Every mistake is written down once, from the records, with how bad it was:

- an action that failed: fully if it moved money or was a one-way door, half otherwise
- an action someone had to undo: half
- a deadline that passed with the work not done (a tax filing, a contract obligation): fully
- background work that gave up after its retries: a quarter
- anything a person reports by hand, with the weight they give it (a wrong name in an email is small)

A new incident drops its action type one level at once (the autonomy rule) and tells the founder. When a person
had to finish the work themselves, the incident is a *rescue*: the Company Zero pass mark needs every loop closed
without one. Closing an incident records the cause and the fix; where the business has said so (Company Zero's
house rule "every mistake becomes a post"), the write-up becomes a draft post that goes through the normal
brand check and approval like any other.
"""

from __future__ import annotations

import contextlib
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, Float, Index, String, Text, UniqueConstraint, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound
from projectx.kernel.time import utcnow
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append

LOOKBACK = timedelta(days=14)
DECISION_JOBS = ("spine.execute_decision", "spine.undo_decision")
KINDS = ("action_failed", "action_undone", "deadline_missed", "work_gave_up", "reported")


class Incident(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "incidents"
    __table_args__ = (
        UniqueConstraint("business_id", "source_type", "source_id", name="uq_incident_source"),
        Index("ix_incidents_open", "business_id", "status", "occurred_at"),
    )

    kind: Mapped[str] = mapped_column(String(30))
    module: Mapped[str] = mapped_column(String(40))
    action_type: Mapped[str | None] = mapped_column(String(100))
    severity: Mapped[float] = mapped_column(Float)  # 0..1, how much it counts against the score
    title: Mapped[str] = mapped_column(String(300))
    source_type: Mapped[str] = mapped_column(String(40))
    source_id: Mapped[str] = mapped_column(String(100))
    occurred_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | closed
    rescued: Mapped[bool] = mapped_column(Boolean, default=False)  # a person had to finish the work
    cause: Mapped[str | None] = mapped_column(Text)
    fix: Mapped[str | None] = mapped_column(Text)
    closed_by: Mapped[uuid.UUID | None]
    closed_at: Mapped[datetime | None]
    post_id: Mapped[uuid.UUID | None]  # the draft post written from it, if any


class IncidentEvent(EventData):
    incident_id: str
    kind: str
    module: str
    severity: float
    rescued: bool = False


register_event("spine.incident.opened", "A mistake was recorded in the incident register", IncidentEvent)
register_event("spine.incident.closed", "An incident was closed with its cause and fix", IncidentEvent)


def _weight(action_type: str | None, failed: bool) -> float:
    from projectx.spine.policy.actions import get_action

    action = get_action(action_type) if action_type else None
    if failed and action is not None and (action.moves_money or action.one_way_door):
        return 1.0
    return 0.5


def _module(action_type: str | None, default: str) -> str:
    from projectx.spine.policy.actions import get_action

    action = get_action(action_type) if action_type else None
    return action.module if action else default


async def record(
    session: AsyncSession,
    business_id: uuid.UUID,
    *,
    kind: str,
    module: str,
    title: str,
    severity: float,
    source: tuple[str, str],
    occurred_at: datetime,
    action_type: str | None = None,
    rescued: bool = False,
) -> Incident | None:
    """Write an incident once per source. Returns it if it's new, None if it was already recorded."""
    from projectx.spine.notifications.service import notify
    from projectx.spine.policy import autonomy

    row = await session.execute(
        insert(Incident)
        .values(
            id=uuid.uuid4(),
            business_id=business_id,
            kind=kind,
            module=module,
            action_type=action_type,
            severity=max(0.0, min(1.0, severity)),
            title=title[:300],
            source_type=source[0],
            source_id=source[1][:100],
            occurred_at=occurred_at,
            status="open",
            rescued=rescued,
        )
        .on_conflict_do_nothing(constraint="uq_incident_source")
        .returning(Incident.id)
    )
    new_id = row.scalar()
    if new_id is None:
        return None
    incident = await session.get(Incident, new_id)
    assert incident is not None
    held_back = False
    if action_type:
        with contextlib.suppress(ValueError):  # an action type that's no longer registered
            await autonomy.demote(session, business_id, action_type, reason=f"incident: {title}"[:200], incident=True)
            held_back = True
    await append(
        session,
        business_id=business_id,
        type="spine.incident.opened",
        actor=Actor.system("incidents"),
        subject=("incident", new_id),
        data={"incident_id": str(new_id), "kind": kind, "module": module, "severity": incident.severity},
    )
    await notify(
        session,
        business_id,
        kind="incident.opened",
        title=title[:200],
        body="Written in your mistakes log. The AI has less freedom with this kind of work until it earns it back."
        if held_back
        else "Written in your mistakes log. Close it by saying why it happened and what changed.",
        level="warning" if incident.severity >= 1 else "info",
        link=f"/incidents/{new_id}",
    )
    return incident


async def sweep(session: AsyncSession, business_id: uuid.UUID, now: datetime) -> int:
    """Find mistakes in the records that aren't in the register yet."""
    from projectx.modules.finance.models import TaxFiling
    from projectx.modules.legal.models import Obligation
    from projectx.spine.calendar.models import Reminder
    from projectx.spine.decisions.models import Decision
    from projectx.spine.jobs.models import Job

    since = now - LOOKBACK
    found = 0
    decisions = (
        await session.execute(
            select(Decision.id, Decision.action_type, Decision.status, Decision.title, Decision.updated_at).where(
                Decision.business_id == business_id,
                Decision.status.in_(("failed", "undone")),
                Decision.updated_at >= since,
            )
        )
    ).all()
    for did, action_type, status, title, at in decisions:
        failed = status == "failed"
        made = await record(
            session,
            business_id,
            kind="action_failed" if failed else "action_undone",
            module=_module(action_type, "spine"),
            title=f"{'Failed' if failed else 'Undone'}: {title}",
            severity=_weight(action_type, failed) if failed else 0.5,
            source=("decision", str(did)),
            occurred_at=at,
            action_type=action_type,
        )
        found += made is not None
    filings = (
        await session.execute(
            select(TaxFiling.id, TaxFiling.due_date).where(
                TaxFiling.status != "filed", TaxFiling.due_date < now.date(), TaxFiling.due_date >= since.date()
            )
        )
    ).all()
    for fid, due in filings:
        made = await record(
            session,
            business_id,
            kind="deadline_missed",
            module="finance",
            title=f"A tax filing due {due.isoformat()} wasn't filed",
            severity=1.0,
            source=("tax_filing", str(fid)),
            occurred_at=_midnight(due),
        )
        found += made is not None
    obligations = (
        await session.execute(
            select(Obligation.id, Obligation.due_date, Obligation.text)
            .outerjoin(Reminder, Reminder.id == Obligation.reminder_id)
            .where(
                Obligation.due_date < now.date(),
                Obligation.due_date >= since.date(),
                (Reminder.id.is_(None)) | (Reminder.status != "done"),
            )
        )
    ).all()
    for oid, due, title in obligations:
        made = await record(
            session,
            business_id,
            kind="deadline_missed",
            module="legal",
            title=f"Obligation missed: {title}"[:300],
            severity=1.0,
            source=("obligation", str(oid)),
            occurred_at=_midnight(due),
        )
        found += made is not None
    from projectx.modules.compliance.service import ComplianceItem

    missed = (
        await session.execute(
            select(ComplianceItem.id, ComplianceItem.title, ComplianceItem.due_date).where(
                ComplianceItem.status == "missed", ComplianceItem.due_date >= since.date()
            )
        )
    ).all()
    for cid, title, due in missed:
        made = await record(
            session,
            business_id,
            kind="deadline_missed",
            module="compliance",
            title=f"Missed: {title} (due {due.isoformat()})"[:300],
            severity=1.0,
            source=("compliance_item", str(cid)),
            occurred_at=_midnight(due),
        )
        found += made is not None
    dead = (
        await session.execute(
            select(Job.id, Job.kind, Job.updated_at).where(
                Job.business_id == business_id,
                Job.status == "dead",
                Job.updated_at >= since,
                Job.kind.not_in(DECISION_JOBS),  # the decision itself is already counted
            )
        )
    ).all()
    for jid, job_kind, at in dead:
        made = await record(
            session,
            business_id,
            kind="work_gave_up",
            module=str(job_kind).split(".")[0],
            title=f"Background work gave up after retries: {job_kind}",
            severity=0.25,
            source=("job", str(jid)),
            occurred_at=at,
        )
        found += made is not None
    return found


def _midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=utcnow().tzinfo)


async def report(
    session: AsyncSession,
    business_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    title: str,
    module: str,
    severity: float,
    rescued: bool,
    action_type: str | None = None,
) -> Incident:
    incident = await record(
        session,
        business_id,
        kind="reported",
        module=module,
        title=title,
        severity=severity,
        source=("report", uuid.uuid4().hex),
        occurred_at=utcnow(),
        action_type=action_type,
        rescued=rescued,
    )
    assert incident is not None
    return incident


async def close(
    session: AsyncSession,
    business_id: uuid.UUID,
    incident_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    cause: str,
    fix: str,
    rescued: bool | None = None,
) -> Incident:
    from projectx.spine.tenancy.models import Business

    incident = await session.get(Incident, incident_id, with_for_update=True)
    if incident is None:
        raise NotFound("Incident not found")
    if incident.status == "closed":
        raise Conflict("This incident is already closed")
    incident.status, incident.cause, incident.fix = "closed", cause, fix
    incident.closed_by, incident.closed_at = user_id, utcnow()
    if rescued is not None:
        incident.rescued = rescued
    business = await session.get(Business, business_id)
    if business is not None and ((business.settings or {}).get("incidents") or {}).get("mistakes_become_posts"):
        incident.post_id = await _draft_post(session, business_id, incident)
    await append(
        session,
        business_id=business_id,
        type="spine.incident.closed",
        actor=Actor.user(user_id),
        subject=("incident", incident.id),
        data={
            "incident_id": str(incident.id),
            "kind": incident.kind,
            "module": incident.module,
            "severity": incident.severity,
            "rescued": incident.rescued,
        },
    )
    await session.flush()
    return incident


async def _draft_post(session: AsyncSession, business_id: uuid.UUID, incident: Incident) -> uuid.UUID:
    """Honesty is the content: a plain write-up, as a draft. Nothing is published without the usual checks."""
    from projectx.modules.gtm.models import ContentItem

    body = (
        f"What went wrong: {incident.title}.\n\n"
        f"Why: {incident.cause}\n\n"
        f"What we changed: {incident.fix}\n\n"
        "We write every mistake down and share what we learned."
    )
    item = ContentItem(
        business_id=business_id,
        pillar="behind_the_scenes",
        title=f"What we got wrong: {incident.title}"[:300],
        core_idea=f"An honest note about a mistake and its fix ({incident.module}).",
        body=body,
        source_type="incident",
        source_ref={"incident_id": str(incident.id)},
        status="draft",
        ai_generated=False,
        created_by="spine.incidents",
    )
    session.add(item)
    await session.flush()
    return item.id


async def rescues(session: AsyncSession, business_id: uuid.UUID, since: datetime) -> dict[str, int]:
    """Rescues by department since a time: work a person had to finish themselves."""
    rows = (
        await session.execute(
            select(Incident.module).where(
                Incident.business_id == business_id, Incident.rescued.is_(True), Incident.occurred_at >= since
            )
        )
    ).scalars()
    out: dict[str, int] = {}
    for module in rows:
        out[module] = out.get(module, 0) + 1
    return out


def view(i: Incident) -> dict[str, Any]:
    return {
        "id": str(i.id),
        "kind": i.kind,
        "module": i.module,
        "action_type": i.action_type,
        "severity": i.severity,
        "title": i.title,
        "source": {"type": i.source_type, "id": i.source_id},
        "occurred_at": i.occurred_at.isoformat(),
        "status": i.status,
        "rescued": i.rescued,
        "cause": i.cause,
        "fix": i.fix,
        "closed_at": i.closed_at.isoformat() if i.closed_at else None,
        "post_id": str(i.post_id) if i.post_id else None,
    }
