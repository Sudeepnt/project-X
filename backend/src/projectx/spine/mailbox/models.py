"""A connected mailbox and the mail that went through it."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Computed, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class Mailbox(IdMixin, TenantMixin, TimestampMixin, Base):
    """Passwords and tokens live in the vault, never here."""

    __tablename__ = "mailboxes"
    __table_args__ = (Index("uq_mailboxes_address", "business_id", "address", unique=True),)

    provider: Mapped[str] = mapped_column(String(12))  # imap | google | microsoft
    address: Mapped[str] = mapped_column(String(254))
    secret_id: Mapped[uuid.UUID]
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # servers and username
    status: Mapped[str] = mapped_column(String(12), default="connected")  # connected | error | paused
    cursor: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # where reading got to
    last_synced_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    connected_by: Mapped[uuid.UUID | None]


class MailMessage(IdMixin, TenantMixin, Base):
    """One email, in or out. Personal data: exported and erased with the contact."""

    __tablename__ = "mail_messages"
    __table_args__ = (
        Index("uq_mail_messages_uid", "mailbox_id", "uid", unique=True),
        Index("ix_mail_messages_mid", "business_id", "message_id"),
        Index("ix_mail_messages_ref", "business_id", "ref_type", "ref_id"),
        Index("ix_mail_messages_time", "business_id", "received_at"),
        Index("ix_mail_messages_search", "search", postgresql_using="gin"),
    )

    mailbox_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mailboxes.id", ondelete="CASCADE"))
    uid: Mapped[str] = mapped_column(String(300))  # the provider's id, so nothing is read twice
    direction: Mapped[str] = mapped_column(String(3))  # in | out
    kind: Mapped[str] = mapped_column(String(12))  # person | automated | bounce | own | sent
    message_id: Mapped[str] = mapped_column(String(400), default="")
    references: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # ids of the thread so far
    from_address: Mapped[str] = mapped_column(String(254), default="")
    from_name: Mapped[str] = mapped_column(String(200), default="")
    reply_to: Mapped[str] = mapped_column(String(254), default="")
    to: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")
    subject: Mapped[str] = mapped_column(String(500), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    attachments: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # names and sizes only
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    ref_type: Mapped[str | None] = mapped_column(String(20))  # ticket | inbox_item | outreach | message …
    ref_id: Mapped[uuid.UUID | None]
    history: Mapped[bool] = mapped_column(default=False)  # arrived before the mailbox was connected: never acted on
    received_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    search: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('simple', coalesce(from_name, '') || ' ' || coalesce(from_address, '') || ' ' || "
            "coalesce(subject, '') || ' ' || left(coalesce(text, ''), 20000))",
            persisted=True,
        ),
    )
