"""The weekly playbook update, for every pack (blueprint §7: "every week: playbooks, instructions, routing rules; the
system proposes edits from wins and misses, tests them against past cases, and ships them as a new version").

A pack's playbook has two layers: the steps written in code (the same for everyone, versioned with the pack), and the
lessons learned for this business, which live here as versions. Once a week, per business, for every pack that has
history:

1. Read the last 90 days of that pack's decisions. A win ran as proposed. A miss was rejected (with the reason the
   founder gave), edited before approval, reversed afterwards, or failed.
2. Propose a lesson for each kind of miss that keeps happening. The test is against the past cases themselves: the
   same kind of miss must be at least 20% of that action's decisions, have happened at least twice in at least two
   different weeks, and show up in both the earlier and the later half of the window, so a one-off never becomes a
   rule and an old problem that stopped retires by itself.
3. If the set of lessons differs from the shipped version, make the next version and ask the founder once for the whole
   week (one decision card for all packs, `gtm.update_playbook`). On a yes the version ships: the lessons go on the
   memory shelf where agents recall them before acting. Undo restores the version before.

A rejected set is not proposed again until it changes. Nothing here uses a model; wording comes from the founder's own
reasons, so the same history always gives the same lessons.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import Index, Integer, String, delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import NotFound
from projectx.kernel.time import utcnow
from projectx.kernel.words import count
from projectx.modules.gtm.actions import UPDATE_PLAYBOOK
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor, undoer
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job, periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.memory.models import MemoryCase
from projectx.spine.memory.service import as_prompt_notes, recall, remember
from projectx.spine.packs.registry import PACKS
from projectx.spine.policy.actions import get_action
from projectx.spine.tenancy.models import Business

log = structlog.get_logger("playbooks")
AGENT = Actor.agent("pack:gtm.learning")
WINDOW_DAYS = 90
MIN_MISSES = 2
MIN_SHARE = 0.2
MIN_WEEKS = 2
MISS_KINDS = (
    "off_brand",
    "wrong_facts",
    "bad_timing",
    "too_salesy",
    "not_needed",
    "too_expensive",
    "other",
    "edited",
    "reversed",
    "failed",
)

LESSON = {
    "off_brand": "Check the brand book's voice and words before drafting {action}; it is often rejected as off brand.",
    "wrong_facts": "Check every name, date and figure for {action} against the records before drafting; "
    "it keeps being rejected for wrong facts.",
    "bad_timing": "Check quiet hours, recent contact and the calendar before proposing {action}; timing is often off.",
    "too_salesy": "Keep {action} helpful and plain: no pressure, urgency or hype; it is often rejected as too salesy.",
    "not_needed": "Only propose {action} when the records show a clear trigger; it is often rejected as not needed.",
    "too_expensive": "For {action}, offer the cheapest option that works first; it is often rejected as too expensive.",
    "other": "Founders keep rejecting {action}; read the notes on the rejected cards before drafting it.",
    "edited": "The founder usually edits {action} before approving; follow the last approved versions closely.",
    "reversed": "The founder keeps undoing {action}; explain what it will change and ask before it runs.",
    "failed": "{action} keeps failing; check that the app or data it needs is connected before proposing it.",
}


class PlaybookVersion(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "playbook_versions"
    __table_args__ = (Index("uq_playbook_versions", "business_id", "pack_key", "version", unique=True),)

    pack_key: Mapped[str] = mapped_column(String(60))
    version: Mapped[int] = mapped_column(Integer)
    rules: Mapped[list[Any]] = mapped_column(default=list)  # [{id, action, miss, text, support, share}]
    status: Mapped[str] = mapped_column(
        String(12), default="proposed"
    )  # proposed | shipped | reverted | rejected | superseded
    basis: Mapped[dict[str, Any]] = mapped_column(default=dict)
    backtest: Mapped[dict[str, Any]] = mapped_column(default=dict)
    decision_id: Mapped[uuid.UUID | None]
    shipped_at: Mapped[datetime | None]


class PlaybookChanged(EventData):
    pack: str
    version: int
    status: str
    rules: int


register_event("spine.playbook.changed", "A pack's learned playbook was proposed, shipped or reverted", PlaybookChanged)


@dataclass(frozen=True)
class Case:
    at: datetime
    action: str
    outcome: str  # win, or one of MISS_KINDS


def outcome_of(d: Decision) -> str | None:
    """How one decision turned out, or None while it is undecided."""
    if d.status == "rejected":
        return d.reason_code if d.reason_code in MISS_KINDS else "other"
    if d.status == "undone":
        return "reversed"
    if d.status == "failed":
        return "failed"
    if d.status in ("executed", "done"):
        return "edited" if d.edited else "win"
    return None


def week_of(at: datetime) -> str:
    y, w, _ = at.isocalendar()
    return f"{y}-W{w:02d}"


def propose_rules(
    cases: list[Case], *, since: datetime, until: datetime
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The lessons the history supports, and the test that supports them."""
    mid = since + (until - since) / 2
    by_action: dict[str, list[Case]] = {}
    for c in cases:
        by_action.setdefault(c.action, []).append(c)
    rules: list[dict[str, Any]] = []
    checked = 0
    for action, items in sorted(by_action.items()):
        total = len(items)
        for miss in MISS_KINDS:
            hits = [c for c in items if c.outcome == miss]
            if not hits:
                continue
            checked += 1
            share = len(hits) / total
            early, late = sum(1 for c in hits if c.at < mid), sum(1 for c in hits if c.at >= mid)
            weeks = len({week_of(c.at) for c in hits})
            if len(hits) < MIN_MISSES or share < MIN_SHARE or weeks < MIN_WEEKS or not early or not late:
                continue
            act = get_action(action)
            rules.append(
                {
                    "id": f"{action}:{miss}",
                    "action": action,
                    "miss": miss,
                    "text": LESSON[miss].format(action=f"“{act.title}”" if act else action),
                    "support": len(hits),
                    "share": round(share, 3),
                }
            )
    test = {
        "window_days": WINDOW_DAYS,
        "decisions": len(cases),
        "kinds_checked": checked,
        "kept": len(rules),
        "needs": f"at least {MIN_MISSES} misses, {MIN_SHARE:.0%} of the action, {MIN_WEEKS} weeks, "
        "and both halves of the window",
    }
    return rules, test


