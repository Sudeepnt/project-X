"""Reading: pages of objects, one object, and counting and adding up."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import orjson
from sqlalchemy import ColumnElement, Text, and_, case, cast, false, func, literal, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.db.database import json_dumps
from projectx.spine.ontology import own
from projectx.spine.ontology.errors import SdkError, not_supported, unknown
from projectx.spine.ontology.schema import Property, Sight, Type
from projectx.spine.ontology.sets import Row, Set, cell, column, key_value, named, property_of, rid, scope, value_of
from projectx.spine.twin.object_view import _no_pay, label

PAGE, LARGEST_PAGE = 100, 1000
GROUPS, MOST_GROUPS = 1000, 10_000
SECONDS = 15  # how long one question may take the database


async def limit_time(session: AsyncSession) -> None:
    await session.execute(text(f"SET LOCAL statement_timeout = '{SECONDS}s'"))


# ---------------------------------------------------------------- one object, written out


def _out(p: Property, value: Any, role: str) -> Any:
    if p.kind == "json":
        return json_dumps(_no_pay(value, role))
    if p.kind == "array":
        return list(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, (date, uuid.UUID, Decimal)):
        return value.isoformat() if isinstance(value, date) else str(value)
    return str(value) if p.kind == "long" else value


def written(
    sight: Sight,
    t: Type,
    row: Any,
    select: list[str] | None = None,
    *,
    with_rid: bool = True,
    on: Mapping[uuid.UUID, Any] | None = None,
) -> dict[str, Any]:
    """An object as the SDK reads it. An empty property is left out. `on`: the business's own details of built-in
    things (`own.values_on`)."""
    key = getattr(row, t.key)
    out: dict[str, Any] = {"__apiName": t.name, "__primaryKey": str(key), "__title": label(t.kind, row)}
    if with_rid:
        out["__rid"] = rid(t, key)
    for name in select or t.properties:
        p = t.properties[name]
        value = own.held(row, p, on or {})
        if value is not None:
            out[name] = _out(p, value, sight.role)
    return out


# ---------------------------------------------------------------- a page of a set


def _asked_for(t: Type, body: dict[str, Any]) -> list[str]:
    names = [str(n) for n in body.get("select") or []]
    for how in body.get("selectV2") or []:
        names.append(named(t, {"propertyIdentifier": how}).name)
    return list(dict.fromkeys(property_of(t, n).name for n in names))


def _order(t: Type, body: dict[str, Any]) -> list[tuple[Property, bool]]:
    """What to sort by, each with whether it goes down."""
    asked = body.get("orderBy") or {}
    if asked.get("orderType") not in (None, "fields"):
        raise not_supported("Sorting by how well something matches isn't supported here. Name a property to sort by.")
    out: list[tuple[Property, bool]] = []
    for f in asked.get("fields") or []:
        p = property_of(t, f.get("field"))
        way = str(f.get("direction") or "asc").lower()
        if not p.searchable:
            raise SdkError("PropertiesNotSortable", f"{p.name} can't be sorted by.", property=p.name)
        if way not in ("asc", "desc"):
            raise SdkError("InvalidSortOrder", "Sorting goes asc or desc.", direction=way)
        if p.name in {q.name for q, _ in out}:
            raise SdkError("DuplicateOrderBy", f"{p.name} is sorted by twice.", property=p.name)
        out.append((p, way == "desc"))
    return out


def _fingerprint(t: Type, body: dict[str, Any], sight: Sight) -> str:
    asked = {"set": body.get("objectSet"), "order": body.get("orderBy"), "type": t.name, "b": str(sight.business_id)}
    return hashlib.sha256(orjson.dumps(asked, option=orjson.OPT_SORT_KEYS)).hexdigest()[:16]


def _token(mark: str, values: list[Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps([mark, *values]).encode()).decode().rstrip("=")


def _untoken(token: Any, mark: str, columns: int) -> list[Any]:
    try:
        found = json.loads(base64.urlsafe_b64decode(str(token) + "=" * (-len(str(token)) % 4)))
        if found[0] == mark and len(found) == columns + 1:
            return list(found[1:])
    except (ValueError, TypeError, IndexError, KeyError):
        pass
    raise SdkError("InvalidPageToken", "This page token belongs to another question. Start again from the first page.")


def _after(order: list[tuple[ColumnElement[Any], bool, Any]]) -> ColumnElement[bool]:
    """The rows that come after the last one of the page before. Empty values are last, whichever way it goes."""
    steps: list[ColumnElement[bool]] = []
    same: list[ColumnElement[bool]] = []
    for c, down, last in order:
        if last is None:
            same.append(c.is_(None))
            continue
        beyond = or_(c < last if down else c > last, c.is_(None))
        steps.append(and_(*same, beyond))
        same.append(c == last)
    return or_(false(), *steps)


async def page(session: AsyncSession, sight: Sight, body: dict[str, Any]) -> dict[str, Any]:
    """A page of a set, newest first when no order is asked for (ids are made in time order).

    Each page starts after the last object of the one before, not at a number, so objects made or removed meanwhile
    neither repeat nor hide the others. The data isn't held still (`snapshot`): an object reads as it is when its page
    is read, and one whose sorted-by value changes meanwhile can move past the reader."""
    if body.get("loadPropertySecurities"):
        raise not_supported("Who may see each value isn't told apart here: what you may not see is left out.")
    found = Set(sight, body.get("objectSet"))
    t = found.type
    names, order = _asked_for(t, body), _order(t, body)
    size = body.get("pageSize") or PAGE
    if not isinstance(size, int) or size < 1:
        raise SdkError("InvalidPageSize", "A page holds at least one object.")
    size = min(size, LARGEST_PAGE)
    row, condition = found.rows()
    total = int(await session.scalar(select(func.count()).select_from(row).where(condition)) or 0)
    by = [*((p, down) for p, down in order if p.name != t.primary), (t.properties[t.primary], _key_down(order, t))]
    stmt = select(row).where(condition)
    mark = _fingerprint(t, body, sight)
    if body.get("pageToken"):
        last = _untoken(body["pageToken"], mark, len(by))
        given = [
            None if v is None else key_value(t, v) if p.uuid else value_of(p, v)
            for (p, _), v in zip(by, last, strict=True)
        ]
        stmt = stmt.where(_after([(cell(row, p), down, v) for (p, down), v in zip(by, given, strict=True)]))
    for p, down in by:
        c = cell(row, p)
        stmt = stmt.order_by((c.desc() if down else c.asc()).nulls_last())
    rows = list((await session.execute(stmt.limit(size + 1))).scalars())
    more, rows = len(rows) > size, rows[:size]
    on = await own.values_on(session, sight, t, rows)
    out: dict[str, Any] = {
        "data": [written(sight, t, r, names, with_rid=not body.get("excludeRid"), on=on) for r in rows],
        "totalCount": str(total),
        "propertySecurities": [],
    }
    if more:
        out["nextPageToken"] = _token(mark, [_plain(own.held(rows[-1], p, on)) for p, _ in by])
    return out


def _key_down(order: list[tuple[Property, bool]], t: Type) -> bool:
    return next((down for p, down in order if p.name == t.primary), True)


def _plain(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value) if isinstance(value, (uuid.UUID, Decimal)) else value


async def one(session: AsyncSession, sight: Sight, t: Type, key: str) -> Any:
    """One object by its id. Not there, somebody else's, and not yours to see all read the same."""
    held = key_value(t, key)
    row = aliased_row(t)
    found = (
        None
        if held is None
        else await session.scalar(select(row).where(column(row, t.key) == held, scope(sight, t, row)).limit(1))
    )
    if found is None:
        raise unknown("ObjectNotFound", f"{t.title.lower()} with this id", objectType=t.name, primaryKey=key[:100])
    return found


