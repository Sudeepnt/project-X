"""Browser agent tables: scripts (a playbook for one website) and their runs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin


class BrowserScript(IdMixin, TenantMixin, TimestampMixin, Base):
    """Fixed steps for a website that has no connector (a tax portal, an old supplier system)."""

    __tablename__ = "browser_scripts"

    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    allowed_hosts: Mapped[list[Any]] = mapped_column(default=list)
    steps: Mapped[list[Any]] = mapped_column(default=list)
    read_only: Mapped[bool] = mapped_column(default=False)  # the founder's word that it changes nothing anywhere
    secret_id: Mapped[uuid.UUID | None]  # the vault credential it signs in with; never shown to anyone
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | archived


class BrowserRun(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "browser_runs"

    script_id: Mapped[uuid.UUID]
    decision_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(10), default="waiting")  # waiting|running|done|failed|blocked|shadow
    outputs: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    screenshots: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")  # name -> blob key
    log: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")  # step, action, ok, ms; never values
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
