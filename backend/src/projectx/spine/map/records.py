"""The things themselves: adding, changing, taking away and finding a business's own records, linking them, and own
details on built-in things.

Everything here is given a `Look`: one person, and the map as that person sees it. A kind, a detail or a link that isn't
in it reads as one that doesn't exist, whatever the address or the document asks for.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Text, cast, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, QuotaExceeded, ValidationFailed
from projectx.kernel.pagination import decode_cursor, encode_cursor
from projectx.kernel.time import utcnow
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.map import shape as shapes
from projectx.spine.map.models import MapExtra, MapLink, MapRecord
from projectx.spine.map.shape import OWN, Detail, Kind, Link, Shape
from projectx.spine.map.values import clean
from projectx.spine.map.versions import current
from projectx.spine.tenancy.service import role_at_least

MOST_RECORDS = 50_000  # for one business; a plain sentence says so when it is reached
MOST_LINKED = 200  # things one record can point at with one link
SHOWN = 10  # of what points at a thing, the newest; `more` says there are others
ON_BOARD = 50  # cards in one column


class RecordChanged(EventData):
    kind: str
    act: str  # added, changed, removed, restored, action:<name>, details


EVENT = "spine.map.record"
register_event(EVENT, "One of the business's own things was added, changed or taken away", RecordChanged)


@dataclass(frozen=True)
class Look:
    """One person, and the map as they see it."""

    session: AsyncSession
    business_id: uuid.UUID
    user_id: uuid.UUID | None
    role: str
    areas: tuple[str, ...]
    shape: Shape
    version: int = 0

    def kind(self, key: str) -> Kind:
        found = self.shape.kind(key)
        if found is None:
            raise NotFound("There is no such kind of thing on this map.")
        return found

    @property
    def may_change(self) -> bool:
        return role_at_least(self.role, "editor")


async def look(
    session: AsyncSession, business_id: uuid.UUID, user_id: uuid.UUID | None, role: str, areas: Collection[str] | None
) -> Look:
    number, whole = await current(session, business_id)
    some = tuple(areas or ())
    return Look(session, business_id, user_id, role, some, shapes.seen_by(whole, role, some), number)


# ---------------------------------------------------------------- the names of things a record points at


async def names_of(look: Look, kind: str, ids: Collection[uuid.UUID], *, strict: bool = False) -> dict[uuid.UUID, str]:
    """What these things are called, those that are there and that this person may see. `strict`: a client only counts
    as one while they are one (`browse._of_kind`), as when somebody picks them."""
    if not ids:
        return {}
    if kind.startswith(OWN):
        if look.shape.kind(kind) is None:
            return {}
        rows = await look.session.execute(
            select(MapRecord.id, MapRecord.name).where(
                MapRecord.business_id == look.business_id,
                MapRecord.kind == kind,
                MapRecord.id.in_(ids),
                MapRecord.removed_at.is_(None),
            )
        )
        return dict(rows.tuples().all())
    from projectx.spine.twin import browse, objects
    from projectx.spine.twin import rows as twin_rows
    from projectx.spine.twin.object_view import label

    t = shapes.built_in().get(kind)
    if t is None or not shapes.sees_built_in(kind, look.role, look.areas):
        return {}
    model = objects.model(t.path)
    stmt = select(model).where(
        objects.key_columns(t.path)[0].in_(ids),
        twin_rows.allowed(t.table, model, look.business_id, look.role, look.areas),
    )
    found = await look.session.scalars(browse._of_kind(stmt, t.kind) if strict else stmt)
    return {row.id: label(t.kind, row) for row in found}


async def find(look: Look, kind: str, q: str, limit: int = 20) -> list[dict[str, str]]:
    """Things of one kind by name, to pick one to link to."""
    if kind.startswith(OWN):
        look.kind(kind)
        stmt = select(MapRecord.id, MapRecord.name).where(*_of(look, kind))
        if q.strip():
            stmt = stmt.where(MapRecord.name.icontains(q.strip(), autoescape=True))
        rows = await look.session.execute(stmt.order_by(MapRecord.id.desc()).limit(limit))
        return [{"id": str(i), "name": n} for i, n in rows.tuples()]
    if not shapes.sees_built_in(kind, look.role, look.areas):
        raise NotFound("There is no such kind of thing on this map.")
    from projectx.spine.twin import browse

    found = await browse.listing(
        look.session, look.business_id, kind, q=q or None, cursor=None, limit=limit, role=look.role
    )
    return [{"id": x["id"], "name": x["name"]} for x in found["items"]]


# ---------------------------------------------------------------- what a person gave


def _of(look: Look, kind: str) -> list[Any]:
    return [MapRecord.business_id == look.business_id, MapRecord.kind == kind, MapRecord.removed_at.is_(None)]


def _name(kind: Kind, given: Any) -> str:
    name = given.strip() if isinstance(given, str) else ""
    if not name:
        raise ValidationFailed(f"“{kind.name_label}” has to be filled in.")
    if len(name) > 300 or "\x00" in name:
        raise ValidationFailed(f"“{kind.name_label}” is too long: 300 characters at most.")
    return name


async def checked(
    session: AsyncSession, business_id: uuid.UUID, details: Sequence[Detail], given: Mapping[str, Any]
) -> dict[str, Any]:
    """The values given, each as it is kept (None: emptied). Only details this person has may be named."""
    by_key = {d.key: d for d in details}
    for key in given:
        if key not in by_key:
            raise ValidationFailed(f"There is no detail called “{key}” here.")
    out = {key: clean(by_key[key], value) for key, value in given.items()}
    people = {v for key, v in out.items() if v is not None and by_key[key].type == "member"}
    if people:
        from projectx.spine.tenancy.models import Membership

        known = await session.scalars(
            select(Membership.user_id).where(
                Membership.business_id == business_id, Membership.user_id.in_([uuid.UUID(p) for p in people])
            )
        )
        if people - {str(k) for k in known}:
            raise ValidationFailed("That person isn't on the team.")
    return out


def _whole(details: Sequence[Detail], values: Mapping[str, Any]) -> None:
    for d in details:
        if d.required and values.get(d.key) is None:
            raise ValidationFailed(f"“{d.title}” has to be filled in.")


async def _only_one(
    session: AsyncSession,
    business_id: uuid.UUID,
    kind: str,
    details: Sequence[Detail],
    values: Mapping[str, Any],
    me: uuid.UUID,
) -> None:
    """A detail that has to be different for each one. Held for the length of the change, so two people adding the same
    number at the same moment can't both succeed."""
    for d in details:
        if not d.unique or values.get(d.key) is None:
            continue
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"map:{business_id}:{kind}:{d.key}"}
        )
        if kind.startswith(OWN):
            there = select(MapRecord.id).where(
                MapRecord.business_id == business_id,
                MapRecord.kind == kind,
                MapRecord.removed_at.is_(None),
                MapRecord.id != me,
                MapRecord.values.contains({d.key: values[d.key]}),
            )
        else:
            there = select(MapExtra.id).where(
                MapExtra.business_id == business_id,
                MapExtra.kind == kind,
                MapExtra.thing_id != me,
                MapExtra.values.contains({d.key: values[d.key]}),
            )
        if await session.scalar(there.limit(1)) is not None:
            raise ValidationFailed(f"Another one already has this “{d.title}”. It has to be different for each.")


