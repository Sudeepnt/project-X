"""Keys for programs that run somewhere else.

A key stands for the person who made it, and never for more: their departments, their role, and only as long as they
are still in the business. It also stands for less. Whoever made it, a key is never an admin: no pay, no staff
records, nothing the owner and admins keep to themselves. It opens the ontology address of one business and nothing
else, runs out, and can be taken back at once. A key that may ask for actions gets cards that wait for a person, the
same as anyone.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, Unauthorized, ValidationFailed
from projectx.kernel.ids import token_urlsafe
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.identity.models import User
from projectx.spine.identity.security import hash_token, throttle
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.ontology.models import CAN, SdkKey

STARTS = "pxk_"
DAYS = (7, 30, 90, 365)
MOST = 20  # working keys at a time for one business
A_MINUTE = 600  # requests with one key


class SdkKeyChanged(EventData):
    key_id: str
    status: str
    can: str


register_event("spine.sdk.key_changed", "A key for a program was made or taken back", SdkKeyChanged)


@dataclass(frozen=True)
class Holder:
    """Whoever is calling with a key: the person it stands for, and what it may do."""

    user: User
    key_id: uuid.UUID
    can: str


def working() -> Any:
    return SdkKey.revoked_at.is_(None) & (SdkKey.expires_at > func.now())


async def make(
    session: AsyncSession, business_id: uuid.UUID, user: User, *, name: str, can: str, days: int
) -> tuple[SdkKey, str]:
    """A new key, and the only time its text is ever known."""
    if can not in CAN or days not in DAYS:
        raise ValidationFailed("Pick what the key may do and how long it lasts from the lists")
    if not name.strip():
        raise ValidationFailed("Say what the key is for")
    held = await session.scalar(select(func.count()).select_from(SdkKey).where(working()))
    if int(held or 0) >= MOST:
        raise ValidationFailed(f"There are {MOST} working keys already. Take back one that isn't used.")
    token = STARTS + token_urlsafe(32)
    key = SdkKey(
        business_id=business_id,
        name=name.strip()[:80],
        ending=token[-4:],
        token_hash=hash_token(token),
        can=can,
        made_by=user.id,
        expires_at=utcnow() + timedelta(days=days),
    )
    session.add(key)
    await session.flush()
    await _record(session, key, "made", user.id)
    return key, token


async def take_back(session: AsyncSession, key_id: uuid.UUID, user_id: uuid.UUID) -> SdkKey:
    key = await session.get(SdkKey, key_id, with_for_update=True)
    if key is None:
        raise NotFound("Key not found")
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        await _record(session, key, "taken_back", user_id)
    return key


async def _record(session: AsyncSession, key: SdkKey, status: str, user_id: uuid.UUID) -> None:
    await append(
        session,
        business_id=key.business_id,
        type="spine.sdk.key_changed",
        actor=Actor.user(user_id),
        subject=("sdk_key", key.id),
        data={"key_id": str(key.id), "status": status, "can": key.can},
    )


async def listing(session: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(SdkKey, User.name).join(User, User.id == SdkKey.made_by, isouter=True).order_by(SdkKey.id.desc())
        )
    ).all()
    return [view(key, name) for key, name in rows]


def view(key: SdkKey, made_by: str | None) -> dict[str, Any]:
    return {
        "id": str(key.id),
        "name": key.name,
        "ending": key.ending,
        "can": key.can,
        "made_by": made_by,
        "made_at": key.created_at.isoformat() if key.created_at else utcnow().isoformat(),
        "expires_at": key.expires_at.isoformat(),
        "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
        "status": "taken_back" if key.revoked_at else "ran_out" if key.expires_at <= utcnow() else "working",
    }


async def holder(services: Services, business_id: uuid.UUID, token: str) -> Holder:
    """Who a key stands for. The business comes from the address, so the row rules hold for this lookup too, and a
    key of one business is simply not found at another's address."""
    async with services.db.tenant(business_id) as session:
        found = (
            await session.execute(
                select(SdkKey, User)
                .join(User, User.id == SdkKey.made_by)
                .where(
                    SdkKey.business_id == business_id,
                    SdkKey.token_hash == hash_token(token),
                    working(),
                    User.is_active.is_(True),
                )
            )
        ).first()
        if found is None:
            raise Unauthorized("This key doesn't work: it isn't known here, it ran out, or it was taken back.")
        key, user = found
        now = utcnow()
        if key.last_used_at is None or now - key.last_used_at > timedelta(minutes=1):
            key.last_used_at = now
        out = Holder(user, key.id, key.can)
    async with services.db.session() as session:  # by itself, so requests with the same key don't wait for each other
        await throttle(session, f"sdk:{out.key_id}", limit=A_MINUTE, window=timedelta(minutes=1))
    return out