async def whole(session: AsyncSession, sight: Sight, t: Type, key: str) -> dict[str, Any]:
    """One object, written out."""
    row = await one(session, sight, t, key)
    return written(sight, t, row, on=await own.values_on(session, sight, t, [row]))


def aliased_row(t: Type) -> Row:
    from sqlalchemy.orm import aliased

    return aliased(t.model)


# ---------------------------------------------------------------- counting and adding up

_NUMBERS = ("integer", "long", "decimal", "double")
_ORDERED = (*_NUMBERS, "date", "timestamp")
_UNITS = {
    "SECONDS": "second",
    "MINUTES": "minute",
    "HOURS": "hour",
    "DAYS": "day",
    "WEEKS": "week",
    "MONTHS": "month",
    "QUARTERS": "quarter",
    "YEARS": "year",
}


def _metric(t: Type, row: Row, asked: Any) -> tuple[str, ColumnElement[Any], str | None]:
    if not isinstance(asked, dict):
        raise SdkError("InvalidAggregation", "Each thing to work out needs a type, like count or sum.")
    kind, way = asked.get("type"), asked.get("direction")
    if way is not None and str(way).upper() not in ("ASC", "DESC"):
        raise SdkError("InvalidAggregationOrdering", "Sorting goes ASC or DESC.")
    way = str(way).upper() if way else None
    if kind == "count":
        return str(asked.get("name") or "count"), func.count(), way
    if kind not in ("sum", "avg", "min", "max", "exactDistinct", "approximateDistinct"):
        raise not_supported(f"This can't be worked out here: {kind}.", aggregation=kind)
    p = named(t, asked)
    c = cell(row, p)
    name = str(asked.get("name") or f"{p.name}.{kind}")
    if kind in ("exactDistinct", "approximateDistinct"):
        if not p.searchable:
            raise not_supported(f"The different values of {p.name} can't be counted.", property=p.name)
        return name, func.count(c.distinct()), way
    if p.kind not in (_NUMBERS if kind in ("sum", "avg") else _ORDERED):
        raise not_supported(f"There is no {kind} of {p.name}: it isn't a number.", property=p.name)
    return name, getattr(func, kind)(c), way


