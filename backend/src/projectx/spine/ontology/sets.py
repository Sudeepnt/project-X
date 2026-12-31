"""A set of objects, as a program describes it, turned into a condition the database can answer.

A program builds a set step by step: every invoice, only the unpaid ones, those of this client. It arrives as a small
tree. Here the tree becomes one condition on one table, so the database does the work and nothing is loaded that
isn't asked for. The type, the property and the link of every step are looked up in what the person may see
(`Sight`), and every table met on the way carries its own row rules (`scope`): following a link never reaches a
record that asking for it directly would not.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import ColumnElement, Text, and_, cast, exists, false, func, literal, not_, or_, select, true
from sqlalchemy.orm import aliased

from projectx.spine.ontology import own
from projectx.spine.ontology.errors import SdkError, not_supported, unknown
from projectx.spine.ontology.schema import Link, Property, Sight, Type
from projectx.spine.twin import rows
from projectx.spine.twin.browse import _of_kind

DEEPEST = 20  # steps inside steps
MOST_STEPS = 200
MOST_VALUES = 1000  # in one "is one of these"
INT8 = 2**63

Row = Any  # a table under a name of its own, as the database will know it
Node = dict[str, Any]


def rid(t: Type, key: Any) -> str:
    """The one name of an object, across types."""
    return f"ri.projectx.main.object.{t.name}.{key}"


def column(row: Row, name: str) -> ColumnElement[Any]:
    found: ColumnElement[Any] = getattr(row, name)
    return found


def cell(row: Row, p: Property) -> ColumnElement[Any]:
    """The value of a property, as the database knows it."""
    return column(row, p.column) if p.own is None else own.cell(row, p)


def scope(sight: Sight, t: Type, row: Row) -> ColumnElement[bool]:
    """The rows of a type this person may see: the same rule as on the Twin's own pages."""
    if own.is_own(t):
        return own.scope(sight, t, row)
    allowed = rows.allowed(t.table, row, sight.business_id, sight.role, sight.areas)
    if t.kind.kind != "client":
        return allowed
    return and_(allowed, column(row, "id").in_(_of_kind(select(t.model.__table__.c.id), t.kind)))


# ---------------------------------------------------------------- the tree


def _node(value: Any) -> Node:
    if not isinstance(value, dict) or not isinstance(value.get("type"), str):
        raise SdkError("InvalidObjectSet", "An object set needs a type, like base, filter or searchAround.")
    return value


class Set:
    """One object set: which type it holds, and the condition its rows meet."""

    def __init__(self, sight: Sight, tree: Any) -> None:
        self.sight = sight
        self.tree = _node(tree)
        self._steps = 0
        self._types: dict[int, Type] = {}  # each step's type, worked out once
        self.type = self._type(self.tree, 0)

    def rows(self) -> tuple[Row, ColumnElement[bool]]:
        row = aliased(self.type.model)
        return row, and_(scope(self.sight, self.type, row), self._where(self.tree, row))

    # -------------------------------- which type

    def find(self, name: Any) -> Type:
        t = self.sight.types.get(name) if isinstance(name, str) else None
        if t is None:
            raise unknown("ObjectTypeNotFound", f"object type called {name!r}", objectType=name)
        return t

    def _type(self, node: Node, depth: int) -> Type:
        if id(node) not in self._types:
            self._types[id(node)] = self._type_of(node, depth)
        return self._types[id(node)]

    def _type_of(self, node: Node, depth: int) -> Type:
        self._steps += 1
        if depth > DEEPEST or self._steps > MOST_STEPS:
            raise SdkError("ObjectSetTooLarge", "This object set has too many steps. Ask for it in parts.")
        kind = node["type"]
        if kind == "base":
            return self.find(node.get("objectType"))
        if kind == "static":
            return self._static(node)[0]
        if kind in ("filter", "asBaseObjectTypes"):
            return self._type(_node(node.get("objectSet")), depth + 1)
        if kind == "searchAround":
            start = self._type(_node(node.get("objectSet")), depth + 1)
            return self.find(self.link(start, node.get("link")).to)
        if kind == "asType":
            inner = self._type(_node(node.get("objectSet")), depth + 1)
            if node.get("entityType") != inner.name:
                raise not_supported("An object set can't be read as another type here.")
            return inner
        if kind in ("union", "intersect", "subtract"):
            parts = node.get("objectSets")
            if not isinstance(parts, list) or not parts:
                raise SdkError("InvalidObjectSet", f"A {kind} needs at least one object set.")
            found = [self._type(_node(p), depth + 1) for p in parts]
            if any(t.name != found[0].name for t in found):
                raise not_supported("Only sets of the same object type can be combined.")
            return found[0]
        raise not_supported(f"This kind of object set isn't supported here: {kind}.", objectSetType=kind)

    @staticmethod
    def link(t: Type, name: Any) -> Link:
        found = t.links.get(name) if isinstance(name, str) else None
        if found is None:
            raise unknown("LinkTypeNotFound", f"link called {name!r} on {t.name}", objectType=t.name, linkType=name)
        return found

    def _static(self, node: Node) -> tuple[Type, list[Any]]:
        names = node.get("objects")
        if not isinstance(names, list) or not names or len(names) > MOST_VALUES:
            raise SdkError("InvalidObjectSet", f"A list of objects needs between 1 and {MOST_VALUES} of them.")
        found: Type | None = None
        keys = []
        for name in names:
            m = re.fullmatch(r"ri\.projectx\.main\.object\.([A-Za-z0-9]+)\.(.+)", str(name))
            t = self.find(m.group(1)) if m else None
            if m is None or t is None:
                raise SdkError("InvalidObjectSet", "One of the listed objects has a name that isn't ours.")
            if found is not None and t.name != found.name:
                raise not_supported("A list of objects can hold only one object type.")
            found = t
            keys.append(key_value(t, m.group(2)))
        assert found is not None
        return found, [k for k in keys if k is not None]

    # -------------------------------- which rows

    def _where(self, node: Node, row: Row) -> ColumnElement[bool]:
        kind = node["type"]
        if kind == "base":
            return true()
        if kind == "static":
            t, keys = self._static(node)
            return column(row, t.key).in_(keys)
        if kind in ("asBaseObjectTypes", "asType"):
            return self._where(_node(node["objectSet"]), row)
        if kind == "filter":
            inner = _node(node["objectSet"])
            t = self._type(inner, 0)
            return and_(self._where(inner, row), Filter(t, row).condition(node.get("where"), 0))
        if kind == "searchAround":
            inner = _node(node["objectSet"])
            start = self._type(inner, 0)
            link = self.link(start, node["link"])
            before = aliased(start.model)
            return exists(
                select(literal(1))
                .select_from(before)
                .where(
                    own.joined(link, before, row)
                    if link.through
                    else column(before, link.here) == column(row, link.there),
                    scope(self.sight, start, before),
                    self._where(inner, before),
                )
            )
        parts = [_node(p) for p in node["objectSets"]]
        conditions = [self._where(p, row) for p in parts]
        if kind == "union":
            return or_(*conditions)
        if kind == "intersect":
            return and_(*conditions)
        return and_(conditions[0], *(not_(c) for c in conditions[1:]))


