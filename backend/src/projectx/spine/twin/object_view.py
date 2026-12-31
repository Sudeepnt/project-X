"""One object of the business, whole: its properties, its links both ways, the actions on it, who owns it and by
which rules, and its trace (founder's mandate, step D).

Read-only. Personal details appear only in this answer, never in the ledger.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Uuid, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Forbidden, NotFound
from projectx.kernel.money import format_money
from projectx.spine.tenancy.areas import without_pay
from projectx.spine.tenancy.models import Business
from projectx.spine.twin import objects, rows
from projectx.spine.twin.cash_loop import PATH
from projectx.spine.twin.objects import ObjectType

LABELS = (
    *("name", "title", "number", "subject", "display_name", "headline", "label", "key", "pack", "scope", "text"),
    # Then what tells one of a kind apart when it has no name of its own: who a bill is from, what was asked for.
    *("supplier", "topic", "item", "code", "destination", "idea", "event", "system", "app", "agent_name", "question"),
    *("email", "company", "period", "week", "tax_name"),
)
LINKED_SHOWN = 10  # the newest of each kind of incoming link; `more` says there are others
TRACE_SHOWN = 50

# The column that ties each step of the cash loop to the one before it.
STEP_VIA: dict[str, str] = {
    "deal": "contact_id",
    "proposal": "deal_id",
    "contract": "proposal_id",
    "project": "contract_id",
    "invoice": "project_id",
    "payment": "invoice_id",
}


def plain(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None
    return value


def label(t: ObjectType, row: Any) -> str:
    """What to call it: its own name, else its amount, else the day it was made. Never a piece of its id."""
    for name in LABELS:
        value = getattr(row, name, None)
        if isinstance(value, str) and value.strip():
            return value.strip()[:120]
    for money in ("amount_minor", "total_minor", "value_minor"):
        amount, currency = getattr(row, money, None), getattr(row, "currency", None)
        if isinstance(amount, int) and isinstance(currency, str):
            return f"{t.title} of {format_money(amount, currency)}"
    made = getattr(row, "created_at", None)
    return f"{t.title}, {made.day} {made:%b %Y}" if isinstance(made, datetime) else t.title


async def _find(
    session: AsyncSession, business_id: uuid.UUID, t: ObjectType, object_id: str, role: str
) -> tuple[str, Any] | None:
    for path in t.models:
        keys = objects.key_columns(path)
        if len(keys) != 1:
            continue
        key = keys[0]
        value: Any = object_id
        if isinstance(key.type, Uuid):
            try:
                value = uuid.UUID(object_id)
            except ValueError:
                continue
        mine = rows.allowed(objects.table(path).name, objects.model(path), business_id, role)
        row = await session.scalar(select(objects.model(path)).where(key == value, mine).limit(1))
        if row is not None:
            return path, row
    return None


def _ident(path: str, row: Any) -> str:
    return str(getattr(row, objects.key_columns(path)[0].name))


def _no_pay(value: Any, role: str) -> Any:
    """The same value without what someone is paid, however deep it sits (an offer's card carries the salary)."""
    if isinstance(value, dict):
        return {k: _no_pay(v, role) for k, v in without_pay(value, role).items()}
    return [_no_pay(v, role) for v in value] if isinstance(value, list) else value


def _properties(path: str, row: Any, role: str) -> list[dict[str, Any]]:
    out = []
    shown = without_pay({p["name"]: p for p in objects.properties(path)}, role)
    for prop in shown.values():
        item = {**prop, "value": _no_pay(plain(getattr(row, prop["name"], None)), role)}
        if prop["type"] == "money" and prop.get("currency"):
            item["currency"] = getattr(row, prop["currency"], None)
        out.append(item)
    return out


async def _links_out(
    session: AsyncSession, business_id: uuid.UUID, path: str, row: Any, role: str
) -> list[dict[str, Any]]:
    out = []
    for link in objects.links():
        if link.model != path or not objects.may_see(link.to_table, role):
            continue
        value = getattr(row, link.column, None)
        if value is None:
            continue
        target = objects.BY_KIND[link.to]
        name = None
        for target_path in target.models:
            if objects.table(target_path).name != link.to_table:
                continue
            pointed = objects.model(target_path)
            mine = rows.allowed(link.to_table, pointed, business_id, role)
            found = await session.scalar(select(pointed).where(objects.key_columns(target_path)[0] == value, mine))
            if found is not None:
                name = label(target, found)
        out.append({"via": link.column, "kind": link.to, "id": str(value), "name": name})
    return out


async def _links_in(
    session: AsyncSession, business_id: uuid.UUID, path: str, row: Any, role: str
) -> list[dict[str, Any]]:
    """Every object that points at this one, grouped by the column that points, newest first."""
    here = objects.table(path).name
    ident = getattr(row, "id", None)
    if ident is None:
        return []
    out = []
    for link in objects.links():
        if link.to_table != here or not objects.may_see(objects.table(link.model).name, role):
            continue
        source = objects.model(link.model)
        column = objects.table(link.model).columns[link.column]
        mine = rows.allowed(objects.table(link.model).name, source, business_id, role)
        q = select(source).where(column == ident, mine)
        if "created_at" in objects.table(link.model).columns:
            q = q.order_by(objects.table(link.model).columns["created_at"].desc())
        found = list((await session.execute(q.limit(LINKED_SHOWN + 1))).scalars())
        if not found:
            continue
        t = objects.BY_KIND[link.source]
        out.append(
            {
                "kind": link.source,
                "via": f"{objects.table(link.model).name}.{link.column}",
                "items": [
                    {"id": _ident(link.model, x), "name": label(t, x), "status": plain(getattr(x, "status", None))}
                    for x in found[:LINKED_SHOWN]
                ],
                "more": len(found) > LINKED_SHOWN,
            }
        )
    return out


def _cash_loop(kind: str, out: list[dict[str, Any]], into: list[dict[str, Any]]) -> dict[str, Any] | None:
    if kind not in PATH:
        return None
    step = PATH.index(kind)
    before = None
    if step > 0:
        before = next((x for x in out if x["via"] == STEP_VIA[kind] and x["kind"] == PATH[step - 1]), None)
    after: list[dict[str, Any]] = []
    if step + 1 < len(PATH):
        nxt = PATH[step + 1]
        for group in into:
            if group["kind"] == nxt and group["via"].endswith(f".{STEP_VIA[nxt]}"):
                after = [{"kind": nxt, **item} for item in group["items"]]
    return {"path": list(PATH), "step": step + 1, "before": before, "after": after}


async def _decisions(session: AsyncSession, subject_id: uuid.UUID) -> list[Any]:
    from projectx.spine.decisions.models import Decision

    rows = await session.execute(
        select(Decision)
        .where(Decision.subject_id == subject_id)
        .order_by(Decision.created_at.desc())
        .limit(TRACE_SHOWN)
    )
    return list(rows.scalars())


def _decision_view(d: Any) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "action": d.action_type,
        "status": d.status,
        "title": d.title,
        "asked_by": d.requested_by,
        "at": plain(d.created_at),
        "decided_at": plain(d.decided_at),
    }


