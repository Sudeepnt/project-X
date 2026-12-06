"""The coordinator (blueprint §7 coordination rule 2: "a coordinator that breaks ties and deadlocks between agents").

Departments work alone, so two of them can reach for the same person at once: finance reminds a customer about an
unpaid invoice while sales sends a pitch and support is answering their ticket. The coordinator sees every proposal
before it is recorded and settles it from rules, never from a model:

- One message to a person at a time. Actions that message a person belong to the group ``message_to_person``, each
  with a rank (lower goes first): a legal notice, then a payment reminder, then a support reply, then sales, then
  asking for a review. When a proposal reaches a person who already has another open message from the group, the
  higher rank goes first, an equal rank goes to the older one. The other one is held behind it: it needs a person
  (never runs alone), shows why on its card, and cannot be approved until the one in front is decided.
- Nothing is ever dropped. A hold only orders work; both stay on the founder's list.
- Deadlocks cannot stand. A hold ends when the one in front is decided, cancelled, expired or failed, after 48 hours
  if the founder simply hasn't looked (so a stale card never blocks urgent work for ever), and any cycle in the
  holds (which the ordering rule prevents, and the sweep checks for anyway) is cut at its lowest-ranked member.
- A person already messaged in the last 24 hours by a different department gets the same soft hold, without blocking:
  the card says who wrote to them and when.

Holds are stored as reasons on the decision's own card (code ``coordinator.hold:<decision id>``), so the founder
reads the same explanation the sweep acts on. Resolutions are recorded in the ledger by kind and action type only.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.policy.engine import Violation
from projectx.spine.tenancy.models import Business

log = structlog.get_logger("coordinator")
AGENT = Actor.agent("coordinator")
HOLD = "coordinator.hold:"
RECENT = "coordinator.recent"
RELEASED = "coordinator.released"
HOLD_HOURS = 48
RECENT_HOURS = 24
OPEN = ("pending", "approved", "executing")
DONE = ("executed", "done")
GROUP = "message_to_person"

# action -> rank in the group (lower goes first)
RANK: dict[str, int] = {
    "legal.send_demand_letter": 10,
    "finance.send_reminder": 20,
    "ops.reply_ticket": 30,
    "gtm.send_outreach": 40,
    "gtm.ask_for_review": 50,
}


class CoordinatorEvent(EventData):
    kind: str  # hold | release | cycle
    action_type: str
    behind_action_type: str | None = None


register_event("spine.coordinator.resolved", "The coordinator ordered, released or untangled work", CoordinatorEvent)


@dataclass(frozen=True)
class Seen:
    id: uuid.UUID | None
    action: str
    title: str
    status: str
    created_at: datetime
    decided_at: datetime | None


async def target_of(
    session: AsyncSession, action: str, payload: dict[str, Any], subject: tuple[str, Any] | None
) -> uuid.UUID | None:
    """The person an action would message, or None if it isn't a message to a person."""
    if action not in RANK:
        return None
    from projectx.modules.finance.models import Invoice
    from projectx.modules.gtm.sales import Outreach
    from projectx.modules.ops.models import Ticket

    try:
        if subject and subject[0] == "contact":
            return uuid.UUID(str(subject[1]))
        if payload.get("contact_id"):
            return uuid.UUID(str(payload["contact_id"]))
        for key, model in (("invoice_id", Invoice), ("ticket_id", Ticket), ("outreach_id", Outreach)):
            if payload.get(key):
                row = await session.get(model, uuid.UUID(str(payload[key])))
                found = getattr(row, "contact_id", None)
                return found if isinstance(found, uuid.UUID) else None
    except ValueError:
        return None
    return None


def _first(a: Seen, b: Seen) -> bool:
    """Does ``a`` go before ``b``? Rank, then the older, then the smaller id (so two never both win)."""
    ra, rb = RANK[a.action], RANK[b.action]
    if ra != rb:
        return ra < rb
    if a.created_at != b.created_at:
        return a.created_at < b.created_at
    return str(a.id) < str(b.id)


