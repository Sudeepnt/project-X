"""Hiring (blueprint §5 People and HR: "hiring"; graded by days to hire and new hires still there at 90 days).

An opening says what the role is and what a good candidate has (``must_haves``). Candidates move through a fixed
set of stages: applied, screen, interview, offer, hired (or rejected or withdrawn). Rules in code, no model deciding:

- Screening is a count: the share of the opening's must-haves the candidate lists. Below the bar (half) the candidate is
  flagged for a person to look at; nobody is rejected by a score.
- An offer is an action that always waits for the founder (``people.send_offer``): it states the role, the pay and the
  start date, and goes to the candidate only after approval. Making the hire (``accept``) is a person's act: it creates
  the employee exactly as a direct hire does, so onboarding starts by itself.
- Days to hire is measured from the day the opening was opened to the day the person was hired; retention at 90 days
  is read from the employee records.
- A rejected or withdrawn candidate's personal details are erased 180 days after the decision (the record of the count
  stays), and a candidate can ask to be erased sooner.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.modules.people import service as people
from projectx.modules.people.models import Employee
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("people.hiring")
STAGES = ("applied", "screen", "interview", "offer", "hired", "rejected", "withdrawn")
ORDER = {"applied": 0, "screen": 1, "interview": 2, "offer": 3, "hired": 4}
OPEN_STAGES = ("applied", "screen", "interview", "offer")
BAR = 0.5
MAX_RANGE_MINOR = 2_147_483_647  # the most the pay range columns hold
ERASE_AFTER_DAYS = 180
STALE_DAYS = 7

SEND_OFFER = register_action(
    ActionType(
        key="people.send_offer",
        module="people",
        pack="people.hiring",
        title="Send a job offer",
        yes="Approve and send",
        description="Email a candidate the offer: role, pay and start date. A hire is always the founder's decision.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        pay=True,
        public=True,
    )
)


class Opening(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_openings"

    title: Mapped[str] = mapped_column(String(160))
    team: Mapped[str] = mapped_column(String(60), default="general")
    description: Mapped[str] = mapped_column(Text, default="")
    must_haves: Mapped[list[Any]] = mapped_column(default=list)  # skills or facts a good candidate lists
    salary_min_minor: Mapped[int] = mapped_column(Integer, default=0)
    salary_max_minor: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(8), default="open")  # open | paused | filled | closed
    opened_on: Mapped[date] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    hired_employee_id: Mapped[uuid.UUID | None]


class Candidate(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_candidates"
    __table_args__ = (Index("ix_people_candidates_opening", "business_id", "opening_id", "stage"),)

    opening_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    source: Mapped[str] = mapped_column(String(60), default="direct")
    skills: Mapped[list[Any]] = mapped_column(default=list)
    stage: Mapped[str] = mapped_column(String(10), default="applied")
    stage_changed_at: Mapped[datetime] = mapped_column(server_default=func.now())
    fit: Mapped[float | None]  # share of must-haves listed, 0..1
    below_bar: Mapped[bool] = mapped_column(default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    interview_at: Mapped[datetime | None]
    offer_salary_minor: Mapped[int | None]
    offer_start_date: Mapped[date | None] = mapped_column(Date)
    decision_id: Mapped[uuid.UUID | None]
    reason: Mapped[str] = mapped_column(String(200), default="")
    erased_at: Mapped[datetime | None]
    nudged_at: Mapped[datetime | None]


class OpeningChanged(EventData):
    opening_id: str
    status: str
    team: str


class CandidateMoved(EventData):
    candidate_id: str
    opening_id: str
    stage: str
    fit: float | None = None


register_event("people.opening.changed", "A job opening was opened, paused, filled or closed", OpeningChanged)
register_event("people.candidate.moved", "A candidate moved to another stage", CandidateMoved)


# ---------------------------------------------------------------- openings


def opening_view(o: Opening, counts: dict[str, int] | None = None) -> dict[str, Any]:
    return {
        "id": str(o.id),
        "title": o.title,
        "team": o.team,
        "description": o.description,
        "must_haves": o.must_haves,
        "salary_min_minor": o.salary_min_minor,
        "salary_max_minor": o.salary_max_minor,
        "currency": o.currency,
        "status": o.status,
        "opened_on": o.opened_on.isoformat(),
        "closed_on": o.closed_on.isoformat() if o.closed_on else None,
        "hired_employee_id": str(o.hired_employee_id) if o.hired_employee_id else None,
        "candidates": counts or {},
    }


def candidate_view(c: Candidate, *, offer_waiting: bool = False) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "opening_id": str(c.opening_id),
        "name": c.name,
        "email": c.email,
        "source": c.source,
        "skills": c.skills,
        "stage": c.stage,
        "stage_changed_at": c.stage_changed_at.isoformat(),
        "fit": c.fit,
        "below_bar": c.below_bar,
        "notes": c.notes,
        "interview_at": c.interview_at.isoformat() if c.interview_at else None,
        "offer_salary_minor": c.offer_salary_minor,
        "offer_start_date": c.offer_start_date.isoformat() if c.offer_start_date else None,
        "reason": c.reason,
        "erased": c.erased_at is not None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        # the card that asks the founder about the offer, and whether it is still unanswered
        "decision_id": str(c.decision_id) if c.decision_id else None,
        "offer_waiting": offer_waiting,
    }


async def offers_waiting(session: AsyncSession, candidates: list[Candidate]) -> set[uuid.UUID]:
    """The candidates whose offer card is still waiting for an answer."""
    from projectx.spine.decisions.models import Decision

    cards = {c.decision_id: c.id for c in candidates if c.decision_id and c.stage == "interview"}
    if not cards:
        return set()
    rows = await session.execute(select(Decision.id).where(Decision.id.in_(cards), Decision.status == "pending"))
    return {cards[d] for d in rows.scalars()}


async def stage_counts(session: AsyncSession, opening_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    """How many candidates each opening has at each stage. Someone whose details were erased is not counted."""
    out: dict[uuid.UUID, dict[str, int]] = {i: {} for i in opening_ids}
    if not opening_ids:
        return out
    rows = await session.execute(
        select(Candidate.opening_id, Candidate.stage, func.count())
        .where(Candidate.opening_id.in_(opening_ids), Candidate.erased_at.is_(None))
        .group_by(Candidate.opening_id, Candidate.stage)
    )
    for opening_id, stage, n in rows:
        out[opening_id][str(stage)] = int(n)
    return out


def _clean_list(items: list[str] | None) -> list[str]:
    seen: list[str] = []
    for raw in items or []:
        v = " ".join(str(raw).lower().split())[:60]
        if v and v not in seen:
            seen.append(v)
    return seen[:30]


async def open_role(
    session: AsyncSession,
    business: Business,
    *,
    title: str,
    team: str = "general",
    description: str = "",
    must_haves: list[str] | None = None,
    salary_min_minor: int = 0,
    salary_max_minor: int = 0,
    user_id: uuid.UUID,
) -> Opening:
    if salary_min_minor < 0 or salary_max_minor < salary_min_minor:
        raise ValidationFailed("The pay range is from the smaller to the larger number", extra={"field": "salary"})
    if salary_max_minor > MAX_RANGE_MINOR:
        raise ValidationFailed(
            "That is too large for a month's pay. Give the range for one month.", extra={"field": "salary"}
        )
    o = Opening(
        business_id=business.id,
        title=title.strip()[:160],
        team=team.strip().lower()[:60] or "general",
        description=description[:4000],
        must_haves=_clean_list(must_haves),
        salary_min_minor=salary_min_minor,
        salary_max_minor=salary_max_minor,
        currency=business.currency,
        opened_on=today_in(business.timezone),
    )
    session.add(o)
    await session.flush()
    await append(
        session,
        business_id=business.id,
        type="people.opening.changed",
        actor=Actor.user(user_id),
        subject=("opening", o.id),
        data={"opening_id": str(o.id), "status": o.status, "team": o.team},
    )
    return o


async def get_opening(session: AsyncSession, opening_id: uuid.UUID, *, lock: bool = False) -> Opening:
    o = await session.get(Opening, opening_id, with_for_update=lock)
    if o is None:
        raise NotFound("Opening not found")
    return o


async def set_opening_status(
    session: AsyncSession, business: Business, o: Opening, status: str, *, user_id: uuid.UUID
) -> Opening:
    if status not in ("open", "paused", "closed"):
        raise ValidationFailed(
            "An opening is opened, paused or closed here; filling happens by hiring", extra={"field": "status"}
        )
    if o.status == "filled":
        raise Conflict("This opening is already filled")
    o.status = status
    o.closed_on = today_in(business.timezone) if status == "closed" else None
    await append(
        session,
        business_id=business.id,
        type="people.opening.changed",
        actor=Actor.user(user_id),
        subject=("opening", o.id),
        data={"opening_id": str(o.id), "status": o.status, "team": o.team},
    )
    return o


# ---------------------------------------------------------------- candidates


def fit_for(opening: Opening, skills: list[str]) -> float | None:
    """Share of the opening's must-haves the candidate lists (None when the opening names none)."""
    if not opening.must_haves:
        return None
    have = set(skills)
    return round(sum(1 for m in opening.must_haves if m in have) / len(opening.must_haves), 3)


