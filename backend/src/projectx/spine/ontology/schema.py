"""The types, properties and links a program sees, made from our own registry and cut down to one person.

`all_types()` is the whole map, the same for every business. `Sight` is what one person sees of it: their role, the
departments they are let into, and nothing about pay unless they are the owner or an admin. Every read starts from a
`Sight`, so what isn't in it can't be asked for in any way.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import cache, cached_property
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Uuid,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.orm import DeclarativeBase

from projectx.spine.map.shape import Shape
from projectx.spine.ontology.names import camel, pascal, plain, plural
from projectx.spine.tenancy import areas
from projectx.spine.tenancy.service import role_at_least
from projectx.spine.twin import objects
from projectx.spine.twin.object_view import LABELS

# The part of a table's name before the first "_" -> the first part of the address of its own screen, where the two
# differ. `areas.OF_ADDRESS` says which department that address belongs to.
_SCREEN = {
    "fin": "finance",
    "payments": "finance",
    "contacts": "gtm",
    "deals": "gtm",
    "playbook": "gtm",
    "cs": "success",
    "village": "network",
    "a2a": "network",
    "handshake": "network",
}
# Only for people who see the whole business: how the AI is set up, connected apps, reminders.
WHOLE_BUSINESS = frozenset({"pack", "help", "reminders", "app", "browser", "map"})
# Kept for everyone, and cut down row by row instead (`sets.scope`): a decision belongs to its action's department.
BY_ROW = frozenset({"decisions"})

# A client is a person whom one of these points at (`browse._of_kind`), so following one of them always finds a
# client. Everything else that points at a contact finds the person, who may not be a client.
MAKES_A_CLIENT = frozenset({"deals", "fin_invoices", "legal_contracts", "ops_projects", "payments"})


# What a program calls a type whose name in our code says too little on its own.
NAMES = {
    "projectx.spine.activation.models:PackRule": "SkillRule",
    "projectx.modules.network.a2a:A2ATask": "AgentRequest",
    "projectx.modules.network.a2a:A2AOutbound": "AgentMessage",
}


@dataclass(frozen=True)
class Kept:
    """Where the value of a business's own detail is: under this key of the record's (or the thing's) own values."""

    key: str
    type: str  # the detail's type (spine/map/shape.py)
    kind: str  # the kind of thing it is a detail of
    part: str | None = None  # an amount is two properties: "minor" and "currency"


@dataclass(frozen=True)
class Property:
    name: str
    column: str
    kind: str  # string, boolean, integer, long, decimal, double, date, timestamp, array, json
    title: str
    about: str | None = None
    uuid: bool = False
    own: Kept | None = None  # a detail the business added itself; `column` is empty then

    @property
    def searchable(self) -> bool:
        """Whether it can be filtered on, sorted by and grouped by."""
        return self.kind not in ("json", "array")


@dataclass(frozen=True)
class Link:
    """From one type to another: the rows of `to` whose `there` equals this row's `here`. A link the business added
    itself goes `through` its own links instead."""

    name: str
    to: str
    many: bool
    here: str
    there: str
    title: str
    through: str | None = None  # the own link's key
    back: bool = False  # followed from its other end


@dataclass(frozen=True)
class Type:
    name: str
    kind: objects.ObjectType
    path: str
    table: str
    title: str
    many: str
    about: str
    key: str  # the column that names one object
    primary: str  # the property that holds it
    title_property: str
    properties: Mapping[str, Property]
    links: Mapping[str, Link] = field(default_factory=dict)

    @property
    def model(self) -> type[DeclarativeBase]:
        return objects.model(self.path)

    @property
    def uuid_key(self) -> bool:
        return self.properties[self.primary].uuid

    @property
    def area(self) -> str | None:
        """The department whose screens show it. None: only for people who see the whole business."""
        first = self.table.split("_", 1)[0]
        return None if first in WHOLE_BUSINESS else areas.OF_ADDRESS.get(_SCREEN.get(first, first))


def _kind(column: Column[Any]) -> str | None:
    t = column.type
    if isinstance(t, JSONB):
        return "json"
    if isinstance(t, ARRAY):
        return "array" if isinstance(t.item_type, String) else None
    if isinstance(t, (String, Uuid, CITEXT)):
        return "string"
    if isinstance(t, Boolean):
        return "boolean"
    if isinstance(t, BigInteger):
        return "long"
    if isinstance(t, (SmallInteger, Integer)):
        return "integer"
    if isinstance(t, Float):  # before Numeric, which it is one of
        return "double"
    if isinstance(t, Numeric):
        return "decimal"
    if isinstance(t, DateTime):
        return "timestamp"
    return "date" if isinstance(t, Date) else None


def _property(path: str, column: Column[Any]) -> Property | None:
    kind = _kind(column)
    if kind is None:
        return None
    about = None
    reads = objects.column_type(path, column)
    if reads["type"] == "money":
        about = "An amount in the currency's smallest unit (cents, paise)"
        about += ", in the currency named by `currency`." if reads.get("currency") else "."
    elif reads["type"] == "link":
        about = f"The id of the {objects.BY_KIND[reads['to']].title.lower()} it belongs to."
    elif kind == "json":
        about = "Several values together, written as JSON. It can be read, not filtered on."
    elif column.name.endswith("_bp"):
        about = "In hundredths of a percent: 1800 is 18%."
    return Property(
        camel(column.name), column.name, kind, plain(column.name), about, uuid=isinstance(column.type, Uuid)
    )


def _type_name(t: objects.ObjectType, path: str) -> str:
    """The kind's own name; when a kind is kept in several tables, each is a type of its own, named as in our code."""
    return NAMES.get(path) or pascal(t.kind if len(t.models) == 1 else path.rpartition(":")[2])


def _build(t: objects.ObjectType, path: str) -> Type:
    table = objects.table(path)
    (key,) = objects.key_columns(path)
    found = {
        p.name: p
        for column in table.columns
        if not objects._hidden(column) and (p := _property(path, column)) is not None
    }
    if key.name == "id":
        first = Property("id", "id", "string", "Id", "The id of this object. It never changes.", uuid=True)
        found = {"id": first, **found}
    names = {p.column: p.name for p in found.values()}
    title = next(
        (names[label] for label in LABELS if label in names and found[names[label]].kind == "string"),
        names[key.name],
    )
    own = len(t.models) == 1
    name = _type_name(t, path)
    said = t.title if own else plain(name)
    return Type(
        name=name,
        kind=t,
        path=path,
        table=table.name,
        title=said,
        many=plain(plural(said)),
        about=t.what,
        key=key.name,
        primary=names[key.name],
        title_property=title,
        properties=found,
    )


def _stem(column: str) -> str:
    return column.removesuffix("_id")


@cache
def all_types() -> dict[str, Type]:
    """Every type by name, with its links both ways."""
    built = [_build(t, path) for t in objects.TYPES for path in t.models]
    by_table: dict[str, list[Type]] = {}
    for t in built:
        by_table.setdefault(t.table, []).append(t)
    links: dict[str, dict[str, Link]] = {t.name: {} for t in built}

    def add(on: Type, link: Link) -> None:
        if link.name in links[on.name]:
            raise ValueError(f"ontology: {on.name} has two links called {link.name!r}")
        links[on.name][link.name] = link

    pointing: dict[tuple[str, str], list[tuple[Type, str]]] = {}
    for x in objects.links():
        source = next(t for t in built if t.path == x.model and t.kind.kind == x.source)
        targets = by_table.get(x.to_table, [])
        if not targets:
            continue
        if x.to_table == "contacts":
            wanted = "Client" if source.table in MAKES_A_CLIENT else "Person"
            target = next(t for t in targets if t.name == wanted)
        else:
            target = targets[0]
        add(source, Link(camel(_stem(x.column)), target.name, False, x.column, target.key, plain(_stem(x.column))))
        pointing.setdefault((source.name, x.to_table), []).append((source, x.column))
    for (_, to_table), group in pointing.items():
        for source, column in group:
            name = plural(source.name)
            if len(group) > 1 or source.table == to_table:  # which of its links it is has to be said
                name = f"{name}_by_{_stem(column)}"
            for target in by_table[to_table]:
                add(target, Link(camel(name), source.name, True, target.key, column, plain(name)))
    decision = next(t for t in built if t.table == "decisions")
    for t in built:
        if t.uuid_key and t is not decision:
            title = "What was asked about it, and the answers"
            add(t, Link("decisions", decision.name, True, t.key, "subject_id", title))
    person, client = (next(t for t in built if t.name == n) for n in ("Person", "Client"))
    add(client, Link("person", "Person", False, "id", "id", "The same person, among everyone you know"))
    add(person, Link("client", "Client", False, "id", "id", "The same person as a client, when they are one"))
    return {t.name: replace(t, links=links[t.name]) for t in sorted(built, key=lambda t: t.name)}


@dataclass(frozen=True)
class Sight:
    """What one person sees of one business."""

    business_id: uuid.UUID
    role: str
    areas: tuple[str, ...] = ()  # empty: the whole business
    own: Shape = field(default_factory=Shape, compare=False)  # the business's own part, already as this person sees it

    @cached_property
    def types(self) -> dict[str, Type]:
        from projectx.spine.ontology import own

        # What is the same for every business is worked out once. The own part belongs to this one asking, never kept.
        return own.added(_seen(role_at_least(self.role, "admin"), self.areas), self.own)


@cache
def _seen(admin: bool, some: tuple[str, ...]) -> dict[str, Type]:
    """What an admin, or anyone else, sees of these departments (none named: of the whole business)."""
    role = "admin" if admin else "viewer"
    seen = {
        name: t
        for name, t in all_types().items()
        if objects.may_see(t.table, role) and (not some or t.table in BY_ROW or t.area in some)
    }
    return {
        name: replace(
            t,
            properties={k: p for k, p in t.properties.items() if admin or p.column not in areas.PAY},
            links={k: x for k, x in t.links.items() if x.to in seen},
        )
        for name, t in seen.items()
    }
