"""What a program outside this server is let in with."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

CAN = ("read", "ask")


class SdkKey(IdMixin, TenantMixin, TimestampMixin, Base):
    """A key for one program, for one business. Only a hash is kept, so the key itself is shown once and can't be read
    back by anyone, us included."""

    __tablename__ = "sdk_keys"

    name: Mapped[str] = mapped_column(String(80))
    ending: Mapped[str] = mapped_column(String(4))  # its last four characters, to tell one from another in a list
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    can: Mapped[str] = mapped_column(String(10), default="read")  # read | ask
    made_by: Mapped[uuid.UUID]  # it sees at most what this person may see
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
