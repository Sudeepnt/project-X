"""A business asking Project X itself for help: something is broken, how does this work, a bill, an idea.

Free, and separate from the paid human help (spine/bench), where our people do the business's own work.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

KINDS = ("problem", "how", "bill", "idea", "other")
STATUSES = ("open", "waiting", "solved")  # open: waits for us · waiting: we answered, it is with them · solved


class SupportRequest(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "support_requests"
    __table_args__ = (
        Index("uq_support_requests_number", "business_id", "number", unique=True),
        Index("ix_support_requests_status", "business_id", "status", "waiting_since"),
    )

    number: Mapped[int] = mapped_column(Integer)
    asked_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10), default="other")
    subject: Mapped[str] = mapped_column(String(200))
    page: Mapped[str] = mapped_column(String(300), default="")  # the screen they were on, when they asked from one
    status: Mapped[str] = mapped_column(String(10), default="open")
    assignee_id: Mapped[uuid.UUID | None]  # our person who has it
    waiting_since: Mapped[datetime | None]  # the oldest thing they wrote that we haven't answered
    last_message_at: Mapped[datetime]
    first_answer_at: Mapped[datetime | None]
    solved_at: Mapped[datetime | None]
    rating: Mapped[int | None] = mapped_column(SmallInteger)  # 1 to 5
    seen_at: Mapped[datetime | None]  # when they last opened it, so a new answer shows as new


class SupportMessage(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "support_messages"
    __table_args__ = (Index("ix_support_messages_request", "business_id", "request_id", "created_at"),)

    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("support_requests.id", ondelete="CASCADE"))
    side: Mapped[str] = mapped_column(String(8))  # client | projectx | note (ours alone, never shown to them)
    user_id: Mapped[uuid.UUID | None]
    author_name: Mapped[str] = mapped_column(String(120), default="")
    body: Mapped[str] = mapped_column(Text)
