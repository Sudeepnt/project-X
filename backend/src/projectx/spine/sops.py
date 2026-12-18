"""How each pack's work is done, written down (founder's mandate: a module specialist "owns a module's quality; writes
and fixes the SOPs", and "every hour of hand work leaves an SOP, template, test or code").

Three layers, the closest one wins:

1. Built in: the pack's playbook in code, the same for everyone.
2. The specialist's: a Project X person who owns the department writes a new version of the steps for every business,
   from the quality numbers and from what operators noted after doing the work by hand.
3. The business's own: the founder's way of doing it, for this business only.

Agents read the steps in force, and the lessons the founder approved, before every piece of model work for that pack
(`house_rules`, added by the gateway), and operators see them with the item they work on. A new version makes the pack
earn its independence again: its actions drop one level, as for any new pack version.

What an operator notes is stripped of names, addresses and numbers before it leaves the business.
"""

from __future__ import annotations

import re
import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import Index, Integer, String, Text, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Forbidden, NotFound, ValidationFailed
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.spine.bench.models import Operator

MAX_STEPS, MAX_STEP = 30, 500

# The model work each pack's steps apply to. A task that isn't here plans, sorts or explains for the platform itself.
TASK_PACK = {
    "ops.triage": "ops.support",
    "ops.answer": "ops.support",
    "gtm.inbox.triage": "gtm.inbox",
    "gtm.brand.draft": "gtm.brand",
    "gtm.content.write": "gtm.publisher",
    "gtm.content.adapt": "gtm.publisher",
    "gtm.content.repurpose": "gtm.publisher",
    "legal.obligations": "legal.contracts",
    "product.site_advanced": "product.website",
}


class Sop(IdMixin, TimestampMixin, Base):
    """A specialist's version of a pack's steps, for every business. Platform-wide: no business's details in it."""

    __tablename__ = "sops"
    __table_args__ = (Index("uq_sops_version", "pack", "version", unique=True),)

    pack: Mapped[str] = mapped_column(String(60))
    version: Mapped[int] = mapped_column(Integer)
    steps: Mapped[list[Any]] = mapped_column(default=list)
    change: Mapped[str] = mapped_column(Text, default="")  # what is different and why
    written_by: Mapped[uuid.UUID]


class BusinessSop(IdMixin, TenantMixin, TimestampMixin, Base):
    """A business's own steps for a pack. No steps: that version went back to the standard ones."""

    __tablename__ = "business_sops"
    __table_args__ = (Index("uq_business_sops_version", "business_id", "pack", "version", unique=True),)

    pack: Mapped[str] = mapped_column(String(60))
    version: Mapped[int] = mapped_column(Integer)
    steps: Mapped[list[Any]] = mapped_column(default=list)
    change: Mapped[str] = mapped_column(Text, default="")
    written_by: Mapped[uuid.UUID]


class SopNote(IdMixin, TimestampMixin, Base):
    """What someone learned doing a pack's work by hand, waiting for its specialist."""

    __tablename__ = "sop_notes"
    __table_args__ = (Index("ix_sop_notes_waiting", "pack", "used_in"),)

    pack: Mapped[str] = mapped_column(String(60))
    text: Mapped[str] = mapped_column(Text)
    operator_id: Mapped[uuid.UUID]
    seconds: Mapped[int] = mapped_column(Integer, default=0)  # how long the hand work took
    used_in: Mapped[uuid.UUID | None]  # the version it went into


class SopChanged(EventData):
    pack: str
    version: int
    steps: int


register_event("spine.sop.changed", "A business changed how one pack's work is done", SopChanged)


def _clean(pack: str, steps: list[str], *, empty_ok: bool = False) -> list[str]:
    from projectx.spine.packs.registry import PACKS

    if pack not in PACKS:
        raise NotFound("Unknown pack")
    out = [" ".join(s.split()) for s in steps if s.strip()]
    if not out and not empty_ok:
        raise ValidationFailed("Write at least one step")
    if len(out) > MAX_STEPS or any(len(s) > MAX_STEP for s in out):
        raise ValidationFailed(f"At most {MAX_STEPS} steps of {MAX_STEP} characters")
    return out


