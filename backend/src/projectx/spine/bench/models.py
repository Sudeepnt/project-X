"""Human help: the people who step in when an agent needs a person, and the prepaid wallet that pays for ours.

Agents and people work together from the first day. When the work needs a person (an approval, a choice, a draft
to finalise, a job the agent can't finish), it becomes a help item. Whoever the founder picks handles it: the
founder, someone on their team, or a Project X operator. Operator touches cost a few cents each, taken from a
prepaid wallet that the founder tops up, so the founder's bank is never charged for each small touch.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin

# Who handles the work: the founder, a named person in the business, or a Project X operator.
HANDLERS = ("founder", "team", "projectx")
# open: waiting for its handler · claimed: an operator has it in hand · done · cancelled
STATUSES = ("open", "claimed", "done", "cancelled")
# approve / choose / do come from decision cards; finalise and take_over come from agents; ask from the founder.
# answer: a customer's question without a draft to approve, to be answered by whoever gets it.
KINDS = ("approve", "choose", "do", "second_approval", "finalise", "take_over", "ask", "answer")
WALLET_ENTRY_KINDS = ("topup", "hold", "release", "charge", "refund", "adjust")


class HelpItem(IdMixin, TenantMixin, TimestampMixin, Base):
    """One place where the work needs a person, and who handled it, how long it took and what it cost."""

    __tablename__ = "help_items"
    __table_args__ = (
        Index("ix_help_items_open", "business_id", "status", "handler"),
        Index("ix_help_items_decision", "business_id", "decision_id"),
    )

    source: Mapped[str] = mapped_column(String(20))  # decision | agent | founder
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    details: Mapped[str] = mapped_column(Text, default="")
    pack: Mapped[str | None] = mapped_column(String(60))
    action_type: Mapped[str | None] = mapped_column(String(100))
    decision_id: Mapped[uuid.UUID | None]
    # The record it is about, when there is one ("ticket", id): whoever has the item in hand sees that record.
    subject_type: Mapped[str | None] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID | None]
    due_at: Mapped[datetime | None]  # when it is wanted, for work without a decision card (the card has its own time)
    priority: Mapped[int] = mapped_column(SmallInteger, default=50)
    handler: Mapped[str] = mapped_column(String(12), default="founder")
    assignee_id: Mapped[uuid.UUID | None]  # the team member, or the operator who claimed it
    routed_by: Mapped[str] = mapped_column(
        String(20), default="default"
    )  # default | rule | founder | wallet_empty | when_paid
    status: Mapped[str] = mapped_column(String(12), default="open")
    returned_reason: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime | None]  # when its current handler first opened it
    finished_at: Mapped[datetime | None]
    finished_by: Mapped[uuid.UUID | None]
    finished_as: Mapped[str | None] = mapped_column(String(12))  # founder | team | projectx (who really did it)
    outcome: Mapped[str | None] = mapped_column(String(20))
    handled_seconds: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)
    charge_minor: Mapped[int] = mapped_column(Integer, default=0)
    included_in: Mapped[str | None] = mapped_column(String(7))  # the month (YYYY-MM) whose included check pays for it
    currency: Mapped[str | None] = mapped_column(String(3))


class HelpRule(IdMixin, TenantMixin, TimestampMixin, Base):
    """The founder's standing answer: "always send this kind of work to ...". Scope is an action type, a pack or *."""

    __tablename__ = "help_rules"
    __table_args__ = (Index("uq_help_rules_scope", "business_id", "scope", unique=True),)

    scope: Mapped[str] = mapped_column(String(100))
    handler: Mapped[str] = mapped_column(String(12))
    assignee_id: Mapped[uuid.UUID | None]
    set_by: Mapped[uuid.UUID | None]


class Wallet(TimestampMixin, Base):
    """Prepaid money for Project X human help. A hold is set aside when an operator gets an item and becomes a
    charge when they finish it; if they hand it back, or the founder does it first, the hold is released."""

    __tablename__ = "help_wallets"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    balance_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    held_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    touch_price_minor: Mapped[int] = mapped_column(Integer, default=0)  # fixed at the last top-up
    low_warned: Mapped[bool] = mapped_column(default=False)


class WalletEntry(IdMixin, TenantMixin, Base):
    """Every movement of the wallet, append-only, with the balance after it."""

    __tablename__ = "help_wallet_entries"
    __table_args__ = (
        Index("ix_help_wallet_entries_time", "business_id", "created_at"),
        Index("uq_help_wallet_entries_ref", "business_id", "provider_ref", unique=True),
    )

    kind: Mapped[str] = mapped_column(String(12))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    balance_after: Mapped[int] = mapped_column(BigInteger)
    held_after: Mapped[int] = mapped_column(BigInteger)
    item_id: Mapped[uuid.UUID | None]
    provider_ref: Mapped[str | None] = mapped_column(String(120))  # the payment id of a top-up: never credited twice
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Operator(IdMixin, TimestampMixin, Base):
    """A Project X person who runs the help queues of the businesses assigned to them. Platform-wide."""

    __tablename__ = "bench_operators"
    __table_args__ = (Index("uq_bench_operators_user", "user_id", unique=True),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    display_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | paused
    capacity: Mapped[int] = mapped_column(SmallInteger, default=10)  # businesses as primary operator
    # Departments whose quality they own as the specialist: they write the SOPs of its packs (spine/sops.py).
    modules: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")


class OperatorAssignment(Base):
    """Each business gets a named operator and a named backup."""

    __tablename__ = "bench_assignments"

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(8), primary_key=True)  # primary | backup
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bench_operators.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class BenchQueueItem(Base):
    """What an operator may see before opening an item: which business, pack and kind, and how long it has waited.
    Never the work itself."""

    __tablename__ = "bench_queue"
    __table_args__ = (Index("ix_bench_queue_open", "status", "created_at"),)

    item_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    pack: Mapped[str | None] = mapped_column(String(60))
    priority: Mapped[int] = mapped_column(SmallInteger, default=50)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | claimed | closed
    operator_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    due_at: Mapped[datetime | None]  # when the work is wanted by, or its card runs out
    claimed_at: Mapped[datetime | None]
    # The operator's scorecard reads these numbers, so it never has to open a business's records.
    closed_at: Mapped[datetime | None]
    outcome: Mapped[str | None] = mapped_column(String(12))  # done | returned | withdrawn
    handled_seconds: Mapped[int] = mapped_column(Integer, default=0)
    later_undone: Mapped[bool] = mapped_column(default=False)  # what they approved was reversed afterwards
    # Hand work that left something for the SOP (spine/sops.py).
    left_note: Mapped[bool] = mapped_column(default=False, server_default="false")