def pack_of_action(action_type: str) -> str | None:
    a = get_action(action_type)
    return a.pack if a else None


async def gather(session: AsyncSession, since: datetime) -> dict[str, list[Case]]:
    """Decided decisions since ``since``, grouped by the pack their action belongs to."""
    out: dict[str, list[Case]] = {}
    rows = await session.execute(select(Decision).where(Decision.created_at >= since, Decision.kind != "promotion"))
    for d in rows.scalars():
        pack = pack_of_action(d.action_type)
        outcome = outcome_of(d)
        if pack is None or pack not in PACKS or outcome is None:
            continue
        out.setdefault(pack, []).append(Case(d.decided_at or d.created_at, d.action_type, outcome))
    return out


def _ids(rules: list[dict[str, Any]]) -> list[str]:
    return sorted(r["id"] for r in rules)


async def current(session: AsyncSession, pack_key: str) -> PlaybookVersion | None:
    found: PlaybookVersion | None = await session.scalar(
        select(PlaybookVersion)
        .where(PlaybookVersion.pack_key == pack_key, PlaybookVersion.status == "shipped")
        .order_by(PlaybookVersion.version.desc())
        .limit(1)
    )
    return found


async def _history(session: AsyncSession, pack_key: str) -> list[PlaybookVersion]:
    return list(
        (
            await session.execute(
                select(PlaybookVersion).where(PlaybookVersion.pack_key == pack_key).order_by(PlaybookVersion.version)
            )
        ).scalars()
    )