async def _record(session: AsyncSession, r: MapRecord, act: str, user_id: uuid.UUID | None) -> None:
    await append(
        session,
        business_id=r.business_id,
        type="spine.map.record",
        actor=Actor.user(user_id) if user_id else Actor.system("map"),
        subject=(r.kind, r.id),
        data={"kind": r.kind, "act": act},
    )


# ---------------------------------------------------------------- adding and changing


async def add(
    session: AsyncSession,
    business_id: uuid.UUID,
    kind: Kind,
    name: Any,
    values: Mapping[str, Any],
    user_id: uuid.UUID | None,
    *,
    act: str = "added",
) -> MapRecord:
    """`values`: already checked. Used by the page, by a program and by an own action that adds something."""
    n = await session.scalar(select(func.count()).select_from(MapRecord).where(MapRecord.business_id == business_id))
    if int(n or 0) >= MOST_RECORDS:
        raise QuotaExceeded(
            f"This business keeps {MOST_RECORDS:,} things of its own, which is the most. Ask us if you need more."
        )
    kept = {k: v for k, v in values.items() if v is not None}
    _whole(kind.details, kept)
    r = MapRecord(
        id=_new_id(), business_id=business_id, kind=kind.key, name=_name(kind, name), values=kept,
        created_by=user_id, updated_by=user_id,
    )  # fmt: skip
    await _only_one(session, business_id, kind.key, kind.details, kept, r.id)
    session.add(r)
    await session.flush()
    await _record(session, r, act, user_id)
    return r