async def _latest[T: (Sop, BusinessSop)](session: AsyncSession, model: type[T], pack: str) -> T | None:
    row: T | None = await session.scalar(
        select(model).where(model.pack == pack).order_by(model.version.desc()).limit(1)
    )
    return row


async def in_force(session: AsyncSession, pack: str) -> dict[str, Any]:
    """The steps that apply to the business this session belongs to."""
    from projectx.spine.packs.registry import PACKS

    own = await _latest(session, BusinessSop, pack)
    if own is not None and own.steps:
        return {"by": "business", "version": own.version, "steps": list(own.steps)}
    written = await _latest(session, Sop, pack)
    if written is not None:
        return {"by": "specialist", "version": written.version, "steps": list(written.steps)}
    return {"by": "built in", "version": 0, "steps": list(PACKS[pack].playbook)}


async def versions(session: AsyncSession) -> dict[str, str]:
    """Per pack with written steps: a mark that changes whenever they do, for the pack's version."""
    marks: dict[str, str] = {}
    models: tuple[tuple[str, type[Sop] | type[BusinessSop]], ...] = (("s", Sop), ("b", BusinessSop))
    for letter, model in models:
        for pack, version in await session.execute(select(model.pack, func.max(model.version)).group_by(model.pack)):
            marks[pack] = f"{marks.get(pack, '')}+{letter}{version}"
    return marks