async def _moved(session: AsyncSession, business_id: uuid.UUID, c: Candidate, actor: Actor) -> None:
    c.stage_changed_at = utcnow()
    await append(
        session,
        business_id=business_id,
        type="people.candidate.moved",
        actor=actor,
        subject=("candidate", c.id),
        data={"candidate_id": str(c.id), "opening_id": str(c.opening_id), "stage": c.stage, "fit": c.fit},
    )


async def add_candidate(
    session: AsyncSession,
    business_id: uuid.UUID,
    o: Opening,
    *,
    name: str,
    email: str,
    source: str = "direct",
    skills: list[str] | None = None,
    notes: str = "",
    actor: Actor,
) -> Candidate:
    if o.status != "open":
        raise Conflict("This opening isn't taking candidates")
    email = email.strip().lower()[:320]
    if await session.scalar(
        select(Candidate.id).where(
            Candidate.opening_id == o.id, Candidate.email == email, Candidate.stage.in_(OPEN_STAGES)
        )
    ):
        raise Conflict("This person is already in the pipeline for this opening")
    listed = _clean_list(skills)
    fit = fit_for(o, listed)
    c = Candidate(
        business_id=business_id,
        opening_id=o.id,
        name=name.strip()[:200],
        email=email,
        source=source.strip()[:60] or "direct",
        skills=listed,
        fit=fit,
        below_bar=fit is not None and fit < BAR,
        notes=notes[:4000],
    )
    session.add(c)
    await session.flush()
    await _moved(session, business_id, c, actor)
    return c


