from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class AppConnection(IdMixin, TenantMixin, TimestampMixin, Base):
    """One connected account of one app (a business may connect two Google accounts, say). Tokens and keys are in
    the vault; `settings` holds only what is safe to show."""

    __tablename__ = "app_connections"
    __table_args__ = (Index("uq_app_connections_account", "business_id", "app", "account", unique=True),)

    app: Mapped[str] = mapped_column(String(40))
    account: Mapped[str] = mapped_column(String(200), default="")  # the connected account's address or name
    secret_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(12), default="connected")  # connected | error | revoked
    ai_access: Mapped[str] = mapped_column(String(10), default="read")  # off | read | write (writes need approval)
    scopes: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    connected_by: Mapped[uuid.UUID | None]
    last_error: Mapped[str | None] = mapped_column(Text)
    last_used_at: Mapped[datetime | None]


class AppOAuthClient(IdMixin, TenantMixin, TimestampMixin, Base):
    """A business's own OAuth app for a provider, used instead of the platform's (its secret is in the vault)."""

    __tablename__ = "app_oauth_clients"
    __table_args__ = (Index("uq_app_oauth_clients_provider", "business_id", "provider", unique=True),)

    provider: Mapped[str] = mapped_column(String(30))
    client_id: Mapped[str] = mapped_column(String(300))
    secret_id: Mapped[uuid.UUID]