def _new_id() -> uuid.UUID:
    from projectx.kernel.ids import uuid7

    return uuid7()


async def alter(
    session: AsyncSession,
    r: MapRecord,
    kind: Kind,
    values: Mapping[str, Any],
    user_id: uuid.UUID | None,
    *,
    name: Any = None,
    act: str = "changed",
) -> None:
    """Change some of a record's details. `values`: already checked; None empties one. What isn't named stays."""
    after = {**r.values, **values}
    kept = {k: v for k, v in after.items() if v is not None}
    _whole([d for d in kind.details if d.key in values], kept)
    await _only_one(session, r.business_id, r.kind, [d for d in kind.details if d.key in values], kept, r.id)
    if name is not None:
        r.name = _name(kind, name)
    r.values, r.updated_by = kept, user_id
    await session.flush()
    await _record(session, r, act, user_id)


async def create(
    look: Look, kind_key: str, name: Any, values: Mapping[str, Any], links: Mapping[str, Any]
) -> MapRecord:
    kind = look.kind(kind_key)
    r = await add(
        look.session,
        look.business_id,
        kind,
        name,
        await checked(look.session, look.business_id, kind.details, values),
        look.user_id,
    )
    await _set_links(look, r, links, new=True)
    return r


async def get(look: Look, record_id: uuid.UUID, *, removed: bool = False, lock: bool = False) -> tuple[MapRecord, Kind]:
    stmt = select(MapRecord).where(MapRecord.business_id == look.business_id, MapRecord.id == record_id)
    r = await look.session.scalar(stmt.with_for_update() if lock else stmt)
    kind = look.shape.kind(r.kind) if r is not None else None
    if r is None or kind is None or (r.removed_at is not None) != removed:
        raise NotFound("This isn't here. It may have been taken away.")
    return r, kind


async def change(
    look: Look, record_id: uuid.UUID, name: Any, values: Mapping[str, Any], links: Mapping[str, Any]
) -> MapRecord:
    r, kind = await get(look, record_id, lock=True)
    given = await checked(look.session, look.business_id, kind.details, values)
    await alter(look.session, r, kind, given, look.user_id, name=name)
    await _set_links(look, r, links, new=False)
    return r


async def remove(look: Look, record_id: uuid.UUID) -> None:
    """Out of sight at once, and for good after 30 days. Until then it can be put back."""
    r, _ = await get(look, record_id, lock=True)
    r.removed_at, r.updated_by = utcnow(), look.user_id
    await look.session.flush()
    await _record(look.session, r, "removed", look.user_id)


async def restore(look: Look, record_id: uuid.UUID) -> MapRecord:
    r, kind = await get(look, record_id, removed=True, lock=True)
    await _only_one(look.session, look.business_id, r.kind, kind.details, r.values, r.id)
    r.removed_at, r.updated_by = None, look.user_id
    await look.session.flush()
    await _record(look.session, r, "restored", look.user_id)
    return r


# ---------------------------------------------------------------- links


def _ids(x: Link, given: Any) -> list[uuid.UUID]:
    several = given if isinstance(given, list) else [] if given in (None, "") else [given]
    try:
        out = list(dict.fromkeys(uuid.UUID(str(v)) for v in several))
    except ValueError:
        raise ValidationFailed(f"“{x.title}” leads to something that isn't there.") from None
    if len(out) > 1 and not x.many:
        raise ValidationFailed(f"“{x.title}” can be only one.")
    if len(out) > MOST_LINKED:
        raise ValidationFailed(f"“{x.title}” can be {MOST_LINKED} at most.")
    return out