# ---------------------------------------------------------------- values


def key_value(t: Type, value: Any) -> Any:
    """An object's own id as the database holds it; None when it can't be one, so nothing is found."""
    if not isinstance(value, str) or len(value) > 200:
        return None
    if not t.uuid_key:
        return value
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _wrong(p: Property, value: Any) -> SdkError:
    asked = {
        "integer": "a whole number",
        "long": "a whole number",
        "decimal": "a number",
        "double": "a number",
        "boolean": "true or false",
        "date": "a date, like 2027-01-31",
        "timestamp": "a date and time, like 2027-01-31T09:00:00Z",
    }.get(p.kind, "text")
    return SdkError("InvalidPropertyValue", f"{p.name} takes {asked}.", property=p.name, value=str(value)[:100])


def value_of(p: Property, value: Any) -> Any:
    """A value from a program, as the type its column holds. Never a silent guess: "12.5" is not a whole number."""
    try:
        if p.kind in ("integer", "long"):
            if isinstance(value, bool):
                raise ValueError
            number = Decimal(str(value))
            if number != number.to_integral_value() or not -INT8 <= number < INT8:
                raise ValueError
            return int(number)
        if p.kind in ("decimal", "double"):
            if isinstance(value, bool):
                raise ValueError
            number = Decimal(str(value))
            if not number.is_finite():
                raise ValueError
            return number if p.kind == "decimal" else float(number)
        if p.kind == "boolean":
            if not isinstance(value, bool):
                raise ValueError
            return value
        if not isinstance(value, str) or "\x00" in value:
            raise ValueError
        if p.kind == "date":
            return date.fromisoformat(value[:10]) if re.fullmatch(r"\d{4}-\d\d-\d\d(T.*)?", value) else _raise()
        if p.kind == "timestamp":
            at = datetime.fromisoformat(value)
            return at if at.tzinfo else at.replace(tzinfo=UTC)
        return value
    except (ValueError, InvalidOperation, OverflowError):
        raise _wrong(p, value) from None


def _raise() -> Any:
    raise ValueError


# ---------------------------------------------------------------- filters

_COMPARE = {
    "lt": lambda c, v: c < v,
    "lte": lambda c, v: c <= v,
    "gt": lambda c, v: c > v,
    "gte": lambda c, v: c >= v,
}
_TERMS = ("containsAllTerms", "containsAnyTerm", "containsAllTermsInOrder", "containsAllTermsInOrderPrefixLastTerm")