async def house_rules(session: AsyncSession, business_id: uuid.UUID, task: str) -> str:
    """What an agent reads before this piece of work: the written steps and the approved lessons. Empty when there is
    nothing beyond the built-in way, which the prompts already follow."""
    from projectx.spine.playbooks import lessons_for

    pack = TASK_PACK.get(task)
    if pack is None:
        return ""
    steps = await in_force(session, pack)
    parts = []
    if steps["by"] != "built in":
        parts.append("How this work is done here:\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(steps["steps"], 1)))
    if lessons := await lessons_for(session, business_id, pack):
        parts.append(lessons)
    return "\n\n".join(parts)


async def write_own(
    session: AsyncSession, business_id: uuid.UUID, pack: str, steps: list[str], change: str, user_id: uuid.UUID
) -> BusinessSop:
    """The founder's own steps for this business; an empty list goes back to the standard ones."""
    clean = _clean(pack, steps, empty_ok=True)
    before = await _latest(session, BusinessSop, pack)
    if before is None and not clean:
        raise ValidationFailed("These are the standard steps already")
    row = BusinessSop(
        business_id=business_id,
        pack=pack,
        version=(before.version if before else 0) + 1,
        steps=clean,
        change=change[:2000],
        written_by=user_id,
    )
    session.add(row)
    await session.flush()
    await append(
        session,
        business_id=business_id,
        type="spine.sop.changed",
        actor=Actor.user(user_id),
        data={"pack": pack, "version": row.version, "steps": len(clean)},
    )
    await _earn_again(session, business_id, pack)
    return row


async def _earn_again(session: AsyncSession, business_id: uuid.UUID, pack: str) -> None:
    from projectx.spine.packs.registry import ship_version

    await ship_version(session, business_id, pack)


# ---------------------------------------------------------------- the specialist's desk


def owns(op: Operator, pack: str) -> bool:
    from projectx.spine.packs.registry import PACKS

    return pack in PACKS and PACKS[pack].module in (op.modules or [])


async def publish(
    session: AsyncSession, op: Operator, pack: str, steps: list[str], change: str, notes: list[uuid.UUID]
) -> Sop:
    """A new version of a pack's steps for every business, and which hand-work notes went into it."""
    if not owns(op, pack):
        raise Forbidden("Only the specialist for this department writes its steps")
    clean = _clean(pack, steps)
    if not change.strip():
        raise ValidationFailed("Say what is different and why")
    before = await _latest(session, Sop, pack)
    row = Sop(
        pack=pack,
        version=(before.version if before else 0) + 1,
        steps=clean,
        change=change[:2000],
        written_by=op.user_id,
    )
    session.add(row)
    await session.flush()
    if notes:
        await session.execute(update(SopNote).where(SopNote.id.in_(notes), SopNote.pack == pack).values(used_in=row.id))
    return row


async def leave_note(
    session: AsyncSession, business_id: uuid.UUID, pack: str, text: str, op: Operator, seconds: int
) -> None:
    """Called inside the business's own session: who it knows by name is only readable there, and is taken out here."""
    from projectx.spine.gateway.own_models import strip

    clean = strip(text.strip(), tuple(await _known_names(session, business_id, text)))[:4000]
    if clean:
        session.add(SopNote(pack=pack, text=clean, operator_id=op.id, seconds=seconds))


async def _known_names(session: AsyncSession, business_id: uuid.UUID, text: str) -> list[str]:
    """The business, its people and its customers, as far as the text names them; longest first."""
    from projectx.spine.identity.models import User
    from projectx.spine.tenancy.models import Business, Membership
    from projectx.spine.twin.models import Contact

    words = {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2}
    found: set[str] = set()
    business = await session.get(Business, business_id)
    if business is not None:
        found.add(business.name)
    team = (
        select(User.name).join(Membership, Membership.user_id == User.id).where(Membership.business_id == business_id)
    )
    for query in (select(Contact.name), select(Contact.company), team):
        for name in (await session.execute(query)).scalars():
            if name and words & set(re.findall(r"\w+", name.lower())):
                found.add(name)
                found |= {part for part in re.findall(r"\w+", name) if len(part) > 2 and part[0].isupper()}
    return sorted(found, key=len, reverse=True)


async def quality(services: Services, packs: list[str]) -> dict[str, dict[str, int]]:
    """Across every business: how often each pack's work went out as drafted, was changed, turned down or undone.
    Counts only; nothing a business wrote is read."""
    from projectx.spine.packs.registry import PACKS
    from projectx.spine.policy.models import AutonomyState
    from projectx.spine.tenancy.models import Business

    of = {a.key: key for key in packs for a in PACKS[key].actions()}
    totals = {key: {"ran": 0, "changed": 0, "turned_down": 0, "undone": 0} for key in packs}
    async with services.db.session() as session:
        ids = (
            (
                await session.execute(
                    select(Business.id).where(Business.status == "active", Business.practice_mode.is_(False))
                )
            )
            .scalars()
            .all()
        )
    for business_id in ids:
        async with services.db.tenant(business_id) as session:
            rows = await session.execute(select(AutonomyState).where(AutonomyState.action_type.in_(of)))
            for s in rows.scalars():
                total = totals[of[s.action_type]]
                total["ran"] += s.total_runs
                total["changed"] += s.total_edits
                total["turned_down"] += s.total_rejections
                total["undone"] += s.total_reversals
    return totals


async def desk(services: Services, op: Operator) -> dict[str, Any]:
    """A specialist's packs: the steps in force, how well they work, and what people learned doing it by hand."""
    from projectx.spine.packs.registry import PACKS

    mine = [key for key, pack in PACKS.items() if pack.module in (op.modules or [])]
    numbers = await quality(services, mine)
    async with services.db.session() as session:
        waiting: dict[str, list[dict[str, Any]]] = {}
        notes = await session.execute(
            select(SopNote).where(SopNote.pack.in_(mine), SopNote.used_in.is_(None)).order_by(SopNote.created_at)
        )
        for n in notes.scalars():
            waiting.setdefault(n.pack, []).append(
                {"id": str(n.id), "text": n.text, "minutes": round(n.seconds / 60, 1), "at": n.created_at.isoformat()}
            )
        items = []
        for key in mine:
            written = await _latest(session, Sop, key)
            items.append(
                {
                    "pack": key,
                    "title": PACKS[key].title,
                    "version": written.version if written else 0,
                    "steps": list(written.steps) if written else list(PACKS[key].playbook),
                    "quality": numbers[key],
                    "notes": waiting.get(key, []),
                }
            )
    trouble = {key: numbers[key]["turned_down"] + numbers[key]["undone"] for key in mine}
    items.sort(key=lambda i: (-len(waiting.get(str(i["pack"]), [])), -trouble[str(i["pack"])]))
    return {"departments": list(op.modules or []), "packs": items}