async def get_candidate(session: AsyncSession, candidate_id: uuid.UUID, *, lock: bool = False) -> Candidate:
    c = await session.get(Candidate, candidate_id, with_for_update=lock)
    if c is None or c.erased_at is not None:
        raise NotFound("Candidate not found")
    return c


async def move(
    session: AsyncSession,
    business_id: uuid.UUID,
    c: Candidate,
    stage: str,
    *,
    user_id: uuid.UUID,
    reason: str = "",
    interview_at: datetime | None = None,
) -> Candidate:
    """Move forward one stage at a time (screen, interview), or out (rejected, withdrawn). Offer and hire have their
    own steps because they need the founder."""
    if stage not in ("screen", "interview", "rejected", "withdrawn"):
        raise ValidationFailed(
            "Move to screen, interview, rejected or withdrawn; offers and hires have their own steps"
        )
    if c.stage not in OPEN_STAGES:
        raise Conflict(f"This candidate is already {c.stage}")
    if stage in ("screen", "interview") and ORDER[stage] != ORDER[c.stage] + 1:
        raise Conflict(f"A candidate in {c.stage} can't move to {stage}")
    if stage in ("rejected", "withdrawn") and not reason.strip():
        raise ValidationFailed("Say why: it becomes a case the next search learns from", extra={"field": "reason"})
    if stage == "interview":
        c.interview_at = interview_at
    c.stage = stage
    c.reason = reason.strip()[:200] if stage in ("rejected", "withdrawn") else c.reason
    await _moved(session, business_id, c, Actor.user(user_id))
    return c


