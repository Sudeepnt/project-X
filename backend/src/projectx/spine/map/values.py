"""The types a detail can have: checking a value somebody gives, changing one type into another, and reading a kept
value in a question to the database. A value is kept as the simplest thing JSON has for it, in one spelling."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Boolean, ColumnElement, Date, DateTime, Numeric, Text, case, cast, func

from projectx.kernel.errors import ValidationFailed
from projectx.spine.map.shape import TYPE_WORDS, Detail

SHORT, LONG = 500, 20_000  # characters of a line, and of longer text
_EMAIL = re.compile(r"^[^\s@<>\"]{1,64}@[^\s@<>\"]+\.[^\s@<>\"]{2,}$")
_PHONE = re.compile(r"^\+?[\d\s().\-/]{5,40}$")
_LINK = re.compile(r"^https?://[^\s<>\"]+$", re.IGNORECASE)
_BIG = Decimal(10) ** 15


class Wrong(ValueError):
    """A value that doesn't fit, with what would."""


def _text(value: Any, most: int) -> str:
    if not isinstance(value, str):
        raise Wrong("text")
    if "\x00" in value:
        raise Wrong("text without odd characters in it")
    kept = value.strip()
    if len(kept) > most:
        raise Wrong(f"text of at most {most:,} characters")
    return kept


def number(value: Any) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise Wrong("a number")
    try:
        n = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        raise Wrong("a number") from None
    if not n.is_finite() or abs(n) > _BIG:
        raise Wrong("a number")
    return int(n) if n == n.to_integral_value() else float(n)


def _money(value: Any, _d: Detail) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise Wrong("an amount and its currency")
    minor, currency = value.get("minor"), str(value.get("currency") or "").strip().upper()
    if isinstance(minor, bool) or not isinstance(minor, int) or abs(minor) > _BIG:
        raise Wrong("an amount of money")
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise Wrong("an amount with its currency, like 250 USD")
    return {"minor": minor, "currency": currency}


def _date(value: Any, _d: Detail) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d\d-\d\d(T.*)?$", value.strip()):
        raise Wrong("a date, like 2027-01-31")
    try:
        return date.fromisoformat(value.strip()[:10]).isoformat()
    except ValueError:
        raise Wrong("a date that exists, like 2027-01-31") from None


def _datetime(value: Any, _d: Detail) -> str:
    try:
        at = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).strip())
    except ValueError:
        raise Wrong("a date and time, like 2027-01-31 09:00") from None
    at = at if at.tzinfo else at.replace(tzinfo=UTC)
    return at.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _yes_no(value: Any, _d: Detail) -> bool:
    if not isinstance(value, bool):
        raise Wrong("yes or no")
    return value


def _choice(value: Any, d: Detail) -> str:
    for c in d.choices:
        if value == c.key and not c.hidden:
            return c.key
    offered = [c.title for c in d.choices if not c.hidden]
    raise Wrong(f"one of: {', '.join(offered[:12])}{' and others' if len(offered) > 12 else ''}")


def _matching(pattern: re.Pattern[str], what: str, *, lower: bool = False) -> Callable[[Any, Detail], str]:
    def check(value: Any, _d: Detail) -> str:
        kept = _text(value, SHORT)
        if not pattern.match(kept):
            raise Wrong(what)
        return kept.lower() if lower else kept

    return check


def _member(value: Any, _d: Detail) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise Wrong("someone on the team") from None


_CLEAN: dict[str, Callable[[Any, Detail], Any]] = {
    "text": lambda v, d: _text(v, SHORT),
    "long_text": lambda v, d: _text(v, LONG),
    "number": lambda v, d: number(v),
    "money": _money,
    "date": _date,
    "datetime": _datetime,
    "yes_no": _yes_no,
    "choice": _choice,
    "email": _matching(_EMAIL, "an email address, like name@example.com", lower=True),
    "phone": _matching(_PHONE, "a phone number, like +91 98765 43210"),
    "link": _matching(_LINK, "a web link that starts with https://"),
    "member": _member,
}


def clean(d: Detail, value: Any) -> Any:
    """The value as it is kept, or None when it is empty. Raises with a sentence that names the detail."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        kept = _CLEAN[d.type](value, d)
    except Wrong as exc:
        raise ValidationFailed(f"“{d.title}” takes {exc}.") from None
    return None if kept == "" else kept


# ---------------------------------------------------------------- one type into another


def turned(old: Detail, new: Detail, value: Any) -> Any:
    """A kept value as the new type, or `Wrong` when it can't be one without losing something."""
    if value is None:
        return None
    if old.type == new.type:
        return value  # choices keep their keys, also of a choice no longer offered
    if new.type in ("text", "long_text"):
        return _text(_said(old, value), SHORT if new.type == "text" else LONG)
    if new.type == "datetime" and old.type == "date":
        return f"{value}T00:00:00Z"
    if new.type == "date" and old.type == "datetime":
        if not str(value).endswith("T00:00:00Z"):
            raise Wrong("a date without a time")
        return str(value)[:10]
    if new.type == "choice":
        said = _said(old, value).strip().lower()
        for c in new.choices:
            if said in (c.title.lower(), c.key):
                return c.key
        raise Wrong("one of the choices")
    if old.type in ("text", "long_text"):
        if new.type == "yes_no":
            said = str(value).strip().lower()
            if said in ("yes", "true"):
                return True
            if said in ("no", "false"):
                return False
            raise Wrong("yes or no")
        if new.type == "money":
            raise Wrong("an amount and its currency")
        return _CLEAN[new.type](value, new)
    raise Wrong(TYPE_WORDS[new.type])


def _said(d: Detail, value: Any) -> str:
    """A kept value in words."""
    if d.type == "choice":
        return next((c.title for c in d.choices if c.key == value), str(value))
    if d.type == "yes_no":
        return "Yes" if value else "No"
    if d.type == "money":
        from projectx.kernel.money import format_money

        return format_money(int(value["minor"]), str(value["currency"]))
    if d.type == "member":
        raise Wrong("a name kept apart from the person")  # an id says nothing to a reader
    return str(value)


def said(d: Detail, value: Any, names: Mapping[str, str] | None = None) -> str:
    """For a card or a list: the value as a person reads it."""
    if value is None:
        return "nothing"
    if d.type == "member":
        return (names or {}).get(str(value), "someone on the team")
    return _said(d, value)


# ---------------------------------------------------------------- in a question to the database


def expression(values: Any, ours: ColumnElement[bool], d_type: str, key: str, part: str | None = None) -> Any:
    """The kept value as the type it is. `ours` says the row is of the kind that has this detail: it is asked first,
    because the same name can hold something else on another kind, which couldn't be read as this type."""
    text = values[key][part].astext if part else values[key].astext
    if d_type == "number" or part == "minor":
        found: Any = cast(text, Numeric)
    elif d_type == "date":
        found = cast(text, Date)
    elif d_type == "datetime":
        found = cast(text, DateTime(timezone=True))
    elif d_type == "yes_no":
        found = cast(text, Boolean)
    else:
        found = cast(text, Text)
    return case((ours, found), else_=None)


def holds(values: ColumnElement[Any], key: str) -> ColumnElement[bool]:
    return func.jsonb_exists(values, key)
