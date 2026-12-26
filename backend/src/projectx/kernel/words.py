"""Small helpers for sentences people read."""

from __future__ import annotations


def count(n: int, one: str, many: str | None = None) -> str:
    """ "1 invoice", "3 invoices", "2 deliveries" (give `many` when it isn't just an s)."""
    return f"{n:,} {one if n == 1 else many or one + 's'}"