def _group(t: Type, row: Row, asked: Any) -> tuple[str, ColumnElement[Any], bool, Any]:
    """One thing to group by: its name, what the database groups on, whether empty values are a group too, and how a
    group's value is written."""
    if not isinstance(asked, dict):
        raise SdkError("InvalidGroupBy", "Each grouping needs a type, like exact.")
    kind, p = asked.get("type"), named(t, asked)
    c = cell(row, p)
    if not p.searchable:
        raise not_supported(f"{p.name} holds several values, so it can't be grouped by.", property=p.name)
    if kind == "exact":
        other = asked.get("defaultValue")
        if other is not None:
            if p.kind == "timestamp":
                raise not_supported("Group a date and time by day or month, or leave the default value out.")
            return p.name, func.coalesce(cast(c, Text), literal(str(other), Text)), True, _group_value
        return p.name, c, bool(asked.get("includeNullValues")), _group_value
    if kind == "fixedWidth":
        width = asked.get("fixedWidth")
        if p.kind not in _NUMBERS or isinstance(width, bool) or not isinstance(width, (int, float)) or width <= 0:
            raise SdkError("InvalidGroupBy", "Equal steps need a number to step through and a step above zero.")
        step = Decimal(str(width))
        return p.name, func.floor(c / step) * step, False, _number
    if kind == "ranges":
        return _ranges(p, c, asked.get("ranges"))
    if kind == "duration":
        return p.name, _duration(p, c, asked), False, _group_value
    raise not_supported(f"This kind of grouping isn't supported here: {kind}.", groupBy=kind)


def _ranges(p: Property, c: ColumnElement[Any], ranges: Any) -> tuple[str, ColumnElement[Any], bool, Any]:
    if p.kind not in _ORDERED:
        raise SdkError("InvalidAggregationRangePropertyType", f"{p.name} has no larger and smaller.", property=p.name)
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 100:
        raise SdkError("InvalidAggregationRange", "Between 1 and 100 ranges can be asked for.")
    whens, ends = [], []
    for n, r in enumerate(ranges):
        low, high = (r.get("startValue"), r.get("endValue")) if isinstance(r, dict) else (None, None)
        if low is None and high is None:
            raise SdkError("InvalidAggregationRange", "A range needs a start or an end.")
        held = [] if low is None else [c >= value_of(p, low)]
        held += [] if high is None else [c < value_of(p, high)]
        whens.append((and_(*held), n))
        ends.append({k: v for k, v in (("startValue", low), ("endValue", high)) if v is not None})
    return p.name, case(*whens, else_=None), False, lambda n: ends[int(n)]


