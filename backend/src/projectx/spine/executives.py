"""The executive layer: a lead for every department, and an AI CEO that sets the company's week.

Blueprint §7 coordination rules ("one job per agent, with a clear owner for every task") and §1 ("the founder is the
pilot"): every department is owned by one executive, and one agent above them looks across all of them and says what
matters most this week, who owns it, and what only the founder can decide. Both are plain code over the records, so
every sentence is explainable and costs nothing to produce; no model is asked to judge anything here.

The department lead (`executive_report`): the packs it owns and what level each has earned, its own numbers, what
its briefing says, decisions of its kind waiting on the founder and for how long, mistakes open against it, risks it
owns, and whether the change detector has marked its conditions as changed. Its status is read from those:
``blocked`` (conditions changed, or something critical or high), ``needs_attention`` (a warning, a decision waiting
over three days, an open mistake) or ``on_track``.

The AI CEO (`agenda`): every signal from every department becomes a candidate priority with a score from how bad it
is (critical and high first), how long it has waited, and whether it touches one of the three numbers we steer by:
revenue, profit or churn. The top five are the week's agenda. Each says who owns it, why (the record that raised it),
whether it needs the founder or the department can carry it alone, and how many weeks it has been carried over. The
agenda is stored once a week, so "carried over" is a fact, not a feeling.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Index, String, UniqueConstraint, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.time import today_in, utcnow
from projectx.services import Services
from projectx.spine.brain.words import department
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.modules import modules
from projectx.spine.tenancy.models import Business

TOP = 5
STALE_DECISION_DAYS = 3
SEVERITY = {"critical": 90.0, "high": 100.0, "warning": 40.0, "medium": 60.0, "low": 30.0, "info": 5.0}
# Which of the three numbers a department's trouble reaches first. Revenue, profit or churn; "risk" where the cost is
# a penalty or a lost licence rather than one of the three directly.
MOVES = {
    "gtm": "revenue",
    "finance": "profit",
    "people": "profit",
    "product": "churn",
    "ops": "churn",
    "legal": "risk",
    "compliance": "risk",
    "strategy": "revenue",
    "network": "revenue",
}
MOVE_BONUS = {"revenue": 10.0, "profit": 10.0, "churn": 10.0, "risk": 0.0}
ROLES = {
    "gtm": "Head of Growth",
    "finance": "Finance lead",
    "ops": "Head of Operations and Customer Success",
    "people": "Head of People",
    "legal": "Legal and Admin lead",
    "compliance": "Compliance lead",
    "product": "Head of Product",
    "strategy": "Strategy lead",
    "network": "Network lead",
}


class AgendaSet(EventData):
    week: str
    priorities: int


register_event("spine.agenda.set", "The AI CEO set the company's agenda for the week", AgendaSet)


class CompanyAgenda(IdMixin, TimestampMixin, TenantMixin, Base):
    """One week's agenda per business, kept so carry-over is read from records."""

    __tablename__ = "company_agendas"
    __table_args__ = (
        UniqueConstraint("business_id", "week", name="uq_company_agenda_week"),
        Index("ix_company_agendas_week", "week"),
    )

    week: Mapped[str] = mapped_column(String(10))  # ISO week, 2026-W50
    items: Mapped[list[Any]] = mapped_column(default=list)
    headline: Mapped[str] = mapped_column(String(600), default="")


def role(module: str) -> str:
    return ROLES.get(module, f"{module.replace('_', ' ').capitalize()} lead")


def _module_of(action_type: str) -> str:
    return action_type.split(".", maxsplit=1)[0]


# ---------------------------------------------------------------- signals from every department