async def _set_links(look: Look, r: MapRecord, given: Mapping[str, Any], *, new: bool) -> None:
    mine = {x.key: x for x in look.shape.out_of(r.kind)}
    for key in given:
        if key not in mine:
            raise ValidationFailed("There is no such link here.")
    for x in mine.values():
        if x.key in given:
            await point(look, r, x, _ids(x, given[x.key]))
        if x.required and (new or x.key in given):
            held = await look.session.scalar(select(MapLink.id).where(MapLink.from_id == r.id, MapLink.link == x.key))
            if held is None:
                raise ValidationFailed(f"“{x.title}” has to be filled in.")


async def point(look: Look, r: MapRecord, x: Link, ids: Sequence[uuid.UUID]) -> None:
    """Make a record's link lead to exactly these things."""
    held = set(await look.session.scalars(select(MapLink.to_id).where(MapLink.from_id == r.id, MapLink.link == x.key)))
    fresh = [i for i in ids if i not in held]
    known = await names_of(look, x.to, fresh, strict=True)
    if len(known) != len(fresh):
        raise ValidationFailed(f"“{x.title}” leads to something that isn't there.")
    if x.to == r.kind and r.id in ids:
        raise ValidationFailed(f"“{x.title}” can't lead to the thing itself.")
    gone = held - set(ids)
    if gone:
        await look.session.execute(
            delete(MapLink).where(MapLink.from_id == r.id, MapLink.link == x.key, MapLink.to_id.in_(gone))
        )
    person = x.to in ("client", "person")
    for i in fresh:
        await look.session.execute(
            insert(MapLink)
            .values(
                business_id=look.business_id, link=x.key, from_id=r.id, to_kind=x.to, to_id=i,
                contact_id=i if person else None,
            )
            .on_conflict_do_nothing()
        )  # fmt: skip


async def _pointing(look: Look, kinds: Sequence[str], thing_id: uuid.UUID) -> list[dict[str, Any]]:
    """What points at a thing, one group for each link, newest first."""
    out = []
    for x in [x for k in kinds for x in look.shape.into(k)]:
        of = look.shape.kind(x.of)
        if of is None:
            continue
        where = (
            MapLink.business_id == look.business_id,
            MapLink.to_id == thing_id,
            MapLink.link == x.key,
            MapRecord.removed_at.is_(None),
        )
        stmt = select(MapRecord).join(MapLink, MapLink.from_id == MapRecord.id).where(*where)
        found = list(await look.session.scalars(stmt.order_by(MapRecord.id.desc()).limit(SHOWN + 1)))
        out.append(
            {
                "link": x.key,
                "title": x.back,
                "kind": of.key,
                "one": of.title,
                "items": [_row(of, r) for r in found[:SHOWN]],
                "more": len(found) > SHOWN,
                "may_add": look.may_change,
            }
        )
    return out


async def _leading(look: Look, r: MapRecord) -> list[dict[str, Any]]:
    """What a record points at, one group for each link, also the empty ones."""
    links = look.shape.out_of(r.kind)
    rows = await look.session.execute(
        select(MapLink.link, MapLink.to_id).where(MapLink.from_id == r.id).order_by(MapLink.id)
    )
    held: dict[str, list[uuid.UUID]] = {}
    for key, to_id in rows.tuples():
        held.setdefault(key, []).append(to_id)
    out = []
    for x in links:
        names = await names_of(look, x.to, held.get(x.key, []))
        out.append(
            {
                "link": x.key,
                "title": x.title,
                "kind": x.to,
                "many": x.many,
                "required": x.required,
                "items": [{"id": str(i), "name": names[i]} for i in held.get(x.key, []) if i in names],
            }
        )
    return out


# ---------------------------------------------------------------- reading


def shown(details: Iterable[Detail], values: Mapping[str, Any]) -> dict[str, Any]:
    """The values of the details this person sees, and no other."""
    return {d.key: values[d.key] for d in details if values.get(d.key) is not None}