async def propose_offer(
    session: AsyncSession,
    business: Business,
    c: Candidate,
    *,
    salary_minor: int,
    start_date: date,
    user_id: uuid.UUID,
) -> Any:
    if c.stage != "interview":
        raise Conflict("An offer follows an interview")
    o = await get_opening(session, c.opening_id)
    if salary_minor <= 0:
        raise ValidationFailed("Say the monthly pay", extra={"field": "salary_minor"})
    if salary_minor > people.MAX_PAY_MINOR:
        raise ValidationFailed("That is too large to be a month's pay", extra={"field": "salary_minor"})
    if c.id in await offers_waiting(session, [c]):
        raise Conflict("An offer for this candidate is already waiting for a yes")
    if start_date <= today_in(business.timezone):
        raise ValidationFailed("The start date is in the future", extra={"field": "start_date"})
    pay = format_money(salary_minor, business.currency)
    out = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=SEND_OFFER.key,
            title=f"Offer {c.name} the {o.title} role",
            summary=f"{pay} a month, starting {start_date:%d %b %Y}.",
            payload={"candidate_id": str(c.id), "salary_minor": salary_minor, "start_date": start_date.isoformat()},
            why_now=f"{c.name} finished the interviews for {o.title}.",
            if_no="No offer is sent; the candidate stays at the interview stage.",
            subject=("candidate", c.id),
            requested_by=f"user:{user_id}",
            priority=30,
        ),
    )
    c.decision_id = out.decision_id
    return out