async def _levels(session: AsyncSession, business_id: uuid.UUID, keys: list[str]) -> dict[str, int]:
    from projectx.spine.policy.models import AutonomyState

    if not keys:
        return {}
    rows = await session.execute(
        select(AutonomyState.action_type, AutonomyState.level).where(
            AutonomyState.business_id == business_id, AutonomyState.action_type.in_(keys)
        )
    )
    return {k: int(v) for k, v in rows.all()}


async def _actions(
    session: AsyncSession, business_id: uuid.UUID, kind: str, decided: list[Any]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    from projectx.spine.policy.actions import get_action
    from projectx.spine.policy.levels import Level

    keys = objects.actions_by_kind().get(kind, [])
    earned = await _levels(session, business_id, keys)
    levels: dict[str, int] = {}
    out = []
    for key in keys:
        action = get_action(key)
        if action is None:
            continue
        level = Level(earned.get(key, int(action.default_level)))
        levels[key] = int(level)
        out.append(
            {
                "key": key,
                "title": action.title,
                "pack": action.pack,
                "level": {"slug": level.slug, "label": level.label},
                "one_way_door": action.one_way_door,
                "moves_money": action.moves_money,
                "public": action.public,
                "recent": [_decision_view(d) for d in decided if d.action_type == key][:5],
            }
        )
    return out, levels


_MODE_SAYS = {
    "off": ("person", "You switched the AI off for this, so a person does it."),
    "shadow": ("person", "On trial: the AI writes down what it would do, and a person does the real work."),
    "approve": ("agent", "The AI prepares it and a person approves each one."),
    "exception": ("agent", "The AI does it alone within your limits; anything over them comes to a person."),
}


def _who_by_level(levels: list[int]) -> tuple[str, str]:
    from projectx.spine.policy.levels import Level

    if not levels:
        return "agent", "The AI keeps this up to date; it sends nothing out on its own."
    top = max(levels)
    if top <= Level.NEVER:
        return "person", "The AI never does this; a person does."
    if top == Level.DRAFT:
        return "person", "The AI drafts it; a person does it."
    if top == Level.ASK_FIRST:
        return "agent", "The AI prepares it and does it after a person's yes."
    return "agent", "The AI does it and tells you."


async def owner_and_rules(
    session: AsyncSession, business: Business, kind: str, levels: dict[str, int]
) -> list[dict[str, Any]]:
    """For each pack that works on this kind: who does it, its written steps, its gate, the department's specialist."""
    from projectx.spine.activation import service as activation
    from projectx.spine.bench.models import Operator
    from projectx.spine.packs.registry import PACKS
    from projectx.spine.policy.service import get_policy
    from projectx.spine.sops import in_force

    agreed = await activation.current(session, business.id) is not None
    rules = await activation.rules(session, business.id)
    acting = activation.acting_packs()
    policy = await get_policy(session, business.id)
    specialists = list(
        (await session.execute(select(Operator).where(Operator.status == "active").order_by(Operator.display_name)))
        .scalars()
        .all()
    )
    out = []
    for key in objects.packs_by_kind().get(kind, []):
        pack = PACKS.get(key)
        if pack is None:
            continue
        acts = [a.key for a in pack.actions() if objects.ACTION_KIND.get(a.key) == kind]
        rule = rules.get(key)
        if agreed and key in acting:
            by, says = _MODE_SAYS[rule.mode if rule is not None else "off"]
        else:
            by, says = _who_by_level([levels[a] for a in acts if a in levels])
        gate: dict[str, Any]
        if agreed and key in acting:
            gate = {"agreed": True, **(await activation.terms_view(session, rule) if rule else {"mode": "off"})}
        else:
            gate = {
                "agreed": False,
                "approval": policy.approval_mode,
                "per_action_limit_minor": policy.per_action_limit_minor,
                "currency": policy.currency,
            }
        out.append(
            {
                "pack": key,
                "title": pack.title,
                "department": pack.module,
                "by": by,
                "says": says,
                "actions": acts,
                "gate": gate,
                "licensed_expert": pack.handshake,
                "steps": await in_force(session, key),
                "specialists": [op.display_name for op in specialists if pack.module in (op.modules or [])],
            }
        )
    return out


async def trace(session: AsyncSession, subject_id: uuid.UUID, decided: list[Any]) -> dict[str, Any]:
    from projectx.spine.ledger.models import LedgerEvent

    events = (
        await session.execute(
            select(LedgerEvent)
            .where(LedgerEvent.subject_id == subject_id)
            .order_by(LedgerEvent.seq.desc())
            .limit(TRACE_SHOWN)
        )
    ).scalars()
    total = await session.scalar(
        select(func.count()).select_from(LedgerEvent).where(LedgerEvent.subject_id == subject_id)
    )
    return {
        "events": [
            {
                "type": e.type,
                "at": plain(e.occurred_at),
                "actor": e.actor_type,
                "data": e.data,
                "chain": plain(e.correlation_id),
            }
            for e in events
        ],
        "events_total": int(total or 0),
        "decisions": [_decision_view(d) for d in decided],
    }


async def view(session: AsyncSession, business: Business, kind: str, object_id: str, *, role: str) -> dict[str, Any]:
    """`role`: of the person asking. Pay, reviews, candidates and investors are for admins only, here as on the
    department's own screen, and a link to one is left out for anyone else."""
    t = objects.kind_of(kind)
    if t is None:
        raise NotFound(f"There is no kind of object called “{kind}”")
    found = await _find(session, business.id, t, object_id, role)
    if found is None:
        raise NotFound(f"No {t.title.lower()} with that id")
    path, row = found
    if not objects.may_see(objects.table(path).name, role):
        raise Forbidden("Only the owner or an admin can see this.")
    ident = getattr(row, "id", None)
    decided = await _decisions(session, ident) if isinstance(ident, uuid.UUID) else []
    out = await _links_out(session, business.id, path, row, role)
    into = await _links_in(session, business.id, path, row, role)
    actions, levels = await _actions(session, business.id, t.kind, decided)
    return {
        "kind": t.kind,
        "type": t.title,
        "department": t.department,
        "what": t.what,
        "table": objects.table(path).name,
        "id": _ident(path, row),
        "name": label(t, row),
        "properties": _properties(path, row, role),
        "links": {"out": out, "in": into},
        "cash_loop": _cash_loop(t.kind, out, into),
        "actions": actions,
        "owner_and_rules": await owner_and_rules(session, business, t.kind, levels),
        "trace": await trace(session, ident, decided) if isinstance(ident, uuid.UUID) else None,
    }