def _row(kind: Kind, r: MapRecord) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "kind": r.kind,
        "name": r.name,
        "values": shown(kind.details, r.values),
        "at": r.created_at.isoformat() if r.created_at else utcnow().isoformat(),
    }


def _matches(kind: Kind, q: str) -> Any:
    """The words, in its name or in any detail this person sees that holds words."""
    told = [d.key for d in kind.details if d.type in ("text", "long_text", "email", "phone", "link", "number")]
    return or_(
        MapRecord.name.icontains(q, autoescape=True),
        *(cast(MapRecord.values[k].astext, Text).icontains(q, autoescape=True) for k in told),
    )


async def listing(
    look: Look,
    kind_key: str,
    *,
    q: str | None = None,
    stands: str | None = None,
    to: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """One kind, newest first. `stands`: only those at that point ("" for those nowhere yet); `to`: only those linked
    to one thing."""
    kind = look.kind(kind_key)
    where = _of(look, kind.key)
    if q and q.strip():
        where.append(_matches(kind, q.strip()))
    if stands is not None and kind.stands is not None:
        at = MapRecord.values[kind.stands.key].astext
        where.append(at == stands if stands else at.is_(None))
    if to is not None:
        links = [x.key for x in look.shape.out_of(kind.key)]
        where.append(MapRecord.id.in_(select(MapLink.from_id).where(MapLink.to_id == to, MapLink.link.in_(links))))
    total = await look.session.scalar(select(func.count()).select_from(MapRecord).where(*where))
    if cursor:
        where.append(MapRecord.id < decode_cursor(cursor)[1])
    rows = list(
        await look.session.scalars(select(MapRecord).where(*where).order_by(MapRecord.id.desc()).limit(limit + 1))
    )
    more, rows = len(rows) > limit, rows[:limit]
    return {
        "items": [_row(kind, r) for r in rows],
        "total": int(total or 0),
        "next_cursor": encode_cursor(utcnow(), rows[-1].id) if more else None,
    }


async def board(look: Look, kind_key: str) -> dict[str, Any]:
    """A column for each point a thing can stand at, with its newest cards and how many there are."""
    kind = look.kind(kind_key)
    if kind.stands is None:
        raise NotFound("This kind of thing has no board: it doesn't say where it stands.")
    at = MapRecord.values[kind.stands.key].astext
    rows = await look.session.execute(select(at, func.count()).where(*_of(look, kind.key)).group_by(at))
    counts = {k: int(n) for k, n in rows.tuples()}
    columns = [(c.key, c.title) for c in kind.stands.choices if not c.hidden or counts.get(c.key)]
    if counts.get(None):
        columns.insert(0, ("", "Not said yet"))
    out = []
    for key, title in columns:
        same = at == key if key else at.is_(None)
        found = await look.session.scalars(
            select(MapRecord).where(*_of(look, kind.key), same).order_by(MapRecord.updated_at.desc()).limit(ON_BOARD)
        )
        out.append(
            {
                "key": key,
                "title": title,
                "count": counts.get(key or None, 0),
                "items": [_row(kind, r) for r in found],
            }
        )
    return {"detail": kind.stands.key, "columns": out}


async def counts(look: Look) -> dict[str, int]:
    rows = await look.session.execute(
        select(MapRecord.kind, func.count())
        .where(MapRecord.business_id == look.business_id, MapRecord.removed_at.is_(None))
        .group_by(MapRecord.kind)
    )
    held = {k: int(n) for k, n in rows.tuples()}
    return {k.key: held.get(k.key, 0) for k in look.shape.kinds}


async def view(look: Look, record_id: uuid.UUID) -> dict[str, Any]:
    """One record, whole: what it says, what it leads to, what leads to it, and what can be done to it now."""
    from projectx.spine.map.acts import offered
    from projectx.spine.tenancy.areas import may_decide

    r, kind = await get(look, record_id)
    cards = await waiting(look, r)
    return {
        **_row(kind, r),
        "changed_at": r.updated_at.isoformat() if r.updated_at else None,
        "links": {"out": await _leading(look, r), "in": await _pointing(look, [r.kind], r.id)},
        "actions": offered(look, kind, r, asked={key for _, _, key in cards}) if look.may_change else [],
        "waiting": [str(i) for i, action, _ in cards if may_decide(list(look.areas), action, look.role)],
        "may_change": look.may_change,
    }


async def waiting(look: Look, r: MapRecord) -> list[tuple[uuid.UUID, str, str]]:
    """The cards about it that wait for a yes: each with its kind of action, and which own action it asks for."""
    from projectx.spine.decisions.models import Decision

    rows = await look.session.execute(
        select(Decision.id, Decision.action_type, Decision.payload).where(
            Decision.business_id == look.business_id, Decision.subject_id == r.id, Decision.status == "pending"
        )
    )
    return [(i, str(action), str((payload or {}).get("action") or "")) for i, action, payload in rows.tuples()]


async def gone(look: Look, kind_key: str) -> list[dict[str, Any]]:
    """What was taken away in the last 30 days and can be put back."""
    kind = look.kind(kind_key)
    rows = await look.session.scalars(
        select(MapRecord)
        .where(MapRecord.business_id == look.business_id, MapRecord.kind == kind.key, MapRecord.removed_at.is_not(None))
        .order_by(MapRecord.removed_at.desc())
        .limit(50)
    )
    return [{"id": str(r.id), "name": r.name, "at": r.removed_at.isoformat() if r.removed_at else None} for r in rows]


async def search(look: Look, q: str, limit: int = 8) -> list[dict[str, Any]]:
    """The words in any of the business's own things this person sees."""
    out: list[dict[str, Any]] = []
    for kind in look.shape.kinds:
        rows = await look.session.scalars(
            select(MapRecord).where(*_of(look, kind.key), _matches(kind, q)).order_by(MapRecord.id.desc()).limit(limit)
        )
        out += [{"id": str(r.id), "kind": r.kind, "one": kind.title, "name": r.name, "at": r.created_at} for r in rows]
    out.sort(key=lambda x: x["at"], reverse=True)
    return [{**x, "at": x["at"].isoformat()} for x in out[:limit]]


# ---------------------------------------------------------------- own details on built-in things

# A client and a person are the same row (`browse._of_kind`), so what is kept on either shows on both.
_SAME = {"client": ("client", "person"), "person": ("person", "client")}


async def _built_in_thing(look: Look, kind: str, thing_id: uuid.UUID) -> None:
    if not await names_of(look, kind, [thing_id]):
        raise NotFound("This isn't here, or it isn't yours to see.")


async def on(look: Look, kind: str, thing_id: uuid.UUID) -> dict[str, Any]:
    """What this business's own map adds to one built-in thing: its own details, and what is linked to it."""
    kinds = _SAME.get(kind, (kind,))
    adds = any(look.shape.details_of(k) or look.shape.into(k) for k in kinds)
    if not adds or kind.startswith(OWN):
        return {"details": [], "linked": [], "may_change": look.may_change}
    await _built_in_thing(look, kind, thing_id)
    rows = await look.session.scalars(
        select(MapExtra).where(
            MapExtra.business_id == look.business_id, MapExtra.thing_id == thing_id, MapExtra.kind.in_(kinds)
        )
    )
    held = {e.kind: e.values for e in rows}
    return {
        "details": [
            {"kind": k, "details": [d.model_dump(mode="json") for d in ds], "values": shown(ds, held.get(k, {}))}
            for k in kinds
            if (ds := look.shape.details_of(k))
        ],
        "linked": await _pointing(look, kinds, thing_id),
        "may_change": look.may_change,
    }


async def set_on(look: Look, kind: str, thing_id: uuid.UUID, values: Mapping[str, Any]) -> None:
    details = look.shape.details_of(kind)
    if kind.startswith(OWN) or not details:
        raise NotFound("Nothing of your own is kept on that kind of thing.")
    await _built_in_thing(look, kind, thing_id)
    given = await checked(look.session, look.business_id, details, values)
    await look.session.execute(
        insert(MapExtra)
        .values(
            business_id=look.business_id, kind=kind, thing_id=thing_id, values={},
            contact_id=thing_id if kind in _SAME else None,
        )
        .on_conflict_do_nothing()
    )  # fmt: skip
    e = await look.session.scalar(
        select(MapExtra)
        .where(MapExtra.business_id == look.business_id, MapExtra.kind == kind, MapExtra.thing_id == thing_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert e is not None
    kept = {k: v for k, v in {**e.values, **given}.items() if v is not None}
    touched = [d for d in details if d.key in given]
    _whole(touched, kept)
    await _only_one(look.session, look.business_id, kind, touched, kept, thing_id)
    e.values, e.updated_by = kept, look.user_id
    await look.session.flush()
    await append(
        look.session,
        business_id=look.business_id,
        type="spine.map.record",
        actor=Actor.user(look.user_id) if look.user_id else Actor.system("map"),
        subject=(kind, thing_id),
        data={"kind": kind, "act": "details"},
    )


# ---------------------------------------------------------------- a person who asks


async def about(session: AsyncSession, business_id: uuid.UUID, contact_id: uuid.UUID) -> list[dict[str, Any]]:
    """For the copy a person can ask for: the own records linked to them, and the own details kept on them. With every
    detail, whoever may see it: it is their data."""
    _, whole = await current(session, business_id)
    linked = select(MapLink.from_id).where(MapLink.business_id == business_id, MapLink.contact_id == contact_id)
    rows = await session.scalars(
        select(MapRecord).where(MapRecord.business_id == business_id, MapRecord.id.in_(linked))
    )
    extras = await session.scalars(
        select(MapExtra).where(MapExtra.business_id == business_id, MapExtra.contact_id == contact_id)
    )

    def said(kind: str, values: Mapping[str, Any]) -> dict[str, Any]:
        titles = {d.key: d.title for d in whole.details_of(kind)}
        return {titles.get(k, k): v for k, v in values.items()}

    return [
        *({"kind": shapes.title_of(whole, r.kind), "name": r.name, "details": said(r.kind, r.values)} for r in rows),
        *({"kind": "Your own details", "name": None, "details": said(e.kind, e.values)} for e in extras),
    ]


async def forget(session: AsyncSession, business_id: uuid.UUID, contact_id: uuid.UUID) -> None:
    """A person asked to be forgotten. Own details kept on them go. On the own records linked to them, the details about
    a person go, the name too where it is a person's name, and so do the cards that repeat it. The record itself, and
    what it says about the work, stays."""
    from projectx.spine.bench.models import HelpItem
    from projectx.spine.decisions.models import Decision
    from projectx.spine.notifications.models import Notification

    _, whole = await current(session, business_id)
    await session.execute(
        delete(MapExtra).where(MapExtra.business_id == business_id, MapExtra.contact_id == contact_id)
    )
    linked = select(MapLink.from_id).where(MapLink.business_id == business_id, MapLink.contact_id == contact_id)
    rows = list(
        await session.scalars(
            select(MapRecord).where(MapRecord.business_id == business_id, MapRecord.id.in_(linked)).with_for_update()
        )
    )
    for r in rows:
        kind = whole.kind(r.kind)
        about_them = {d.key for d in whole.details_of(r.kind) if d.personal}
        r.values = {k: v for k, v in r.values.items() if k not in about_them}
        if kind is None or kind.person:
            r.name = "[erased]"
    if rows:
        ids = [r.id for r in rows]
        cards = list(
            await session.scalars(
                select(Decision).where(Decision.business_id == business_id, Decision.subject_id.in_(ids))
            )
        )
        for card in cards:
            card.title, card.summary, card.payload = "[erased]", "", {}
            if card.undo_payload:
                card.undo_payload = {}
        items = await session.scalars(
            select(HelpItem).where(HelpItem.business_id == business_id, HelpItem.decision_id.in_([c.id for c in cards]))
        )
        for item in items:
            item.title, item.details = "[erased]", ""
        await session.execute(
            update(Notification)
            .where(Notification.business_id == business_id, Notification.subject_id.in_([*ids, *(c.id for c in cards)]))
            .values(title="[erased]", body="")
        )
    await session.flush()