async def _signals(session: AsyncSession, business: Business, now: datetime) -> list[dict[str, Any]]:
    """Everything any department is saying that might deserve the founder's week."""
    from projectx.modules.strategy.models import Objective
    from projectx.modules.strategy.service import company_numbers, find_risks, metric_value, objective_state
    from projectx.spine.bench.review import with_us
    from projectx.spine.decisions.models import Decision
    from projectx.spine.incidents import Incident
    from projectx.spine.policy.models import PolicySettings

    out: list[dict[str, Any]] = []
    numbers = await company_numbers(session, business.id)
    for r in find_risks(numbers):
        out.append(
            {
                "key": f"risk:{r.key}",
                "module": r.module,
                "base": SEVERITY[r.severity],
                "title": r.message,
                "why": f"Found by the checks that run across the business. How bad: {r.severity}.",
                "source": "risk",
            }
        )
    for module in modules():
        if module.briefing is None:
            continue
        for item in await module.briefing(session, business.id):
            if item.level in ("critical", "warning"):
                out.append(
                    {
                        "key": f"briefing:{module.key}:{item.kind}",
                        "module": module.key,
                        "base": SEVERITY[item.level],
                        "title": item.title,
                        "why": item.body or f"{department(module.key)} says this needs attention.",
                        "source": "briefing",
                        "link": item.link,
                    }
                )
    pending = (await session.execute(select(Decision).where(Decision.status == "pending", ~with_us()))).scalars().all()
    by_module: dict[str, list[Decision]] = {}
    for d in pending:
        by_module.setdefault(_module_of(d.action_type), []).append(d)
    for key, ds in by_module.items():
        oldest = min(ds, key=lambda d: d.created_at)
        age = (now - oldest.created_at).days
        if age >= STALE_DECISION_DAYS:
            out.append(
                {
                    "key": f"decisions:{key}",
                    "module": key,
                    "base": 25.0 + min(age, 14) * 4,
                    "title": f"{len(ds)} decision{'s' * (len(ds) != 1)} waiting on you, the oldest for {age} days.",
                    "why": "Work in this department is held until you decide.",
                    "source": "decisions",
                    "decision_ids": [str(d.id) for d in sorted(ds, key=lambda d: d.created_at)[:10]],
                }
            )
    # The same mistake made again is one thing to fix, not several lines: the worst, then the first, speaks for them.
    mistakes: dict[tuple[str, str], list[Incident]] = {}
    for i in (
        await session.execute(
            select(Incident)
            .where(Incident.status == "open")
            .order_by(Incident.severity.desc(), Incident.occurred_at, Incident.id)
        )
    ).scalars():
        mistakes.setdefault((i.module, i.title), []).append(i)
    for same in mistakes.values():
        i = same[0]
        out.append(
            {
                "key": f"incident:{i.id}",
                "module": i.module,
                "base": 100.0 * float(i.severity),
                "title": i.title,
                "why": "A mistake nobody has closed yet: say what caused it and what was fixed."
                if len(same) == 1
                else f"This went wrong {len(same)} times and nobody has closed it yet: say what caused it and what "
                "was fixed.",
                "source": "incident",
            }
        )
    today = today_in(business.timezone)
    for o in (await session.execute(select(Objective).where(Objective.status == "active"))).scalars():
        status, _ = objective_state(o, metric_value(numbers, o.metric), today)
        if status == "missed":
            out.append(
                {
                    "key": f"objective:{o.id}",
                    "module": o.metric.split(".")[0],
                    "base": 70.0,
                    "title": f"A target was missed: {o.title}",
                    "why": "Its date passed before it was reached. Set a new date, or drop it.",
                    "source": "objective",
                }
            )
    policy = await session.get(PolicySettings, business.id)
    for mod, since in (policy.degraded_modules if policy else {}).items():
        out.append(
            {
                "key": f"changed:{mod}",
                "module": mod,
                "base": 80.0,
                "title": f"Something changed in {department(mod)}. The AI asks first there until you have looked.",
                "why": f"Its numbers have been outside their usual range since {str(since)[:10]}.",
                "source": "change",
            }
        )
    return out


def _score(s: dict[str, Any], carried: int) -> float:
    move = MOVES.get(s["module"], "risk")
    return float(s["base"]) + MOVE_BONUS[move] + 5.0 * min(carried, 4)


async def _carried(session: AsyncSession, week: str) -> dict[str, int]:
    """For each item key, in how many weeks in a row, ending last week, it was on the agenda."""
    rows = (
        (
            await session.execute(
                select(CompanyAgenda).where(CompanyAgenda.week < week).order_by(CompanyAgenda.week.desc()).limit(8)
            )
        )
        .scalars()
        .all()
    )
    out: dict[str, int] = {}
    alive: set[str] | None = None
    for r in rows:
        keys = {i["key"] for i in r.items}
        alive = keys if alive is None else alive & keys
        if not alive:
            break
        for k in alive:
            out[k] = out.get(k, 0) + 1
    return out