class Filter:
    """ "Unpaid, and due before Friday": one `where` on one type."""

    def __init__(self, t: Type, row: Row) -> None:
        self.type, self.row = t, row
        self._steps = 0

    def condition(self, where: Any, depth: int) -> ColumnElement[bool]:
        self._steps += 1
        if depth > DEEPEST or self._steps > MOST_STEPS:
            raise SdkError("FilterTooLarge", "This filter has too many parts.")
        if not isinstance(where, dict) or not isinstance(where.get("type"), str):
            raise SdkError("InvalidFilter", "A filter needs a type, like eq or and.")
        kind = where["type"]
        if kind in ("and", "or"):
            parts = where.get("value")
            if not isinstance(parts, list):
                raise SdkError("InvalidFilter", f"“{kind}” takes a list of filters.")
            joined = [self.condition(p, depth + 1) for p in parts]
            return and_(true(), *joined) if kind == "and" else or_(false(), *joined)
        if kind == "not":
            return not_(self.condition(where.get("value"), depth + 1))
        # An empty value is neither equal nor unequal in SQL. Here a test on it is simply not met, so that "not"
        # gives every other row, the empty ones included.
        return func.coalesce(self._leaf(kind, where), false())

    def _leaf(self, kind: str, where: dict[str, Any]) -> ColumnElement[bool]:
        p = named(self.type, where)
        c = cell(self.row, p)
        value = where.get("value")
        if kind == "isNull":
            if not isinstance(value, bool):
                raise SdkError("InvalidFilter", "“isNull” takes true or false.", property=p.name)
            empty = or_(c.is_(None), c == "") if p.kind == "string" and not p.uuid else c.is_(None)
            return empty if value else not_(empty)
        if kind == "contains" and p.kind == "array":
            if not isinstance(value, str):
                raise _wrong(p, value)
            return literal(value, Text) == func.any(c)
        if not p.searchable:
            raise SdkError(
                "PropertiesNotFilterable",
                f"{p.name} holds several values, so it can't be filtered on.",
                property=p.name,
            )
        if kind == "eq":
            return self._equal(p, c, value)
        if kind == "in":
            if not isinstance(value, list) or len(value) > MOST_VALUES:
                raise SdkError("InvalidFilter", f"“in” takes a list of up to {MOST_VALUES} values.", property=p.name)
            return or_(false(), *(self._equal(p, c, v) for v in value))
        if kind in _COMPARE:
            if p.uuid or p.kind == "boolean":
                raise not_supported(f"{p.name} can't be compared as larger or smaller.", property=p.name)
            found: ColumnElement[bool] = _COMPARE[kind](c, value_of(p, value))
            return found
        if kind in (*_TERMS, "startsWith", "wildcard"):
            if p.kind != "string" or p.uuid:
                raise not_supported(f"{p.name} isn't text, so words can't be looked for in it.", property=p.name)
            return self._text(kind, p, c, value, bool(where.get("fuzzy")))
        raise not_supported(f"This kind of filter isn't supported here: {kind}.", filterType=kind)

    @staticmethod
    def _equal(p: Property, c: ColumnElement[Any], value: Any) -> ColumnElement[bool]:
        given = value_of(p, value)
        if p.uuid:
            try:
                given = uuid.UUID(given)
            except ValueError:
                return false()  # no id reads like this, so nothing has it
        same: ColumnElement[bool] = c == given
        return same

    @staticmethod
    def _text(kind: str, p: Property, c: ColumnElement[Any], value: Any, fuzzy: bool) -> ColumnElement[bool]:
        if not isinstance(value, str) or "\x00" in value or len(value) > 500:
            raise _wrong(p, value)
        if fuzzy:
            raise not_supported("Words that are only nearly the same can't be looked for here.", property=p.name)
        text = cast(c, Text)
        if kind == "startsWith":
            return text.istartswith(value, autoescape=True)
        if kind == "wildcard":
            escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            return text.ilike(escaped.replace("*", "%").replace("?", "_"), escape="\\")
        terms = re.findall(r"\w+", value)  # words only, so nothing in them means anything to the pattern
        if not terms:
            return false()
        if kind == "containsAllTerms":
            return and_(*(text.regexp_match(rf"\m{w}\M", flags="i") for w in terms))
        if kind == "containsAnyTerm":
            return text.regexp_match(rf"\m({'|'.join(terms)})\M", flags="i")
        end = "" if kind.endswith("PrefixLastTerm") else r"\M"
        return text.regexp_match(rf"\m{r'\W+'.join(terms)}{end}", flags="i")


def named(t: Type, asked: dict[str, Any]) -> Property:
    """The property a filter or a grouping is about."""
    name, how = asked.get("field"), asked.get("propertyIdentifier")
    if isinstance(how, dict):
        kind = how.get("type")
        if kind == "property":
            name = how.get("apiName")
        elif kind == "titleProperty":
            name = t.title_property
        elif kind == "primaryKeyProperty":
            name = t.primary
        else:
            raise not_supported(f"A property can't be named this way here: {kind}.")
    return property_of(t, name)


def property_of(t: Type, name: Any) -> Property:
    found = t.properties.get(name) if isinstance(name, str) else None
    if found is None:
        raise unknown("PropertiesNotFound", f"property called {name!r} on {t.name}", objectType=t.name, properties=name)
    return found