@executor(SEND_OFFER.key)
async def _send_offer(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        c = await get_candidate(session, uuid.UUID(ctx.payload["candidate_id"]), lock=True)
        business = await session.get(Business, ctx.business_id)
        if business is None:
            raise NotFound("Not found")
        o = await get_opening(session, c.opening_id)
        if c.stage == "offer":
            return ExecutionResult(data={"candidate_id": str(c.id), "already": True})
        if c.stage != "interview":
            return ExecutionResult(data={"skipped": f"candidate is {c.stage}"})
        salary, start = int(ctx.payload["salary_minor"]), date.fromisoformat(ctx.payload["start_date"])
        c.stage, c.offer_salary_minor, c.offer_start_date = "offer", salary, start
        text = (
            f"Hello {c.name},\n\nWe'd like to offer you the {o.title} role at {business.name}: "
            f"{format_money(salary, business.currency)} a month, starting {start:%d %b %Y}.\n\n"
            "Reply to this email to accept or to talk it through."
        )
        await queue_email(
            session,
            to=c.email,
            subject=f"Your offer from {business.name}",
            html="<p>" + text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>") + "</p>",
            text=text,
            business_id=ctx.business_id,
            agent=True,
        )
        await _moved(session, ctx.business_id, c, AGENT)
        return ExecutionResult(data={"candidate_id": str(c.id)}, summary=f"Offer sent to {c.name}.")


async def accept(
    session: AsyncSession,
    business: Business,
    c: Candidate,
    *,
    user_id: uuid.UUID,
    manager_id: uuid.UUID | None = None,
) -> Employee:
    """The candidate said yes: a person makes the hire. Creates the employee (onboarding starts by itself)."""
    if c.stage != "offer" or c.offer_salary_minor is None or c.offer_start_date is None:
        raise Conflict("Only a candidate with an offer can be hired")
    o = await get_opening(session, c.opening_id, lock=True)
    actor = Actor.user(user_id)
    e = await people.hire(
        session,
        business,
        name=c.name,
        email=c.email,
        role=o.title,
        team=o.team,
        start_date=c.offer_start_date,
        monthly_salary_minor=c.offer_salary_minor,
        manager_id=manager_id,
        actor=actor,
    )
    c.stage = "hired"
    await _moved(session, business.id, c, actor)
    o.status, o.closed_on, o.hired_employee_id = "filled", today_in(business.timezone), e.id
    await append(
        session,
        business_id=business.id,
        type="people.opening.changed",
        actor=actor,
        subject=("opening", o.id),
        data={"opening_id": str(o.id), "status": "filled", "team": o.team},
    )
    # the others still in the running are told by a person; here they simply stay as they are, flagged
    return e


async def erase(session: AsyncSession, business_id: uuid.UUID, c: Candidate, actor: Actor) -> None:
    c.name, c.email, c.notes, c.skills, c.erased_at = "", "", "", [], utcnow()
    await append(
        session,
        business_id=business_id,
        type="people.candidate.moved",
        actor=actor,
        subject=("candidate", c.id),
        data={"candidate_id": str(c.id), "opening_id": str(c.opening_id), "stage": "erased", "fit": None},
    )


# ---------------------------------------------------------------- numbers and the daily pass


async def numbers(session: AsyncSession, business_id: uuid.UUID, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    open_roles = await session.scalar(select(func.count()).select_from(Opening).where(Opening.status == "open"))
    pipeline: dict[str, int] = {}
    for stage, n in await session.execute(
        select(Candidate.stage, func.count())
        .where(Candidate.stage.in_(OPEN_STAGES), Candidate.erased_at.is_(None))
        .group_by(Candidate.stage)
    ):
        pipeline[str(stage)] = int(n)
    filled = (await session.execute(select(Opening).where(Opening.status == "filled"))).scalars().all()
    days = [(o.closed_on - o.opened_on).days for o in filled if o.closed_on]
    retained = checked = 0
    for o in filled:
        e = await session.get(Employee, o.hired_employee_id) if o.hired_employee_id else None
        if e is not None and (today - e.start_date).days >= 90:
            checked += 1
            retained += (
                1
                if e.status in ("onboarding", "active", "leaving")
                and (e.end_date is None or (e.end_date - e.start_date).days >= 90)
                else 0
            )
    return {
        "open_roles": int(open_roles or 0),
        "candidates_in_pipeline": sum(pipeline.values()),
        "pipeline": {s: int(pipeline.get(s, 0)) for s in OPEN_STAGES},
        "avg_days_to_hire": round(sum(days) / len(days), 1) if days else None,
        "hires": len(filled),
        "still_there_at_90_days": round(retained / checked, 3) if checked else None,
    }


async def daily(services: Services, business_id: uuid.UUID) -> None:
    """Erase old rejected/withdrawn candidates; nudge once about a candidate waiting a week at one stage."""
    from projectx.spine.notifications.service import notify

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        now = utcnow()
        old = now - timedelta(days=ERASE_AFTER_DAYS)
        for c in (
            await session.execute(
                select(Candidate).where(
                    Candidate.stage.in_(("rejected", "withdrawn")),
                    Candidate.erased_at.is_(None),
                    Candidate.stage_changed_at < old,
                )
            )
        ).scalars():
            await erase(session, business_id, c, AGENT)
        stale = now - timedelta(days=STALE_DAYS)
        waiting = (
            (
                await session.execute(
                    select(Candidate).where(
                        Candidate.stage.in_(OPEN_STAGES),
                        Candidate.stage_changed_at < stale,
                        Candidate.nudged_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        for c in waiting:
            c.nudged_at = now
        if waiting:
            await notify(
                session,
                business_id,
                kind="people.hiring",
                level="info",
                title=f"{len(waiting)} candidate(s) have waited over a week for an answer",
                body="Move them forward or let them know: " + ", ".join(c.name for c in waiting[:5]),
                link="/people/hiring",
            )
