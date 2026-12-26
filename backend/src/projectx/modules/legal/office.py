"""What the Office screen reads and changes beside the packs in `admin.py`: a person's name next to their id, the
answer a card got, and the corrections a person makes by hand (a new owner for a laptop, an account someone already
has, a document filed in the wrong folder or past the date it must be kept)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.pagination import decode_cursor, encode_cursor
from projectx.kernel.time import today_in, utcnow
from projectx.modules.legal import admin
from projectx.modules.legal import service as legal
from projectx.modules.legal.models import Access, Asset
from projectx.services import Services
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.events import register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business

register_event("admin.document.deleted", "A person deleted a document that no longer had to be kept", admin.AdminEvent)

FOLDERS = (*(name for name, _, _ in admin.FOLDERS), "other")


def iso(ts: datetime | date | None) -> str | None:
    return ts.isoformat() if ts else None


async def answers(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Where each card stands, so a request that was answered no does not look as if it still waits."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await session.execute(select(Decision.id, Decision.status).where(Decision.id.in_(wanted)))
    return {row[0]: row[1] for row in rows.all()}


async def people(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, Any]:
    from projectx.modules.people.models import Employee

    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {e.id: e for e in (await session.execute(select(Employee).where(Employee.id.in_(wanted)))).scalars()}


def _answer(row: Any, found: dict[uuid.UUID, str]) -> dict[str, Any]:
    return {
        "decision_id": str(row.decision_id) if row.decision_id else None,
        "decision_status": found.get(row.decision_id) if row.decision_id else None,
    }


# ---------------------------------------------------------------- equipment and software


async def assets_view(session: AsyncSession, rows: list[Asset]) -> list[dict[str, Any]]:
    who = await people(session, (a.owner_employee_id for a in rows))
    out = []
    for a in rows:
        owner = who.get(a.owner_employee_id) if a.owner_employee_id else None
        out.append(
            {
                **legal.asset_view(a),
                "owner_name": owner.name if owner else None,
                "owner_left": owner is not None and owner.status in ("leaving", "left"),
            }
        )
    return out


async def change_asset(session: AsyncSession, business: Business, asset_id: uuid.UUID, fields: dict[str, Any]) -> Asset:
    """A person corrects the list: a new renewal date, a new owner, a price that changed, or it was cancelled."""
    a = await session.get(Asset, asset_id, with_for_update=True)
    if a is None:
        raise NotFound("That item isn't on the list")
    owner = fields.get("owner_employee_id")
    if owner is not None and owner not in await people(session, [owner]):
        raise NotFound("Person not found")
    for key, value in fields.items():
        setattr(a, key, value)
    if fields.get("status") == "cancelled":
        open_reviews = await session.execute(
            select(admin.SeatReview)
            .where(admin.SeatReview.asset_id == a.id, admin.SeatReview.status == "open")
            .with_for_update()
        )
        for r in open_reviews.scalars():
            r.status, r.new_seats, r.saved_minor = "done", 0, a.cost_minor
            if r.decision_id is not None:
                await decisions.cancel(session, business.id, r.decision_id, reason="It was cancelled")
    await session.flush()
    return a


async def seat_reviews(session: AsyncSession) -> list[dict[str, Any]]:
    rows = list(
        (
            await session.execute(
                select(admin.SeatReview, Asset)
                .outerjoin(Asset, Asset.id == admin.SeatReview.asset_id)
                .order_by(admin.SeatReview.renews_on.desc(), admin.SeatReview.id)
            )
        ).all()
    )
    found = await answers(session, (r.decision_id for r, _ in rows))
    return [
        {
            "id": str(r.id),
            "asset_id": str(r.asset_id),
            "asset_name": a.name if a else None,
            "currency": a.currency if a else None,
            "billing": a.billing if a else None,
            "renews_on": r.renews_on.isoformat(),
            "seats_paid": r.seats_paid,
            "seats_used": r.seats_used,
            "saving_minor": r.saving_minor,
            "status": r.status,
            "new_seats": r.new_seats,
            "saved_minor": r.saved_minor,
            **_answer(r, found),
        }
        for r, a in rows
    ]


# ---------------------------------------------------------------- who has access to what


async def access_page(session: AsyncSession, size: int, cursor: str | None) -> tuple[list[Access], str | None]:
    stmt = select(Access).order_by(Access.created_at.desc(), Access.id.desc()).limit(size + 1)
    if cursor:
        stmt = stmt.where(tuple_(Access.created_at, Access.id) < decode_cursor(cursor))
    rows = list((await session.execute(stmt)).scalars())
    more = len(rows) > size
    rows = rows[:size]
    return rows, encode_cursor(rows[-1].created_at, rows[-1].id) if more else None


async def access_view(session: AsyncSession, business: Business, rows: list[Access]) -> list[dict[str, Any]]:
    who = await people(session, (a.employee_id for a in rows))
    found = await answers(session, (a.decision_id for a in rows))
    today = today_in(business.timezone)
    out = []
    for a in rows:
        e = who.get(a.employee_id)
        gone = e is not None and (e.status == "left" or (e.end_date is not None and e.end_date < today))
        out.append(
            {
                "id": str(a.id),
                "employee_id": str(a.employee_id),
                "employee_name": e.name if e else None,
                "employee_status": e.status if e else None,
                "last_day": iso(e.end_date) if e else None,
                "system": a.system,
                "status": a.status,
                "granted_at": iso(a.granted_at),
                "revoked_at": iso(a.revoked_at),
                "left_but_still_has_it": gone and a.status in ("granted", "to_revoke"),
                **_answer(a, found),
            }
        )
    return out


async def _access_event(session: AsyncSession, business_id: uuid.UUID, type_: str, a: Access, user: uuid.UUID) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=Actor.user(user),
        subject=("access", a.id),
        data={"access_id": str(a.id), "employee_id": str(a.employee_id), "status": a.status},
    )


async def record_access(
    session: AsyncSession, business: Business, employee_id: uuid.UUID, system: str, user_id: uuid.UUID
) -> Access:
    """Someone already has an account the list doesn't know about. Without this, everyone who joined before the list
    existed is missing from it, and seats they use look unused."""
    if employee_id not in await people(session, [employee_id]):
        raise NotFound("Person not found")
    name = " ".join(system.split())[:80]
    if len(name) < 2:
        raise ValidationFailed("Say what they can get into, for example Email")
    a = await session.scalar(
        select(Access)
        .where(Access.employee_id == employee_id, func.lower(Access.system) == name.lower())
        .with_for_update()
    )
    if a is not None and a.status in ("granted", "to_revoke"):
        raise Conflict("That is already on the list")
    if a is None:
        a = Access(business_id=business.id, employee_id=employee_id, system=name)
        session.add(a)
        await session.flush()
    elif a.decision_id is not None:
        await decisions.cancel(session, business.id, a.decision_id, reason="Already set up")
    a.status, a.granted_at, a.revoked_at, a.decision_id = "granted", utcnow(), None, None
    await session.flush()
    await _access_event(session, business.id, "admin.access.granted", a, user_id)
    return a


async def ask_removal(session: AsyncSession, business: Business, access_id: uuid.UUID, user_id: uuid.UUID) -> Access:
    """Someone should no longer have it: a task for a person to remove it, as when an employee leaves. An account
    that was never set up is simply dropped from the to-do list."""
    a = await session.get(Access, access_id, with_for_update=True)
    if a is None:
        raise NotFound("That access isn't on the list")
    if a.status == "revoked":
        raise Conflict("That access was already removed")
    card = (await answers(session, [a.decision_id])).get(a.decision_id) if a.decision_id else None
    if a.status == "to_grant":
        if a.decision_id is not None and card == "pending":
            await decisions.cancel(session, business.id, a.decision_id, reason="No longer needed")
        a.status, a.revoked_at = "revoked", utcnow()
        await _access_event(session, business.id, "admin.access.revoked", a, user_id)
        return a
    if a.status == "to_revoke" and card in ("pending", "approved", "executing", "done"):
        return a  # the task is already waiting, or was ticked a moment ago
    e = (await people(session, [a.employee_id])).get(a.employee_id)
    a.status = "to_revoke"
    outcome = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=legal.REVOKE.key,
            title=f"Remove {a.system} for {e.name if e else 'someone'}",
            payload={"access_id": str(a.id)},
            subject=("access", a.id),
            requested_by=f"user:{user_id}",
            priority=15,
        ),
    )
    a.decision_id = outcome.decision_id
    await session.flush()
    return a


# ---------------------------------------------------------------- buying and trips


async def purchases_view(session: AsyncSession, rows: list[admin.PurchaseRequest]) -> list[dict[str, Any]]:
    from projectx.spine.identity.models import User

    found = await answers(session, (r.decision_id for r in rows))
    ids = {r.requested_by for r in rows if r.requested_by}
    names = (
        {row[0]: row[1] for row in (await session.execute(select(User.id, User.name).where(User.id.in_(ids)))).all()}
        if ids
        else {}
    )
    return [
        {
            "id": str(r.id),
            "item": r.item,
            "reason": r.reason,
            "kind": r.kind,
            "currency": r.currency,
            "requested_by": names.get(r.requested_by) if r.requested_by else None,
            "created_at": iso(r.created_at),
            "status": r.status,
            "quotes": r.quotes,
            "chosen": r.chosen,
            "bill_id": str(r.bill_id) if r.bill_id else None,
            "asset_id": str(r.asset_id) if r.asset_id else None,
            **_answer(r, found),
        }
        for r in rows
    ]


async def trips_view(session: AsyncSession, rows: list[admin.Trip]) -> list[dict[str, Any]]:
    who = await people(session, (t.employee_id for t in rows))
    found = await answers(session, (t.decision_id for t in rows))
    return [
        {
            "id": str(t.id),
            "employee_id": str(t.employee_id),
            "employee_name": who[t.employee_id].name if t.employee_id in who else None,
            "destination": t.destination,
            "purpose": t.purpose,
            "start_date": t.start_date.isoformat(),
            "end_date": t.end_date.isoformat(),
            "currency": t.currency,
            "status": t.status,
            "budget_minor": t.budget_minor,
            "spent_minor": t.spent_minor,
            **_answer(t, found),
        }
        for t in rows
    ]


# ---------------------------------------------------------------- documents


def document_view(services: Services, d: admin.Document) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "title": d.title,
        "folder": d.folder,
        "date": d.document_date.isoformat(),
        "keep_until": iso(d.keep_until),
        "size": d.size,
        "status": d.status,
        "download": services.blobs.signed_url(d.blob_key, ttl_s=600),
    }


async def documents_page(
    session: AsyncSession, *, q: str, folder: str | None, status: str | None, size: int, cursor: str | None
) -> tuple[list[admin.Document], str | None]:
    """The newest document date first; the words typed match any part of the name."""
    D = admin.Document
    stmt = select(D).order_by(D.document_date.desc(), D.id.desc()).limit(size + 1)
    words = [w for w in q.lower().split() if len(w) > 1][:6]
    if words:
        stmt = stmt.where(or_(*[func.lower(D.title).contains(w, autoescape=True) for w in words]))
    if folder:
        stmt = stmt.where(D.folder == folder)
    if status:
        stmt = stmt.where(D.status == status)
    if cursor:
        ts, last = decode_cursor(cursor)
        stmt = stmt.where(tuple_(D.document_date, D.id) < (ts.date(), last))
    rows = list((await session.execute(stmt)).scalars())
    more = len(rows) > size
    rows = rows[:size]
    if not more:
        return rows, None
    return rows, encode_cursor(datetime.combine(rows[-1].document_date, time.min, tzinfo=UTC), rows[-1].id)


async def change_document(
    session: AsyncSession, business: Business, document_id: uuid.UUID, fields: dict[str, Any]
) -> admin.Document:
    """Filed by its words, so sometimes filed wrongly: a person corrects the name, the folder or how long it is kept."""
    d = await session.get(admin.Document, document_id, with_for_update=True)
    if d is None:
        raise NotFound("Document not found")
    for key, value in fields.items():
        setattr(d, key, value)
    if "keep_until" in fields:
        over = d.keep_until is not None and d.keep_until < today_in(business.timezone)
        d.status = "review" if over else "filed"
    await session.flush()
    return d


async def delete_document(
    services: Services, session: AsyncSession, business: Business, document_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    d = await session.get(admin.Document, document_id, with_for_update=True)
    if d is None:
        raise NotFound("Document not found")
    if d.keep_until is not None and d.keep_until >= today_in(business.timezone):
        raise Conflict(
            f"This has to be kept until {d.keep_until.day} {d.keep_until:%B %Y}. "
            "If that date is wrong, change it first."
        )
    key, folder = d.blob_key, d.folder
    await session.delete(d)
    await session.flush()
    await append(
        session,
        business_id=business.id,
        type="admin.document.deleted",
        actor=Actor.user(user_id),
        subject=("document", document_id),
        data={"ref_id": str(document_id), "status": folder, "amount_minor": None},
    )
    await services.blobs.delete(key)


# ---------------------------------------------------------------- one record by its id


async def record(
    services: Services, session: AsyncSession, business: Business, record_id: uuid.UUID, *, may_admin: bool
) -> dict[str, Any]:
    """One thing the office keeps track of, whatever it is: a notification or a card names it by id alone. What only
    an admin may see in the lists (who has access, backups) stays that way here."""
    a = await session.get(Asset, record_id)
    if a is not None:
        return {"kind": "asset", "record": (await assets_view(session, [a]))[0]}
    p = await session.get(admin.PurchaseRequest, record_id)
    if p is not None:
        return {"kind": "purchase_request", "record": (await purchases_view(session, [p]))[0]}
    t = await session.get(admin.Trip, record_id)
    if t is not None:
        return {"kind": "trip", "record": (await trips_view(session, [t]))[0]}
    d = await session.get(admin.Document, record_id)
    if d is not None:
        return {"kind": "document", "record": document_view(services, d)}
    if may_admin:
        x = await session.get(Access, record_id)
        if x is not None:
            return {"kind": "access", "record": (await access_view(session, business, [x]))[0]}
        if await session.get(admin.Backup, record_id) is not None:
            return {"kind": "backup", "record": {"id": str(record_id)}}
    raise NotFound("That isn't on any of the office lists")