async def _around(
    session: AsyncSession, business_id: uuid.UUID, person: uuid.UUID, now: datetime, *, exclude: uuid.UUID | None = None
) -> list[tuple[Seen, bool]]:
    """Other messages to this person: (what, still open?) for open ones and ones done in the last 24 hours."""
    since = now - timedelta(hours=RECENT_HOURS)
    rows = (
        await session.execute(
            select(Decision)
            .where(
                Decision.business_id == business_id,
                Decision.action_type.in_(RANK),
                (Decision.status.in_(OPEN)) | ((Decision.status.in_(DONE)) & (Decision.executed_at >= since)),
            )
            .limit(200)
        )
    ).scalars()
    out: list[tuple[Seen, bool]] = []
    for d in rows:
        if exclude is not None and d.id == exclude:
            continue
        subject = (d.subject_type, d.subject_id) if d.subject_type and d.subject_id else None
        if await target_of(session, d.action_type, d.payload or {}, subject) == person:
            out.append((Seen(d.id, d.action_type, d.title, d.status, d.created_at, d.executed_at), d.status in OPEN))
    return out


async def review(
    session: AsyncSession,
    business_id: uuid.UUID,
    action: str,
    payload: dict[str, Any],
    subject: tuple[str, Any] | None,
    now: datetime | None = None,
) -> tuple[Violation, ...]:
    """Before a proposal is recorded: soft violations when it must wait behind another message to the same person."""
    now = now or utcnow()
    person = await target_of(session, action, payload, subject)
    if person is None:
        return ()
    me = Seen(None, action, "", "new", now, None)
    out: list[Violation] = []
    for other, is_open in await _around(session, business_id, person, now):
        if is_open and not _first(me, other):
            out.append(
                Violation(
                    f"{HOLD}{other.id}",
                    f"Another message to this person is ahead of this one: “{other.title}”. Decide that first.",
                    hard=False,
                )
            )
        elif not is_open:
            when = other.decided_at.strftime("%H:%M") if other.decided_at else "recently"
            out.append(
                Violation(RECENT, f"They were written to in the last day (“{other.title}”, {when}).", hard=False)
            )
    return tuple(out[:3])


async def settle(session: AsyncSession, decision: Decision, now: datetime | None = None) -> int:
    """After a proposal is recorded: any other open message to the same person that this one outranks now waits
    behind it. Returns how many were put behind."""
    now = now or utcnow()
    if decision.action_type not in RANK:
        return 0
    subject = (decision.subject_type, decision.subject_id) if decision.subject_type and decision.subject_id else None
    person = await target_of(session, decision.action_type, decision.payload or {}, subject)
    if person is None:
        return 0
    me = Seen(decision.id, decision.action_type, decision.title, decision.status, decision.created_at, None)
    held = 0
    for other, is_open in await _around(session, decision.business_id, person, now, exclude=decision.id):
        if not is_open or other.status != "pending" or not _first(me, other):
            continue
        d = await session.get(Decision, other.id, with_for_update=True)
        if d is None or any(str(r.get("code", "")).startswith(HOLD + str(decision.id)) for r in d.reasons):
            continue
        d.reasons = [
            *d.reasons,
            {
                "code": f"{HOLD}{decision.id}",
                "cap": "ask_first",
                "at": now.isoformat(),
                "message": f"Another message to this person now goes first: “{decision.title}”. Decide that first.",
            },
        ]
        await append(
            session,
            business_id=decision.business_id,
            type="spine.coordinator.resolved",
            actor=AGENT,
            subject=("decision", d.id),
            data={"kind": "hold", "action_type": d.action_type, "behind_action_type": decision.action_type},
        )
        held += 1
    return held


def holders(d: Decision) -> list[tuple[uuid.UUID, int]]:
    """The decisions this one waits behind: (their id, the index of the reason that says so)."""
    out = []
    for i, r in enumerate(d.reasons or []):
        code = str(r.get("code", ""))
        if code.startswith(HOLD):
            try:
                out.append((uuid.UUID(code[len(HOLD) :]), i))
            except ValueError:
                continue
    return out


async def blocking(session: AsyncSession, d: Decision, now: datetime | None = None) -> Decision | None:
    """The open decision this one must wait for, or None if it is free."""
    now = now or utcnow()
    for hid, i in holders(d):
        other = await session.get(Decision, hid)
        if other is None or other.status not in OPEN:
            continue
        since = _at(d.reasons[i], d.created_at)
        if now - since >= timedelta(hours=HOLD_HOURS):
            continue
        return other
    return None


def _at(reason: dict[str, Any], default: datetime) -> datetime:
    try:
        return datetime.fromisoformat(str(reason["at"]))
    except (KeyError, ValueError):
        return default