async def update_week(services: Services, business_id: uuid.UUID, now: datetime) -> dict[str, Any]:
    """The weekly job body for one business. Returns what was proposed."""
    since = now - timedelta(days=WINDOW_DAYS)
    proposed: list[PlaybookVersion] = []
    async with services.db.tenant(business_id) as session:
        evidence = await gather(session, since)
        for pack_key, cases in sorted(evidence.items()):
            rules, test = propose_rules(cases, since=since, until=now)
            versions = await _history(session, pack_key)
            shipped = next((v for v in reversed(versions) if v.status == "shipped"), None)
            now_ids = _ids(rules)
            if shipped is not None and _ids(shipped.rules) == now_ids:
                continue
            if shipped is None and not rules:
                continue
            skip = False
            for v in versions:
                if v.status != "proposed":
                    skip = skip or (v.status == "rejected" and _ids(v.rules) == now_ids)
                    continue
                d = await session.get(Decision, v.decision_id) if v.decision_id else None
                if d is not None and d.status == "pending" and _ids(v.rules) == now_ids:
                    skip = True  # the same set is already waiting on the founder
                elif d is not None and d.status in ("rejected", "expired", "cancelled"):
                    v.status = "rejected" if d.status == "rejected" else "superseded"
                    skip = skip or (v.status == "rejected" and _ids(v.rules) == now_ids)
                else:
                    v.status = "superseded"
            if skip:
                continue
            new = PlaybookVersion(
                business_id=business_id,
                pack_key=pack_key,
                version=(versions[-1].version + 1) if versions else 1,
                rules=rules,
                basis={
                    "from": since.isoformat(),
                    "to": now.isoformat(),
                    "wins": sum(1 for c in cases if c.outcome == "win"),
                    "misses": sum(1 for c in cases if c.outcome != "win"),
                },
                backtest=test,
            )
            session.add(new)
            await session.flush()
            proposed.append(new)
            await append(
                session,
                business_id=business_id,
                type="spine.playbook.changed",
                actor=AGENT,
                subject=("playbook", new.id),
                data={"pack": pack_key, "version": new.version, "status": "proposed", "rules": len(rules)},
            )
        if not proposed:
            return {"proposed": 0}
        packs = ", ".join(sorted(PACKS[v.pack_key].title for v in proposed))
        outcome = await decisions.propose(
            session,
            business_id,
            decisions.Proposal(
                action_type=UPDATE_PLAYBOOK.key,
                title=f"Update how {len(proposed)} job{'s are' if len(proposed) != 1 else ' is'} done: {packs}"[:200],
                summary="; ".join(f"{PACKS[v.pack_key].title}: {count(len(v.rules), 'lesson')}" for v in proposed)[
                    :1000
                ],
                payload={"version_ids": [str(v.id) for v in proposed]},
                preview={
                    "changes": [
                        {
                            "pack": v.pack_key,
                            "version": v.version,
                            "lessons": [r["text"] for r in v.rules],
                            "tested_on": v.backtest["decisions"],
                        }
                        for v in proposed
                    ]
                },
                why_now="This week's review of what was approved, edited, rejected or undone.",
                if_no="Nothing changes; the same lessons are not proposed again until the history changes.",
                undo="Restores the previous version of each playbook.",
                requested_by="pack:gtm.learning",
                priority=45,
            ),
        )
        for v in proposed:
            v.decision_id = outcome.decision_id
        return {"proposed": len(proposed), "decision_id": str(outcome.decision_id) if outcome.decision_id else None}


async def _ship(session: AsyncSession, business_id: uuid.UUID, v: PlaybookVersion, actor: Actor) -> None:
    await session.execute(
        delete(MemoryCase).where(
            MemoryCase.business_id == business_id,
            MemoryCase.shelf == "playbook",
            MemoryCase.tags.contains([v.pack_key]),
        )
    )
    for r in v.rules:
        await remember(
            session,
            business_id,
            shelf="playbook",
            kind="playbook_rule",
            title=r["text"][:300],
            lesson=r["text"],
            tags=[v.pack_key],
            action_type=r["action"],
            weight=1.5,
        )
    v.status, v.shipped_at = "shipped", utcnow()
    await append(
        session,
        business_id=business_id,
        type="spine.playbook.changed",
        actor=actor,
        subject=("playbook", v.id),
        data={"pack": v.pack_key, "version": v.version, "status": "shipped", "rules": len(v.rules)},
    )