def _duration(p: Property, c: ColumnElement[Any], asked: dict[str, Any]) -> ColumnElement[Any]:
    if p.kind not in ("date", "timestamp"):
        raise SdkError("InvalidDurationGroupByPropertyType", f"{p.name} isn't a date.", property=p.name)
    unit, many = _UNITS.get(str(asked.get("unit"))), asked.get("value", 1)
    if unit is None or many != 1:
        raise not_supported("Dates can be grouped by one second, minute, hour, day, week, month, quarter or year.")
    if p.kind == "date":
        return cast(func.date_trunc(unit, cast(c, _timestamp())), _date())
    return func.date_trunc(unit, c, "UTC")


def _timestamp() -> Any:
    from sqlalchemy import DateTime

    return DateTime(timezone=False)


def _date() -> Any:
    from sqlalchemy import Date

    return Date


def _number(value: Any) -> Any:
    number = Decimal(value)
    return int(number) if number == number.to_integral_value() else float(number)


def _group_value(value: Any) -> Any:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return value.isoformat() if isinstance(value, date) else str(value)


def _metric_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return _number(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return value.isoformat() if isinstance(value, date) else value


async def aggregate(session: AsyncSession, sight: Sight, body: dict[str, Any]) -> dict[str, Any]:
    """Counts, sums, averages, lowest and highest, for the whole set or for each group of it. Always exact."""
    found = Set(sight, body.get("objectSet"))
    row, condition = found.rows()
    asked, by = body.get("aggregation"), body.get("groupBy") or []
    if not isinstance(asked, list) or not 1 <= len(asked) <= 50 or not isinstance(by, list) or len(by) > 5:
        raise SdkError("InvalidAggregation", "Ask for 1 to 50 numbers, grouped by at most 5 things.")
    metrics = [_metric(found.type, row, a) for a in asked]
    groups = [_group(found.type, row, g) for g in by]
    if len({g[0] for g in groups}) != len(groups):
        raise SdkError("MultipleGroupByOnFieldNotSupported", "The same property can be grouped by only once.")
    most = min([MOST_GROUPS, *(int(g["maxGroupCount"]) for g in by if g.get("maxGroupCount"))]) if by else 1
    values = [expression.label(f"m{n}") for n, (_, expression, _) in enumerate(metrics)]
    if not groups:
        only = (await session.execute(select(*values).select_from(row).where(condition))).one()
        return {"accuracy": "ACCURATE", "excludedItems": 0, "data": [_line({}, metrics, only)]}
    inner = (
        select(
            *(e.label(f"g{n}") for n, (_, e, _, _) in enumerate(groups)),
            *values,
            func.count().label("held"),
        )
        .select_from(row)
        .where(condition, *(e.is_not(None) for _, e, empty, _ in groups if not empty))
        .group_by(*(text(str(n + 1)) for n in range(len(groups))))
        .subquery()
    )
    order = [
        (inner.c[f"m{n}"].desc() if way == "DESC" else inner.c[f"m{n}"].asc()).nulls_last()
        for n, (_, _, way) in enumerate(metrics)
        if way
    ] or [inner.c.held.desc()]
    order += [inner.c[f"g{n}"].asc().nulls_last() for n in range(len(groups))]
    rows = (await session.execute(select(inner).order_by(*order).limit(most))).all()
    total = int(await session.scalar(select(func.count()).select_from(row).where(condition)) or 0)
    data = [
        _line({name: write(r[n]) for n, (name, _, _, write) in enumerate(groups)}, metrics, r[len(groups) : -1])
        for r in rows
    ]
    return {"accuracy": "ACCURATE", "excludedItems": total - sum(r.held for r in rows), "data": data}


def _line(group: dict[str, Any], metrics: list[tuple[str, Any, str | None]], values: Any) -> dict[str, Any]:
    """One group. A number that doesn't exist (the average of nothing) is left without a value."""
    out = []
    for (name, _, _), value in zip(metrics, values, strict=True):
        out.append({"name": name} if value is None else {"name": name, "value": _metric_value(value)})
    return {"group": group, "metrics": out}
