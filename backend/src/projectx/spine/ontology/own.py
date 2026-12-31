"""The business's own part of the map (`spine/map`) for programs: its own things as types, own details as properties,
own links, and adding, changing and taking away as actions beside the own ones.

It is made for each asking, from the map as that person sees it, and never kept: two businesses each have their own
`Case`. A value is read out of the record's values as the type its detail has, so filters, sorting, grouping and adding
up work on own details as on any other.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from sqlalchemy import ColumnElement, and_, exists, literal, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from projectx.api.deps import BusinessContext
from projectx.spine.map import acts, records
from projectx.spine.map.models import MapExtra, MapLink, MapRecord
from projectx.spine.map.records import Look
from projectx.spine.map.shape import OWN, Detail, Kind, Set_, Shape, out_name, type_name
from projectx.spine.map.values import expression
from projectx.spine.ontology.names import camel, pascal
from projectx.spine.ontology.schema import Kept, Link, Property, Sight, Type
from projectx.spine.twin.objects import ObjectType

PATH = "projectx.spine.map.models:MapRecord"
TABLE = "map_records"

_KIND = {
    "text": "string", "long_text": "string", "number": "double", "date": "date", "datetime": "timestamp",
    "yes_no": "boolean", "choice": "string", "email": "string", "phone": "string", "link": "string",
    "member": "string",
}  # fmt: skip
_BASE = (
    Property("id", "id", "string", "Id", "The id of this object. It never changes.", uuid=True),
    Property("createdAt", "created_at", "timestamp", "Created at"),
    Property("updatedAt", "updated_at", "timestamp", "Updated at"),
)


# ---------------------------------------------------------------- types


def _about(d: Detail) -> str | None:
    if d.type == "choice":
        offered = ", ".join(f"{c.key} ({c.title})" for c in d.choices if not c.hidden)
        return f"{d.hint} One of: {offered}.".strip()
    if d.type == "member":
        return f"{d.hint} The id of someone on the team.".strip()
    return d.hint or None


def _properties(kind: str, details: Iterable[Detail], taken: Iterable[str]) -> dict[str, Property]:
    held = set(taken)
    out: dict[str, Property] = {}

    def add(name: str, kind_: str, d: Detail, about: str | None, part: str | None = None) -> None:
        # A name one of our own releases has taken since: the business's says it is its own.
        said = name if name not in held else f"own{pascal(name)}"
        held.add(said)
        out[said] = Property(said, "", kind_, d.title, about, own=Kept(d.key, d.type, kind, part))

    for d in details:
        if d.type == "money":
            about = "An amount in the currency's smallest unit (cents, paise), in the currency named beside it."
            add(f"{d.key}Minor", "long", d, about, "minor")
            add(f"{d.key}Currency", "string", d, f"The currency of “{d.title}”, like USD.", "currency")
        else:
            add(d.key, _KIND[d.type], d, _about(d))
    return out


def _type(k: Kind, name: str) -> Type:
    properties = {p.name: p for p in (*_BASE, Property("name", "name", "string", k.name_label))}
    return Type(
        name=name,
        kind=ObjectType(k.key, k.title, k.department, (PATH,), k.what or f"{k.title}: one of this business's own."),
        path=PATH,
        table=TABLE,
        title=k.title,
        many=k.many,
        about=k.what or f"One of this business's own: {k.title.lower()}.",
        key="id",
        primary="id",
        title_property="name",
        properties=properties | _properties(k.key, k.details, properties),
    )


def added(seen: dict[str, Type], own: Shape) -> dict[str, Type]:
    """The built-in types this person sees, with the business's own added to them. The built-in ones aren't touched."""
    if own.empty:
        return seen
    out = dict(seen)
    name_of = {t.kind.kind: t.name for t in seen.values() if len(t.kind.models) == 1}
    for k in own.kinds:
        name = type_name(k.key)
        if name not in out:
            out[name] = _type(k, name)
            name_of[k.key] = name
    for e in own.extras:
        if e.kind in name_of:
            t = out[name_of[e.kind]]
            out[t.name] = replace(t, properties={**t.properties, **_properties(e.kind, e.details, t.properties)})
    decision = next((t for t in seen.values() if t.table == "decisions"), None)
    links: dict[str, dict[str, Link]] = {t.name: dict(t.links) for t in out.values()}
    for k in own.kinds:
        if decision is not None and k.key in name_of:
            title = "What was asked about it, and the answers"
            links[name_of[k.key]]["decisions"] = Link("decisions", decision.name, True, "id", "subject_id", title)
    for x in own.links:
        of, to = name_of.get(x.of), name_of.get(x.to)
        if of is None or to is None:
            continue
        for on, name, other, many, title, back in (
            (of, out_name(x), to, x.many, x.title, False),
            (to, x.back_key, of, True, x.back, True),
        ):
            said = name if name not in links[on] else f"own{pascal(name)}"
            links[on][said] = Link(said, other, many, "id", "id", title, through=x.key, back=back)
    return {n: replace(t, links=links[n]) for n, t in sorted(out.items())}


# ---------------------------------------------------------------- in a question to the database


def is_own(t: Type) -> bool:
    return t.table == TABLE


def scope(sight: Sight, t: Type, row: Any) -> ColumnElement[bool]:
    return and_(row.business_id == sight.business_id, row.kind == t.kind.kind, row.removed_at.is_(None))


def cell(row: Any, p: Property) -> ColumnElement[Any]:
    """An own detail of a row, as the type it is."""
    assert p.own is not None
    k = p.own
    if k.kind.startswith(OWN):
        found: ColumnElement[Any] = expression(row.values, row.kind == k.kind, k.type, k.key, k.part)
        return found
    e = aliased(MapExtra)
    return (
        select(expression(e.values, true(), k.type, k.key, k.part))
        .where(e.business_id == row.business_id, e.kind == k.kind, e.thing_id == row.id)
        .correlate(row)
        .scalar_subquery()
    )


def joined(link: Link, before: Any, row: Any) -> ColumnElement[bool]:
    """Whether an own link leads from `before` to `row`."""
    x = aliased(MapLink)
    start, end = (row, before) if link.back else (before, row)
    return exists(
        select(literal(1))
        .where(x.business_id == start.business_id, x.link == link.through, x.from_id == start.id, x.to_id == end.id)
        .correlate(before, row)
    )


async def values_on(session: AsyncSession, sight: Sight, t: Type, rows: Iterable[Any]) -> dict[uuid.UUID, Any]:
    """The own details of these built-in things, by their id. Nothing is asked when the type has none."""
    kinds = {p.own.kind for p in t.properties.values() if p.own is not None}
    ids = [r.id for r in rows] if kinds and not is_own(t) else []
    if not ids:
        return {}
    found = await session.execute(
        select(MapExtra.thing_id, MapExtra.values).where(
            MapExtra.business_id == sight.business_id, MapExtra.kind.in_(kinds), MapExtra.thing_id.in_(ids)
        )
    )
    return dict(found.tuples().all())


def held(row: Any, p: Property, on: Mapping[uuid.UUID, Any]) -> Any:
    """The value of a property of a row that was read."""
    if p.own is None:
        return getattr(row, p.column)
    values = row.values if isinstance(row, MapRecord) else on.get(row.id) or {}
    value = values.get(p.own.key)
    return value[p.own.part] if p.own.part and value is not None else value


# ---------------------------------------------------------------- actions


@dataclass(frozen=True)
class Made:
    """What an action on an own thing led to: done to this one, or waiting on this card."""

    record_id: uuid.UUID
    decision_id: str | None = None


Do = Callable[[BusinessContext, dict[str, Any]], Awaitable[Made]]


def _look(ctx: BusinessContext, sight: Sight) -> Look:
    return Look(ctx.session, ctx.business_id, ctx.user.id, sight.role, sight.areas, sight.own)


def _values(details: Iterable[Detail], given: Mapping[str, Any], *, name: Callable[[str], str] = str) -> dict[str, Any]:
    """The inputs of an action as the map takes them: an amount is one value again. Only those given."""
    out: dict[str, Any] = {}
    emptied = given.get(EMPTIED) or set()
    for d in details:
        if d.type == "money":
            minor, currency = given.get(name(f"{d.key}Minor")), given.get(name(f"{d.key}Currency"))
            if minor is not None or currency is not None:
                out[d.key] = {"minor": minor, "currency": currency}
            elif name(f"{d.key}Minor") in emptied:
                out[d.key] = None
        elif given.get(name(d.key)) is not None:
            out[d.key] = given[name(d.key)]
        elif name(d.key) in emptied:
            out[d.key] = None
    return out


EMPTIED = "__emptied"  # the inputs given as null: a detail to empty, where leaving it out leaves it as it is


def asks(sight: Sight) -> list[Any]:
    """Add, change and take away for each own kind, and its own actions."""
    out: list[Any] = []
    for t in sight.types.values():
        k = sight.own.kind(t.kind.kind) if is_own(t) else None
        if k is not None:
            out += _of_kind(sight, k, t)
    return out


def _inputs(details: Iterable[Detail], *, required: bool | None = None, name: Callable[[str], str] = str) -> list[Any]:
    from projectx.spine.ontology.asks import MONEY, Input

    out = []
    for d in details:
        needed = d.required if required is None else required
        if d.type == "money":
            out.append(Input(name(f"{d.key}Minor"), "long", d.title, MONEY, required=needed))
            out.append(Input(name(f"{d.key}Currency"), "string", f"{d.title}: currency", "Like USD.", required=needed))
        else:
            out.append(Input(name(d.key), _KIND[d.type], d.title, _about(d) or "", required=needed))
    return out


def _of_kind(sight: Sight, k: Kind, t: Type) -> list[Any]:
    from projectx.spine.ontology.asks import Ask, Input

    me = camel(t.name)
    this = Input(me, "object", k.title, of=t.name)
    leads = [
        (x, Input(link.name, "objects" if x.many else "object", x.title, of=link.to, required=x.required))
        for link in t.links.values()
        if link.through and not link.back and (x := sight.own.link(link.through)) is not None
    ]
    clash = {me, "name"} | {i.name for _, i in leads}

    def named(key: str) -> str:
        return key if key not in clash else f"{key}Detail"

    def links(given: dict[str, Any]) -> dict[str, Any]:
        found: dict[str, Any] = {}
        for x, i in leads:
            value = given.get(i.name)
            if value is not None:
                found[x.key] = [str(v.id) for v in value] if x.many else str(value.id)
            elif i.name in (given.get(EMPTIED) or set()):
                found[x.key] = None
        return found

    async def create(ctx: BusinessContext, given: dict[str, Any]) -> Made:
        r = await records.create(
            _look(ctx, sight), k.key, given["name"], _values(k.details, given, name=named), links(given)
        )
        return Made(r.id)

    async def change(ctx: BusinessContext, given: dict[str, Any]) -> Made:
        values = _values(k.details, given, name=named)
        r = await records.change(_look(ctx, sight), given[me].id, given["name"], values, links(given))
        return Made(r.id)

    async def remove(ctx: BusinessContext, given: dict[str, Any]) -> Made:
        await records.remove(_look(ctx, sight), given[me].id)
        return Made(given[me].id)

    one = k.title.lower()
    out = [
        Ask(f"create{t.name}", records.EVENT, f"Add: {one}", f"Add a {one}. It is done at once.",
            (Input("name", "string", k.name_label), *_inputs(k.details, name=named), *(i for _, i in leads)),
            create, does=("createObject", t.name)),
        Ask(f"change{t.name}", records.EVENT, f"Change: {one}",
            "Change what is given and leave the rest. Give null to empty a detail. It is done at once.",
            (this, Input("name", "string", k.name_label, required=False),
             *_inputs(k.details, required=False, name=named), *(replace(i, required=False) for _, i in leads)),
            change, does=("modifyObject", t.name)),
        Ask(f"remove{t.name}", records.EVENT, f"Take away: {one}",
            "Out of sight at once. A person can put it back for 30 days.", (this,), remove,
            does=("deleteObject", t.name)),
    ]  # fmt: skip
    return out + [_own(sight, k, t, a, this) for a in k.actions]


def _asked(kind: Kind, sets: Iterable[Set_]) -> list[Detail]:
    return [d for s in sets if s.how == "ask" and (d := kind.detail(s.detail)) is not None]


def _own(sight: Sight, k: Kind, t: Type, a: Any, this: Any) -> Any:
    from projectx.spine.ontology.asks import Ask, Input

    asked = _asked(k, a.sets)
    link = sight.own.link(a.adds.link) if a.adds is not None else None
    other = sight.own.kind(link.of) if link is not None else None
    fresh = _asked(other, a.adds.sets) if other is not None else []
    inputs = [this, *_inputs(asked, required=True)]

    def new(key: str) -> str:  # what is asked about the thing it adds
        return f"new{key[:1].upper()}{key[1:]}"

    if other is not None:
        inputs.append(Input("newName", "string", f"{other.title}: {other.name_label.lower()}"))
        inputs += _inputs(fresh, required=True, name=new)

    async def do(ctx: BusinessContext, given: dict[str, Any]) -> Made:
        made = None
        if other is not None:
            made = {"name": given["newName"], "values": _values(fresh, given, name=new)}
        record_id = given[this.name].id
        out = await acts.ask(_look(ctx, sight), record_id, a.key, _values(asked, given), made)
        return Made(record_id, out["decision_id"])

    about = a.what or f"{a.title}, on one {k.title.lower()}."
    if not a.yes:
        about += " It is done at once."
    return Ask(
        f"{camel(t.name)}{a.key[:1].upper()}{a.key[1:]}",
        acts.ACT,
        a.title,
        about,
        tuple(inputs),
        do,
        does=("modifyObject", t.name),
    )