@executor(UPDATE_PLAYBOOK.key)
async def _ship_versions(ctx: ExecutionContext) -> ExecutionResult:
    done: list[str] = []
    undo: list[dict[str, Any]] = []
    async with ctx.services.db.tenant(ctx.business_id) as session:
        for raw in ctx.payload["version_ids"]:
            v = await session.get(PlaybookVersion, uuid.UUID(raw), with_for_update=True)
            if v is None:
                raise NotFound("Playbook version not found")
            if v.status == "shipped":
                continue
            before = await current(session, v.pack_key)
            if before is not None:
                before.status = "superseded"
            undo.append({"version_id": str(v.id), "restore": str(before.id) if before else None})
            await _ship(session, ctx.business_id, v, AGENT)
            done.append(v.pack_key)
    return ExecutionResult(
        data={"shipped": done}, undo_payload={"items": undo}, summary=f"Updated {count(len(done), 'playbook')}."
    )


@undoer(UPDATE_PLAYBOOK.key)
async def _restore(ctx: ExecutionContext) -> dict[str, Any]:
    restored = 0
    async with ctx.services.db.tenant(ctx.business_id) as session:
        for item in (ctx.undo_payload or {}).get("items", []):
            v = await session.get(PlaybookVersion, uuid.UUID(item["version_id"]), with_for_update=True)
            if v is None or v.status != "shipped":
                continue
            v.status = "reverted"
            await session.execute(
                delete(MemoryCase).where(
                    MemoryCase.business_id == ctx.business_id,
                    MemoryCase.shelf == "playbook",
                    MemoryCase.tags.contains([v.pack_key]),
                )
            )
            if item.get("restore"):
                old = await session.get(PlaybookVersion, uuid.UUID(item["restore"]), with_for_update=True)
                if old is not None:
                    await _ship(session, ctx.business_id, old, AGENT)
            await append(
                session,
                business_id=ctx.business_id,
                type="spine.playbook.changed",
                actor=AGENT,
                subject=("playbook", v.id),
                data={"pack": v.pack_key, "version": v.version, "status": "reverted", "rules": len(v.rules)},
            )
            restored += 1
    return {"restored": restored}


async def lessons_for(session: AsyncSession, business_id: uuid.UUID, pack_key: str, *, limit: int = 8) -> str:
    """The shipped lessons for a pack, as notes to put in a prompt before the agent acts."""
    cases = await recall(session, business_id, shelf="playbook", kind="playbook_rule", tags=[pack_key], limit=limit)
    return as_prompt_notes(cases).replace("Lessons from this business's history:", "How things are done here:")


# ---------------------------------------------------------------- the weekly schedule


@job("spine.playbooks.update", max_attempts=3, timeout_s=300, priority=60)
async def _weekly_job(ctx: JobContext) -> dict[str, Any]:
    return await update_week(ctx.services, ctx.require_business(), utcnow())


@periodic("spine.playbooks.weekly", every=timedelta(hours=6))
async def weekly(services: Services, now: datetime) -> None:
    """Once per business per ISO week (the job's idempotency key), whenever this wakes first."""
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    for bid in bids:
        async with services.db.tenant(bid) as session:
            await enqueue(
                session,
                "spine.playbooks.update",
                {"week": week_of(now)},
                business_id=bid,
                idempotency_key=f"playbooks:{bid}:{week_of(now)}",
            )


def version_view(v: PlaybookVersion) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "pack": v.pack_key,
        "pack_title": PACKS[v.pack_key].title if v.pack_key in PACKS else v.pack_key,
        "version": v.version,
        "status": v.status,
        "lessons": [r["text"] for r in v.rules],
        "rules": v.rules,
        "tested": v.backtest,
        "basis": v.basis,
        "decision_id": str(v.decision_id) if v.decision_id else None,
        "shipped_at": v.shipped_at.isoformat() if v.shipped_at else None,
    }