async def assert_free(session: AsyncSession, d: Decision) -> None:
    """Called when someone approves a card: it may not go while the one ahead of it is still undecided."""
    ahead = await blocking(session, d)
    if ahead is not None:
        raise Conflict(
            f"This waits for another message to the same person: “{ahead.title}”. Decide that first "
            f"(a hold clears by itself after {HOLD_HOURS} hours).",
            code="coordinator_hold",
        )


async def sweep(services: Services, business_id: uuid.UUID, now: datetime) -> dict[str, int]:
    """End holds that no longer mean anything, and cut any cycle. Returns counts."""
    counts = {"released": 0, "cycles": 0}
    async with services.db.tenant(business_id) as session:
        pending = list(
            (await session.execute(select(Decision).where(Decision.status == "pending").with_for_update())).scalars()
        )
        by_id = {d.id: d for d in pending}
        edges: dict[uuid.UUID, set[uuid.UUID]] = {}
        for d in pending:
            keep: list[dict[str, Any]] = []
            changed = False
            for r in d.reasons or []:
                code = str(r.get("code", ""))
                if not code.startswith(HOLD):
                    keep.append(r)
                    continue
                try:
                    ahead = uuid.UUID(code[len(HOLD) :])
                except ValueError:
                    changed = True
                    continue
                other = by_id.get(ahead) or await session.get(Decision, ahead)
                stale = now - _at(r, d.created_at) >= timedelta(hours=HOLD_HOURS)
                if other is None or other.status not in OPEN or stale:
                    changed = True
                    counts["released"] += 1
                    note = (
                        "It waited more than two days."
                        if stale and other is not None and other.status in OPEN
                        else "The message ahead of it was decided."
                    )
                    keep.append({"code": RELEASED, "cap": "ask_first", "message": f"No longer waiting. {note}"})
                    await append(
                        session,
                        business_id=business_id,
                        type="spine.coordinator.resolved",
                        actor=AGENT,
                        subject=("decision", d.id),
                        data={
                            "kind": "release",
                            "action_type": d.action_type,
                            "behind_action_type": other.action_type if other else None,
                        },
                    )
                else:
                    keep.append(r)
                    edges.setdefault(d.id, set()).add(ahead)
            if changed:
                d.reasons = keep
        counts["cycles"] = await _cut_cycles(session, business_id, by_id, edges)
    return counts


async def _cut_cycles(
    session: AsyncSession,
    business_id: uuid.UUID,
    by_id: dict[uuid.UUID, Decision],
    edges: dict[uuid.UUID, set[uuid.UUID]],
) -> int:
    """Holds are ordered by rank so a cycle can't form; if one ever does, free its lowest-ranked member."""
    cut = 0
    for start in sorted(edges, key=str):
        path: list[uuid.UUID] = []
        node: uuid.UUID | None = start
        seen: set[uuid.UUID] = set()
        while node is not None and node not in seen and node in edges:
            seen.add(node)
            path.append(node)
            node = next(iter(sorted(edges[node], key=str)), None)
        if node is None or node not in path:
            continue
        loop = path[path.index(node) :]
        victim = max(loop, key=lambda i: (RANK.get(by_id[i].action_type, 99), str(i)))  # the last in line goes
        d = by_id[victim]
        d.reasons = [r for r in d.reasons if not str(r.get("code", "")).startswith(HOLD)] + [
            {"code": RELEASED, "cap": "ask_first", "message": "No longer waiting: the holds formed a loop."}
        ]
        edges.pop(victim, None)
        await append(
            session,
            business_id=business_id,
            type="spine.coordinator.resolved",
            actor=AGENT,
            subject=("decision", d.id),
            data={"kind": "cycle", "action_type": d.action_type},
        )
        cut += 1
    return cut


@periodic("spine.coordinator.sweep", every=timedelta(minutes=30))
async def sweep_all(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    for bid in bids:
        try:
            await sweep(services, bid, now)
        except Exception:
            log.exception("coordinator.sweep_failed", business_id=str(bid))


async def holds(session: AsyncSession) -> list[dict[str, Any]]:
    """Everything waiting behind something else right now, for the founder to read."""
    rows = (await session.execute(select(Decision).where(Decision.status == "pending"))).scalars()
    out = []
    for d in rows:
        ahead = await blocking(session, d)
        if ahead is not None:
            out.append(
                {"decision_id": str(d.id), "title": d.title, "waits_for": str(ahead.id), "waits_for_title": ahead.title}
            )
    return out


def with_violations(p: Any, extra: tuple[Violation, ...]) -> Any:
    return replace(p, violations=(*p.violations, *extra)) if extra else p
