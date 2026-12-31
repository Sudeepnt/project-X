"""Own actions: "Close the case", "Accept the extra". One sets a few details, may ask for some of them, and may add a
linked thing. That is all one can do. Moving money, signing, publishing and writing to people outside are the built-in
actions' work, with their own rules; there is no way to write one of those here.

An action that needs a yes becomes a card, like anything else that waits for a person, with the same three choices.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor, undoer
from projectx.spine.identity.models import User
from projectx.spine.jobs.registry import PermanentFailure
from projectx.spine.map import records
from projectx.spine.map.models import MapLink, MapRecord
from projectx.spine.map.records import Look
from projectx.spine.map.shape import Action, Kind, Set_, Shape
from projectx.spine.map.values import said
from projectx.spine.map.versions import current
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level

ACT, ACT_PRIVATE = "spine.map.own_action", "spine.map.private_action"

for _key, _private in ((ACT, False), (ACT_PRIVATE, True)):
    register_action(
        ActionType(
            key=_key,
            module="spine",
            pack="spine.map",
            title="Do one of your own actions" + (" on something only the owner and admins see" if _private else ""),
            description="An action this business added to one of its own things, marked to ask for a yes first.",
            default_level=Level.ASK_FIRST,
            max_level=Level.ASK_FIRST,
            reversible=True,
            undo="Put the details back as they were.",
            pay=_private,  # seen and answered by the owner and admins only
            promotable=False,
        )
    )


def _sets(kind: Kind, sets: Sequence[Set_]) -> list[dict[str, Any]]:
    """The details an action asks for, as the page draws them."""
    asked = [kind.detail(s.detail) for s in sets if s.how == "ask"]
    return [d.model_dump(mode="json") for d in asked if d is not None]


def _added(shape: Shape, a: Action) -> Kind | None:
    link = shape.link(a.adds.link) if a.adds is not None else None
    return shape.kind(link.of) if link is not None else None


def _starts_here(kind: Kind, a: Action, values: Mapping[str, Any]) -> bool:
    return not a.when or (kind.stands is not None and values.get(kind.stands.key) in a.when)


def offered(look: Look, kind: Kind, r: MapRecord, asked: Collection[str] = ()) -> list[dict[str, Any]]:
    """What this person can do to this thing as it stands now. `asked`: what waits for a yes already."""
    out = []
    for a in kind.actions:
        if a.key in asked or not _starts_here(kind, a, r.values):
            continue
        other = _added(look.shape, a)
        out.append(
            {
                "key": a.key,
                "title": a.title,
                "what": a.what,
                "yes": a.yes,
                "asks": _sets(kind, a.sets),
                "adds": {
                    "kind": other.key,
                    "one": other.title,
                    "name_label": other.name_label,
                    "asks": _sets(other, a.adds.sets),
                }
                if other is not None and a.adds is not None
                else None,
            }
        )
    return out


async def _given(
    session: AsyncSession, business_id: uuid.UUID, kind: Kind, sets: Sequence[Set_], given: Mapping[str, Any]
) -> dict[str, Any]:
    """The answers to what an action asks for: all of them, and nothing else."""
    asked = {s.detail for s in sets if s.how == "ask"}
    if set(given) - asked:
        raise ValidationFailed("This action doesn't ask for that.")
    out = await records.checked(session, business_id, kind.details, given)
    for key in asked:
        d = kind.detail(key)
        if d is not None and out.get(key) is None:
            raise ValidationFailed(f"“{d.title}” has to be filled in.")
    return out


async def _values(
    session: AsyncSession, business_id: uuid.UUID, sets: Sequence[Set_], given: Mapping[str, Any], by: uuid.UUID | None
) -> dict[str, Any]:
    from projectx.spine.tenancy.models import Business

    out: dict[str, Any] = {}
    for s in sets:
        if s.how == "value":
            out[s.detail] = s.value
        elif s.how == "ask":
            out[s.detail] = given.get(s.detail)
        elif s.how == "today":
            business = await session.get(Business, business_id)
            out[s.detail] = today_in(business.timezone if business is not None else "UTC").isoformat()
        elif s.how == "now":
            out[s.detail] = utcnow().isoformat(timespec="seconds").replace("+00:00", "Z")
        elif s.how == "me":
            out[s.detail] = str(by) if by else None
        else:
            out[s.detail] = None
    return out


async def perform(
    session: AsyncSession,
    business_id: uuid.UUID,
    shape: Shape,
    r: MapRecord,
    kind: Kind,
    a: Action,
    given: Mapping[str, Any],
    new: Mapping[str, Any] | None,
    by: uuid.UUID | None,
) -> dict[str, Any]:
    """Do it. Returns what is needed to put it back."""
    if not _starts_here(kind, a, r.values):
        raise ValidationFailed(f"“{r.name}” no longer stands where “{a.title}” starts.")
    act = f"action:{a.key}"
    values = await _values(session, business_id, a.sets, given, by)
    before = {k: r.values.get(k) for k in values}
    if values:
        await records.alter(session, r, kind, values, by, act=act)
    added = None
    other = _added(shape, a)
    if a.adds is not None and other is not None:
        new = new or {}
        filled = await _values(session, business_id, a.adds.sets, new.get("values") or {}, by)
        made = await records.add(session, business_id, other, new.get("name"), filled, by, act=act)
        session.add(MapLink(business_id=business_id, link=a.adds.link, from_id=made.id, to_kind=r.kind, to_id=r.id))
        await session.flush()
        added = str(made.id)
    return {"record": str(r.id), "before": before, "added": added}


async def ask(
    look: Look, record_id: uuid.UUID, key: str, given: Mapping[str, Any], new: Mapping[str, Any] | None
) -> dict[str, Any]:
    """A person (or a program for them) does an own action: it is done now, or it waits for a yes."""
    r, kind = await records.get(look, record_id, lock=True)
    a = next((x for x in kind.actions if x.key == key), None)
    if a is None:
        raise NotFound("There is no such action here, or it isn't yours to do.")
    if not _starts_here(kind, a, r.values):
        raise ValidationFailed(f"“{a.title}” can't be done while it stands where it does now.")
    answers = await _given(look.session, look.business_id, kind, a.sets, given)
    other = _added(look.shape, a)
    fresh: dict[str, Any] | None = None
    if other is not None and a.adds is not None:
        new = new or {}
        fresh = {
            "name": records._name(other, new.get("name")),
            "values": await _given(look.session, look.business_id, other, a.adds.sets, new.get("values") or {}),
        }
    if a.key in {key for _, _, key in await records.waiting(look, r)}:
        raise Conflict(f"“{a.title}” has been asked for already, and waits for a yes.")
    if not a.yes:
        done = await perform(look.session, look.business_id, look.shape, r, kind, a, answers, fresh, look.user_id)
        return {"status": "done", "decision_id": None, "added": done["added"]}
    private = kind.private or any((d := kind.detail(s.detail)) is not None and d.private for s in a.sets)
    outcome = await decisions.propose(
        look.session,
        look.business_id,
        decisions.Proposal(
            action_type=ACT_PRIVATE if private else ACT,
            title=f"{a.title}: {kind.title.lower() if private else r.name}",
            summary="\n".join(await _told(look, r, kind, a, answers, other, fresh)),
            why_now=a.what or None,
            if_no="Nothing changes.",
            payload={
                "record": str(r.id),
                "kind": kind.key,
                "action": a.key,
                "given": answers,
                "new": fresh,
                "by": str(look.user_id) if look.user_id else None,
            },
            subject=(kind.key, r.id),
            requested_by=f"user:{look.user_id}" if look.user_id else "agent",
        ),
    )
    if outcome.decision_id is None:
        raise ValidationFailed("Your rules don't allow this, so nothing was done.")
    return {"status": "waiting", "decision_id": str(outcome.decision_id), "added": None}


async def _told(
    look: Look, r: MapRecord, kind: Kind, a: Action, answers: Mapping[str, Any], other: Kind | None, fresh: Any
) -> list[str]:
    """What a yes will do, line by line."""
    values = await _values(look.session, look.business_id, a.sets, answers, look.user_id)
    people = await _people(look.session, [v for k, v in values.items() if (d := kind.detail(k)) and d.type == "member"])
    lines = []
    for key, value in values.items():
        d = kind.detail(key)
        if d is None:
            continue
        was = r.values.get(key)
        before = f" (now {said(d, was, people)})" if was is not None and was != value else ""
        lines.append(f"{d.title}: {said(d, value, people)}{before}")
    if other is not None and fresh is not None:
        lines.append(f"Adds “{fresh['name']}” ({other.title})")
    return lines


async def _people(session: AsyncSession, ids: Sequence[Any]) -> dict[str, str]:
    wanted = [uuid.UUID(str(i)) for i in ids if i]
    if not wanted:
        return {}
    rows = await session.execute(select(User.id, User.name).where(User.id.in_(wanted)))
    return {str(i): n for i, n in rows.tuples()}


async def _do(ctx: ExecutionContext) -> ExecutionResult:
    p = ctx.payload
    if not p.get("record"):
        raise PermanentFailure("What this was about has been erased.")
    async with ctx.services.db.tenant(ctx.business_id) as session:
        _, shape = await current(session, ctx.business_id)
        r = await session.scalar(
            select(MapRecord)
            .where(MapRecord.business_id == ctx.business_id, MapRecord.id == uuid.UUID(p["record"]))
            .with_for_update()
        )
        kind = shape.kind(p["kind"])
        a = next((x for x in kind.actions if x.key == p["action"] and not x.hidden), None) if kind else None
        if r is None or r.removed_at is not None or kind is None or kind.hidden or a is None:
            raise PermanentFailure("This thing or this action isn't on the map any more, so nothing was done.")
        by = uuid.UUID(p["by"]) if p.get("by") else None
        try:
            undo = await perform(session, ctx.business_id, shape, r, kind, a, p.get("given") or {}, p.get("new"), by)
        except ValidationFailed as exc:
            raise PermanentFailure(exc.detail) from exc
    return ExecutionResult(data={"record": p["record"], "added": undo["added"]}, undo_payload=undo)


async def _undo(ctx: ExecutionContext) -> dict[str, Any]:
    p = ctx.undo_payload or {}
    if not p.get("record"):
        raise PermanentFailure("What this was about has been erased.")
    async with ctx.services.db.tenant(ctx.business_id) as session:
        _, shape = await current(session, ctx.business_id)
        r = await session.get(MapRecord, uuid.UUID(p["record"]), with_for_update=True)
        kind = shape.kind(r.kind) if r is not None else None
        if r is not None and kind is not None and p.get("before"):
            loose = kind.model_copy(
                update={"details": [d.model_copy(update={"required": False, "unique": False}) for d in kind.details]}
            )
            await records.alter(session, r, loose, p["before"], None, act="put_back")
        if p.get("added"):
            made = await session.get(MapRecord, uuid.UUID(p["added"]))
            if made is not None:
                made.removed_at = utcnow()
    return {"put_back": True}


for _key in (ACT, ACT_PRIVATE):
    executor(_key)(_do)
    undoer(_key)(_undo)
