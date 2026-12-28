"""What contracts, legal and the office have going on now and next, for the live view."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.modules.legal.admin import PurchaseRequest, SeatReview, Trip
from projectx.modules.legal.drafting import IpAsset, SignatureRequest, Signer
from projectx.modules.legal.models import Access, Asset, Contract, Obligation
from projectx.modules.people.models import Employee
from projectx.spine.brain.words import count
from projectx.spine.modules import WorkItem

EACH = 12
SOON = timedelta(days=30)
LATER = timedelta(days=60)


async def at_work(session: AsyncSession, business_id: uuid.UUID, now: datetime, private: bool) -> list[WorkItem]:
    out: list[WorkItem] = []
    today = now.date()
    signing = await session.execute(
        select(SignatureRequest, Contract.title, Contract.kind, func.count(Signer.id), func.count(Signer.signed_at))
        .join(Contract, Contract.id == SignatureRequest.contract_id)
        .outerjoin(Signer, Signer.request_id == SignatureRequest.id)
        .where(
            SignatureRequest.business_id == business_id,
            SignatureRequest.status == "sent",
            *(() if private else (Contract.kind != "employment",)),
        )
        .group_by(SignatureRequest.id, Contract.title, Contract.kind)
        .order_by(SignatureRequest.created_at)
        .limit(EACH)
    )
    for request, title, _kind, of, signed in signing.tuples():
        out.append(
            WorkItem(
                key=f"signature:{request.id}",
                agent="legal.esign",
                title=title,
                plain="A contract out for signature",
                step=f"{signed} of {count(of, 'person has', 'people have')} signed",
                waits=True,
                at=request.updated_at,
                done=signed,
                of=of or None,
            )
        )
    ends = await session.execute(
        select(Contract)
        .where(
            Contract.business_id == business_id,
            Contract.status == "active",
            Contract.end_date.is_not(None),
            Contract.end_date < today + LATER,
            *(() if private else (Contract.kind != "employment",)),
        )
        .order_by(Contract.end_date)
        .limit(EACH)
    )
    for c in ends.scalars():
        out.append(
            WorkItem(
                key=f"contract:{c.id}",
                agent="legal.contracts",
                title=c.title,
                plain="A contract that ends soon",
                step="Rolls over by itself unless you say no" if c.auto_renews else "Ends unless it is renewed",
                column="next",
                at=c.end_date,
                when="due",
            )
        )
    promises = await session.execute(
        select(Obligation, Contract.title)
        .join(Contract, Contract.id == Obligation.contract_id)
        .where(
            Obligation.business_id == business_id,
            Obligation.due_date >= today,
            Obligation.due_date < today + SOON,
            *(() if private else (Contract.kind != "employment",)),
        )
        .order_by(Obligation.due_date)
        .limit(EACH)
    )
    for promise, title in promises.tuples():
        out.append(
            WorkItem(
                key=f"obligation:{promise.id}",
                agent="legal.contracts",
                title=promise.text[:160],
                plain="A promise in a contract",
                step=title,
                private_step=True,
                column="next",
                at=promise.due_date,
                when="due",
            )
        )
    for ip in await session.scalars(
        select(IpAsset)
        .where(
            IpAsset.business_id == business_id,
            IpAsset.status != "lapsed",
            IpAsset.renewal_due.is_not(None),
            IpAsset.renewal_due < today + LATER,
        )
        .order_by(IpAsset.renewal_due)
        .limit(EACH)
    ):
        assert ip.renewal_due is not None
        out.append(
            WorkItem(
                key=f"ip:{ip.id}",
                agent="legal.ip",
                title=f"{ip.name} ({ip.kind})",
                plain="A trademark or domain to renew",
                step="To be renewed",
                column="next",
                at=ip.renewal_due,
                when="due",
                late=ip.renewal_due < today,
            )
        )
    accounts = await session.execute(
        select(Access, Employee.name)
        .join(Employee, Employee.id == Access.employee_id)
        .where(Access.business_id == business_id, Access.status.in_(("to_grant", "to_revoke")))
        .order_by(Access.updated_at)
        .limit(EACH)
    )
    for access, name in accounts.tuples():
        out.append(
            WorkItem(
                key=f"access:{access.id}",
                agent="admin.tasks",
                title=f"{access.system} for {name}",
                plain="Someone's account",
                step="To be set up" if access.status == "to_grant" else "To be removed",
                column="next",
                at=access.updated_at,
                late=access.status == "to_revoke",
            )
        )
    seats = await session.execute(
        select(SeatReview, Asset.name)
        .join(Asset, Asset.id == SeatReview.asset_id)
        .where(SeatReview.business_id == business_id, SeatReview.status == "open")
        .order_by(SeatReview.renews_on)
        .limit(EACH)
    )
    for review, name in seats.tuples():
        out.append(
            WorkItem(
                key=f"seats:{review.id}",
                agent="admin.subscriptions",
                title=f"{name}: {count(max(review.seats_paid - review.seats_used, 0), 'seat', 'seats')} nobody uses",
                plain="Software seats nobody uses",
                step="To be cut before it renews",
                column="next",
                at=review.renews_on,
                when="due",
            )
        )
    for purchase in await session.scalars(
        select(PurchaseRequest)
        .where(PurchaseRequest.business_id == business_id, PurchaseRequest.status == "quoting")
        .order_by(PurchaseRequest.created_at)
        .limit(EACH)
    ):
        out.append(
            WorkItem(
                key=f"purchase:{purchase.id}",
                agent="admin.procurement",
                title=purchase.item,
                plain="Something to buy",
                step=f"{count(len(purchase.quotes), 'price', 'prices')} in so far",
                waits=True,
                at=purchase.created_at,
            )
        )
    trips = await session.execute(
        select(Trip, Employee.name)
        .join(Employee, Employee.id == Trip.employee_id)
        .where(Trip.business_id == business_id, Trip.status == "approved", Trip.end_date >= today)
        .order_by(Trip.start_date)
        .limit(EACH)
    )
    for trip, name in trips.tuples():
        away = trip.start_date <= today
        out.append(
            WorkItem(
                key=f"trip:{trip.id}",
                agent="admin.travel",
                title=f"{name} to {trip.destination}",
                plain="A trip",
                step="On the way" if away else "Coming up",
                column="working" if away else "next",
                at=trip.end_date if away else trip.start_date,
                when="due" if away else "starts",
            )
        )
    return out
