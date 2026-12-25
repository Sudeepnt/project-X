"""Cursors for lists ordered by a day (a bill's due date, the day a bank line was posted)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time

from sqlalchemy import Date, Tuple, Uuid, literal, tuple_

from projectx.kernel.pagination import decode_cursor, encode_cursor


def encode(day: date, row_id: uuid.UUID) -> str:
    return encode_cursor(datetime.combine(day, time.min, tzinfo=UTC), row_id)


def decode(cursor: str) -> tuple[date, uuid.UUID]:
    ts, row_id = decode_cursor(cursor)
    return ts.date(), row_id


def at(cursor: str) -> Tuple:
    """The (day, id) a cursor stands for, to compare a row's own (day, id) with."""
    day, row_id = decode(cursor)
    return tuple_(literal(day, Date), literal(row_id, Uuid))