async def agenda(session: AsyncSession, business: Business, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    today = today_in(business.timezone)
    week = f"{today.isocalendar().year}-W{today.isocalendar().week:02d}"
    signals = await _signals(session, business, now)
    carried = await _carried(session, week)
    ranked = sorted(signals, key=lambda s: (-_score(s, carried.get(s["key"], 0)), s["key"]))[:TOP]
    items = []
    for n, s in enumerate(ranked, 1):
        weeks = carried.get(s["key"], 0)
        items.append(
            {
                "rank": n,
                "key": s["key"],
                "owner": s["module"],
                "owner_role": role(s["module"]),
                "title": s["title"],
                "why": s["why"],
                "moves": MOVES.get(s["module"], "risk"),
                "score": round(_score(s, weeks), 1),
                "needs_founder": s["source"] == "decisions" or SEVERITY["high"] <= s["base"],
                "decision_ids": s.get("decision_ids", []),
                "link": s.get("link"),  # where the department itself would send you, inside the business
                "carried_weeks": weeks,
            }
        )
    headline = (
        "Nothing needs your week: every department is on track."
        if not items
        else f"{len(items)} thing{'s' * (len(items) != 1)} for this week; the first is {items[0]['title'][:200]}"
    )
    return {"week": week, "headline": headline, "items": items, "considered": len(signals)}


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    """Set and store this week's agenda, once."""
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        out = await agenda(session, business)
        if await session.scalar(select(CompanyAgenda.id).where(CompanyAgenda.week == out["week"])):
            return
        session.add(
            CompanyAgenda(business_id=business_id, week=out["week"], items=out["items"], headline=out["headline"][:600])
        )
        await append(
            session,
            business_id=business_id,
            type="spine.agenda.set",
            actor=Actor.agent("ceo"),
            data={"week": out["week"], "priorities": len(out["items"])},
        )


# ---------------------------------------------------------------- the department leads


async def executive_report(
    session: AsyncSession, business: Business, module_key: str, now: datetime | None = None
) -> dict[str, Any]:
    from projectx.modules.strategy.service import company_numbers, find_risks
    from projectx.spine.bench.review import with_us
    from projectx.spine.decisions.models import Decision
    from projectx.spine.incidents import Incident
    from projectx.spine.packs.registry import PACKS
    from projectx.spine.policy.models import AutonomyState, PolicySettings

    now = now or utcnow()
    module = next((m for m in modules() if m.key == module_key), None)
    if module is None:
        raise KeyError(module_key)
    numbers = (await company_numbers(session, business.id)).get(module_key, {}) if module.numbers else {}
    briefing = [
        {"kind": i.kind, "title": i.title, "body": i.body, "level": i.level, "link": i.link}
        for i in (await module.briefing(session, business.id) if module.briefing else [])
    ]
    pack_rows = [p for p in PACKS.values() if p.module == module_key]
    action_types = {a.key for p in pack_rows for a in p.actions()}
    levels: dict[str, int] = {}
    if action_types:
        for state in (
            await session.execute(select(AutonomyState).where(AutonomyState.action_type.in_(action_types)))
        ).scalars():
            levels[str(state.level)] = levels.get(str(state.level), 0) + 1
    pending = (await session.execute(select(Decision).where(Decision.status == "pending", ~with_us()))).scalars().all()
    mine = [d for d in pending if _owner_of(d.action_type) == module_key]
    oldest_days = max(((now - d.created_at).days for d in mine), default=0)
    incidents = (
        await session.scalar(
            select(func.count()).select_from(Incident).where(Incident.status == "open", Incident.module == module_key)
        )
    ) or 0
    risks = [r for r in find_risks(await company_numbers(session, business.id)) if r.module == module_key]
    policy = await session.get(PolicySettings, business.id)
    changed = bool(policy and module_key in policy.degraded_modules)
    critical = any(b["level"] == "critical" for b in briefing) or any(r.severity == "high" for r in risks)
    attention = (
        any(b["level"] == "warning" for b in briefing)
        or oldest_days >= STALE_DECISION_DAYS
        or incidents > 0
        or bool(risks)
    )
    status = "blocked" if changed or critical else "needs_attention" if attention else "on_track"
    why: list[str] = []
    if changed:
        why.append("Something changed here, so the AI asks first until you have looked.")
    why += [r.message for r in risks]
    why += [str(b["title"]) for b in briefing if b["level"] in ("critical", "warning")]
    if oldest_days >= STALE_DECISION_DAYS:
        why.append(f"A decision has waited {oldest_days} days.")
    if incidents:
        why.append(
            "1 mistake nobody has closed yet." if incidents == 1 else f"{incidents} mistakes nobody has closed yet."
        )
    return {
        "module": module_key,
        "title": module.title,
        "name": department(module_key),  # what a founder calls it
        "executive": role(module_key),
        "status": status,
        "why": why,
        "owns_packs": [{"key": p.key, "title": p.title, "version": p.version} for p in pack_rows],
        "autonomy_levels": levels,
        "numbers": numbers,
        "briefing": briefing,
        "decisions_waiting": {"count": len(mine), "oldest_days": oldest_days},
        "open_incidents": int(incidents),
        "risks": [{"key": r.key, "severity": r.severity, "message": r.message} for r in risks],
        "conditions_changed": changed,
    }


DONE = ("executed", "done")
RECENT_SHOWN = 12


def _owner_of(action_type: str) -> str:
    """The department whose lead answers for this action: its skill's, which is not always the first word of its key
    ("admin." and "success." work belongs to Legal and admin, and to Operations)."""
    from projectx.spine.packs.registry import PACKS
    from projectx.spine.policy.actions import get_action

    action = get_action(action_type)
    pack = PACKS.get(action.pack) if action is not None and action.pack else None
    return pack.module if pack is not None else action.module if action is not None else _module_of(action_type)


async def work_done(session: AsyncSession, since: datetime) -> dict[str, dict[str, int]]:
    """Per department, how its work turned out: done, done after a person changed it, turned down, undone, failed.
    Counted from the decision cards, so a count is something that happened, never something claimed."""
    from projectx.spine.decisions.models import DECISION_KINDS, Decision

    rows = await session.execute(
        select(Decision.action_type, Decision.status, Decision.edited, func.count())
        .where(Decision.created_at >= since, Decision.kind.in_(DECISION_KINDS), Decision.kind != "promotion")
        .group_by(Decision.action_type, Decision.status, Decision.edited)
    )
    out: dict[str, dict[str, int]] = {}
    for action_type, status, edited, n in rows.tuples():
        row = out.setdefault(
            _owner_of(action_type), {"done": 0, "changed": 0, "turned_down": 0, "undone": 0, "failed": 0}
        )
        if status in DONE:
            row["done"] += n
            row["changed"] += n if edited else 0
        elif status in ("undone", "failed"):
            row[status] += n
        elif status == "rejected":
            row["turned_down"] += n
    return out


async def recent_work(session: AsyncSession, module_key: str, limit: int = RECENT_SHOWN) -> list[dict[str, Any]]:
    """The last things this department carried out, was stopped from doing, or got wrong."""
    from projectx.spine.decisions.models import DECISION_KINDS, Decision
    from projectx.spine.policy.actions import all_actions

    mine = [a.key for a in all_actions() if _owner_of(a.key) == module_key]
    when = func.coalesce(Decision.executed_at, Decision.decided_at, Decision.updated_at)
    rows = await session.execute(
        select(Decision, when)
        .where(
            Decision.action_type.in_(mine),
            Decision.kind.in_(DECISION_KINDS),
            Decision.kind != "promotion",
            Decision.status.in_((*DONE, "rejected", "undone", "failed")),
        )
        .order_by(when.desc())
        .limit(limit)
    )
    return [
        {
            "decision_id": str(d.id),
            "title": d.title,
            "status": d.status,
            "changed": d.edited,
            "alone": d.kind == "auto",
            "at": at.isoformat(),
        }
        for d, at in rows.tuples()
    ]


async def all_reports(session: AsyncSession, business: Business, now: datetime | None = None) -> list[dict[str, Any]]:
    out = []
    for m in modules():
        if m.key in ROLES or m.numbers or m.briefing:
            out.append(await executive_report(session, business, m.key, now))
    return out


async def history(session: AsyncSession, limit: int = 12) -> list[dict[str, Any]]:
    rows = (await session.execute(select(CompanyAgenda).order_by(CompanyAgenda.week.desc()).limit(limit))).scalars()
    return [{"week": r.week, "headline": r.headline, "items": r.items} for r in rows]
