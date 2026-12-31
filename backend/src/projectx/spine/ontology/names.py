"""How our names are spelled for a program: `credit_note` is the type `CreditNote`, `total_minor` is `totalMinor`."""

from __future__ import annotations

import re

_PLURALS = {"person": "people", "news": "news", "analytics": "analytics", "health": "health"}


def words(name: str) -> list[str]:
    """The words of a name, however it is written: `credit_note`, `CreditNote`, `finance.send_invoice`."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced) if w]


def camel(name: str) -> str:
    first, *rest = words(name)
    return first.lower() + "".join(w[:1].upper() + w[1:].lower() for w in rest)


def pascal(name: str) -> str:
    c = camel(name)
    return c[:1].upper() + c[1:]


def plural(name: str) -> str:
    """`Invoice` -> `Invoices`; only the last word changes."""
    parts = words(name)
    last = parts[-1].lower()
    if last in _PLURALS:
        many = _PLURALS[last]
    elif last.endswith("y") and last[-2:-1] not in "aeiou":
        many = last[:-1] + "ies"
    elif last.endswith(("s", "x", "ch", "sh")):
        many = last + "es"
    else:
        many = last + "s"
    return "_".join([*parts[:-1], many])


def plain(name: str) -> str:
    """The words a person reads: `total_minor` -> `Total minor`."""
    text = " ".join(words(name)).lower()
    return text[:1].upper() + text[1:]
