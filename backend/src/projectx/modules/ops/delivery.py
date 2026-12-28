"""Delivery and operations packs (blueprint §6: "client onboarding; project and task orchestration; quality checks;
time and capacity; contractor and vendor coordination"; graded by delivered on time and in full, rework rate, margin
per job).

- Quality checks. Each business keeps a checklist; with the gate on, a milestone can't be marked delivered until a
  check passes. A failed check sends the task back and counts as rework.
- Time and capacity. Time is logged per person and project. Capacity per week is each person's hours less approved
  leave; planned hours per project are set per week; over-booked weeks are flagged.
- Margin per job. When a project finishes, its margin is worked out in code: invoiced revenue for the deal, less time
  at each person's cost rate, less bills and purchase orders charged to the project.
- Vendors. Purchase orders to vendors are sent only after a person approves (it commits money). Marking one delivered
  books the vendor's bill and proposes paying it; overdue orders are chased.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, String, Text, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.kernel.words import count
from projectx.modules.ops.models import Project, Task
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("ops")
DEFAULT_CHECKLIST = (
    "Matches what was agreed in the brief",
    "Checked by someone other than the maker",
    "Files named, organised and handed over",
)

SEND_PO = register_action(
    ActionType(
        key="ops.send_purchase_order",
        module="ops",
        pack="ops.vendors",
        title="Send a purchase order",
        yes="Approve and send",
        description="Order work or goods from a vendor; it commits money.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        moves_money=True,
    )
)


class QualityCheck(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ops_quality_checks"
    __table_args__ = (Index("ix_ops_qc_task", "business_id", "task_id"),)

    task_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    items: Mapped[list[Any]] = mapped_column(default=list)  # [{item, ok, note}]
    passed: Mapped[bool]
    checked_by: Mapped[uuid.UUID | None]


class TimeEntry(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ops_time_entries"
    __table_args__ = (Index("ix_ops_time_project", "business_id", "project_id", "day"),)

    project_id: Mapped[uuid.UUID]
    employee_id: Mapped[uuid.UUID | None]
    contractor_id: Mapped[uuid.UUID | None]
    day: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    billable: Mapped[bool] = mapped_column(default=True)
    note: Mapped[str] = mapped_column(String(300), default="")


class Allocation(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ops_allocations"
    __table_args__ = (Index("uq_ops_alloc", "business_id", "employee_id", "project_id", "week", unique=True),)

    employee_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    week: Mapped[date] = mapped_column(Date)  # Monday
    hours: Mapped[int] = mapped_column(Integer)


class Vendor(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ops_vendors"

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), default="")
    service: Mapped[str] = mapped_column(String(200), default="")
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(10), default="active")


class PurchaseOrder(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ops_purchase_orders"
    __table_args__ = (Index("uq_ops_po_number", "business_id", "number", unique=True),)

    number: Mapped[str] = mapped_column(String(30))
    vendor_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID | None]
    description: Mapped[str] = mapped_column(Text)
    amount_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    due_on: Mapped[date] = mapped_column(Date)
    # draft | sent | delivered | cancelled
    status: Mapped[str] = mapped_column(String(10), default="draft")
    decision_id: Mapped[uuid.UUID | None]
    bill_id: Mapped[uuid.UUID | None]
    chased_at: Mapped[datetime | None]
    category: Mapped[str] = mapped_column(String(20), default="cost")  # cost | software | other


class JobMargin(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "ops_job_margins"
    __table_args__ = (Index("uq_ops_margin_project", "business_id", "project_id", unique=True),)

    project_id: Mapped[uuid.UUID]
    currency: Mapped[str] = mapped_column(String(3))
    revenue_minor: Mapped[int]
    time_cost_minor: Mapped[int]
    other_cost_minor: Mapped[int]
    margin_minor: Mapped[int]
    margin_bp: Mapped[int | None]
    on_time: Mapped[bool | None]
    rework: Mapped[int] = mapped_column(Integer, default=0)


class OpsEvent(EventData):
    ref_id: str
    status: str
    project_id: str | None = None


for _k, _d in (
    ("ops.quality.passed", "A milestone passed its quality check"),
    ("ops.quality.failed", "A quality check failed; the work goes back (rework)"),
    ("ops.capacity.overbooked", "A person is booked beyond their hours for a week"),
    ("ops.job.costed", "A finished job's margin was worked out from the records"),
    ("ops.po.sent", "A purchase order was sent to a vendor"),
    ("ops.po.delivered", "A vendor delivered; their bill was booked"),
):
    register_event(_k, _d, OpsEvent)


async def _emit(
    session: AsyncSession,
    business_id: uuid.UUID,
    type_: str,
    kind: str,
    ref: uuid.UUID,
    status: str,
    project_id: uuid.UUID | None = None,
) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "status": status, "project_id": str(project_id) if project_id else None},
    )


def _ops_settings(business: Business) -> dict[str, Any]:
    return dict((business.settings or {}).get("ops") or {})


# ---------------------------------------------------------------- quality


def checklist(business: Business) -> list[str]:
    return [str(x) for x in (_ops_settings(business).get("quality_checklist") or DEFAULT_CHECKLIST)]


async def quality_gate(session: AsyncSession, business: Business, task: Task) -> None:
    if not _ops_settings(business).get("quality_gate"):
        return
    last = await session.scalar(
        select(QualityCheck).where(QualityCheck.task_id == task.id).order_by(QualityCheck.created_at.desc()).limit(1)
    )
    if last is None or not last.passed:
        raise Conflict("This milestone needs a passed quality check before it's delivered")


async def check(
    session: AsyncSession,
    business: Business,
    task_id: uuid.UUID,
    results: dict[str, bool],
    notes: dict[str, str],
    user_id: uuid.UUID,
) -> QualityCheck:
    task = await session.get(Task, task_id, with_for_update=True)
    if task is None:
        raise NotFound("Task not found")
    items = checklist(business)
    missing = [i for i in items if i not in results]
    if missing:
        raise ValidationFailed(f"Answer every item: {', '.join(missing)}")
    passed = all(results[i] for i in items)
    qc = QualityCheck(
        business_id=business.id,
        task_id=task.id,
        project_id=task.project_id,
        items=[{"item": i, "ok": results[i], "note": notes.get(i, "")[:300]} for i in items],
        passed=passed,
        checked_by=user_id,
    )
    session.add(qc)
    await session.flush()
    if not passed and task.status == "done":
        task.status, task.done_at = "todo", None  # back it goes
        project = await session.get(Project, task.project_id, with_for_update=True)
        if project is not None and project.status == "done":
            project.status, project.done_at = "active", None  # a job with a step to redo is not finished
    await _emit(
        session,
        business.id,
        "ops.quality.passed" if passed else "ops.quality.failed",
        "task",
        task.id,
        "passed" if passed else "failed",
        task.project_id,
    )
    return qc


# ---------------------------------------------------------------- time and capacity


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


async def log_time(session: AsyncSession, business_id: uuid.UUID, **fields: Any) -> TimeEntry:
    if not (fields.get("employee_id") or fields.get("contractor_id")):
        raise ValidationFailed("Whose time is it?")
    if not 0 < fields["minutes"] <= 24 * 60:
        raise ValidationFailed("Between one minute and a day")
    if await session.get(Project, fields["project_id"]) is None:
        raise NotFound("Project not found")
    from projectx.modules.people.hr import Contractor
    from projectx.modules.people.models import Employee

    if fields.get("employee_id") and await session.get(Employee, fields["employee_id"]) is None:
        raise NotFound("Person not found")
    if fields.get("contractor_id") and await session.get(Contractor, fields["contractor_id"]) is None:
        raise NotFound("Person not found")
    t = TimeEntry(business_id=business_id, **fields)
    session.add(t)
    await session.flush()
    return t


async def capacity(session: AsyncSession, business: Business, week: date) -> list[dict[str, Any]]:
    """Each person's hours this week, less approved leave, against what's planned for them."""
    from projectx.modules.people.models import Employee, LeaveRequest

    week = monday(week)
    end = week + timedelta(days=4)
    hours_default = int(_ops_settings(business).get("weekly_hours", 40))
    out = []
    staff = (
        await session.execute(select(Employee).where(Employee.status.in_(("active", "onboarding", "leaving"))))
    ).scalars()
    plans: dict[uuid.UUID, list[dict[str, Any]]] = {}
    planned_rows = await session.execute(
        select(Allocation.employee_id, Allocation.project_id, Allocation.hours, Project.name)
        .join(Project, Project.id == Allocation.project_id, isouter=True)
        .where(Allocation.week == week, Allocation.hours > 0)
        .order_by(Project.name)
    )
    for employee_id, project_id, hours, name in planned_rows.all():
        plans.setdefault(employee_id, []).append(
            {"project_id": str(project_id), "project_name": name, "hours": int(hours)}
        )
    for e in staff:
        off = 0
        leaves = (
            await session.execute(
                select(LeaveRequest).where(
                    LeaveRequest.employee_id == e.id,
                    LeaveRequest.status == "approved",
                    LeaveRequest.start_date <= end,
                    LeaveRequest.end_date >= week,
                )
            )
        ).scalars()
        for lv in leaves:
            d = max(lv.start_date, week)
            while d <= min(lv.end_date, end):
                off += 1
                d += timedelta(days=1)
        available = max(0, hours_default - off * hours_default // 5)
        planned = int(
            await session.scalar(
                select(func.coalesce(func.sum(Allocation.hours), 0)).where(
                    Allocation.employee_id == e.id, Allocation.week == week
                )
            )
            or 0
        )
        out.append(
            {
                "employee_id": str(e.id),
                "name": e.name,
                "available_hours": available,
                "planned_hours": planned,
                "free_hours": available - planned,
                "overbooked": planned > available,
                "plans": plans.get(e.id, []),
            }
        )
    return out


async def plan_hours(
    session: AsyncSession, business: Business, employee_id: uuid.UUID, project_id: uuid.UUID, week: date, hours: int
) -> dict[str, Any]:
    from sqlalchemy.dialects.postgresql import insert

    if not 0 <= hours <= 80:
        raise ValidationFailed("Between 0 and 80 hours")
    week = monday(week)
    if await session.get(Project, project_id) is None:
        raise NotFound("Project not found")
    if not any(r["employee_id"] == str(employee_id) for r in await capacity(session, business, week)):
        raise NotFound("Person not found")
    await session.execute(
        insert(Allocation)
        .values(
            id=uuid.uuid4(),
            business_id=business.id,
            employee_id=employee_id,
            project_id=project_id,
            week=week,
            hours=hours,
        )
        .on_conflict_do_update(
            index_elements=["business_id", "employee_id", "project_id", "week"], set_={"hours": hours}
        )
    )
    row = next(r for r in await capacity(session, business, week) if r["employee_id"] == str(employee_id))
    if row["overbooked"]:
        await _emit(session, business.id, "ops.capacity.overbooked", "employee", employee_id, week.isoformat())
    return row


# ---------------------------------------------------------------- margin per job


async def _cost_rate(session: AsyncSession, entry: TimeEntry, default_rate: int) -> int:
    """Cost per hour: salary over about 160 hours a month, or the contractor's rate."""
    from projectx.modules.people.hr import Contractor
    from projectx.modules.people.models import Employee

    if entry.employee_id:
        e = await session.get(Employee, entry.employee_id)
        return e.monthly_salary_minor // 160 if e and e.monthly_salary_minor else default_rate
    if entry.contractor_id:
        c = await session.get(Contractor, entry.contractor_id)
        return c.rate_minor if c and c.rate_minor else default_rate
    return default_rate


async def cost_job(session: AsyncSession, business: Business, project: Project, *, record: bool = True) -> JobMargin:
    """Work the job's margin out from the records. `record=False` when a person is only looking at it."""
    from projectx.modules.finance.models import Bill, Invoice

    billed = Invoice.project_id == project.id
    if project.deal_id:
        billed = or_(billed, Invoice.deal_id == project.deal_id)
    revenue = int(
        await session.scalar(
            select(func.coalesce(func.sum(Invoice.subtotal_minor), 0)).where(billed, Invoice.status != "void")
        )
        or 0
    )
    default_rate = int(_ops_settings(business).get("default_cost_per_hour_minor", 0))
    time_cost = 0
    for t in (await session.execute(select(TimeEntry).where(TimeEntry.project_id == project.id))).scalars():
        time_cost += t.minutes * await _cost_rate(session, t, default_rate) // 60
    pos = int(
        await session.scalar(
            select(func.coalesce(func.sum(PurchaseOrder.amount_minor), 0)).where(
                PurchaseOrder.project_id == project.id, PurchaseOrder.status.in_(("sent", "delivered"))
            )
        )
        or 0
    )
    other = int(
        await session.scalar(
            select(func.coalesce(func.sum(Bill.amount_minor), 0)).where(Bill.source_key.like(f"project:{project.id}:%"))
        )
        or 0
    )
    rework = int(
        await session.scalar(
            select(func.count())
            .select_from(QualityCheck)
            .where(QualityCheck.project_id == project.id, QualityCheck.passed.is_(False))
        )
        or 0
    )
    margin = revenue - time_cost - pos - other
    row = await session.scalar(select(JobMargin).where(JobMargin.project_id == project.id))
    if row is None:
        row = JobMargin(
            business_id=business.id,
            project_id=project.id,
            currency=project.currency,
            revenue_minor=0,
            time_cost_minor=0,
            other_cost_minor=0,
            margin_minor=0,
        )
        session.add(row)
    row.revenue_minor, row.time_cost_minor, row.other_cost_minor = revenue, time_cost, pos + other
    row.margin_minor = margin
    row.margin_bp = margin * 10000 // revenue if revenue else None
    row.on_time = (project.done_at.date() <= project.due_on) if project.done_at and project.due_on else None
    row.rework = rework
    await session.flush()
    if record:
        await _emit(session, business.id, "ops.job.costed", "project", project.id, "costed", project.id)
    return row


@on("ops.project.completed", "ops.cost_the_job")
async def on_completed(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        project = await session.get(Project, uuid.UUID(ctx.data["project_id"]))
        business = await session.get(Business, ctx.business_id)
        if project is None or business is None:
            return None
        row = await cost_job(session, business, project)
        return {"margin_minor": row.margin_minor}


# ---------------------------------------------------------------- vendors and purchase orders


async def order(
    session: AsyncSession,
    business: Business,
    *,
    vendor_id: uuid.UUID,
    project_id: uuid.UUID | None,
    description: str,
    amount_minor: int,
    due_on: date,
    category: str = "cost",
) -> PurchaseOrder:
    vendor = await session.get(Vendor, vendor_id)
    if vendor is None or vendor.status != "active":
        raise NotFound("Vendor not found")
    if amount_minor <= 0:
        raise ValidationFailed("The amount must be more than zero")
    if project_id is not None and await session.get(Project, project_id) is None:
        raise NotFound("Project not found")
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"po-no:{business.id}"))))
    n = int(await session.scalar(select(func.count()).select_from(PurchaseOrder)) or 0) + 1
    po = PurchaseOrder(
        business_id=business.id,
        number=f"PO-{n:05d}",
        vendor_id=vendor.id,
        project_id=project_id,
        description=description[:5000],
        amount_minor=amount_minor,
        currency=vendor.currency,
        due_on=due_on,
        category=category,
    )
    session.add(po)
    await session.flush()
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=SEND_PO.key,
            title=f"Order from {vendor.name}: {format_money(amount_minor, vendor.currency)} by {due_on:%d %b}",
            summary=description[:300],
            payload={"po_id": str(po.id)},
            amount_minor=amount_minor,
            currency=vendor.currency,
            why_now="Work or goods are needed from a vendor.",
            if_no="Nothing is ordered.",
            subject=("purchase_order", po.id),
            requested_by="pack:ops.vendors",
            priority=30,
        ),
    )
    po.decision_id = res.decision_id
    return po


@executor(SEND_PO.key)
async def _send_po(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        po = await session.get(PurchaseOrder, uuid.UUID(ctx.payload["po_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if po is None or business is None:
            raise NotFound("Order not found")
        if po.status != "draft":
            return ExecutionResult(data={"po_id": str(po.id), "already": po.status})
        vendor = await session.get(Vendor, po.vendor_id)
        assert vendor is not None
        if vendor.email:
            text = (
                f"Hello {vendor.name},\n\nPlease take this as purchase order {po.number} from {business.name}.\n\n"
                f"{po.description}\n\nAmount: {format_money(po.amount_minor, po.currency)}\n"
                f"Needed by: {po.due_on:%d %b %Y}\n\n"
                f"Please quote {po.number} on your invoice.\n"
            )
            await queue_email(
                session,
                to=vendor.email,
                subject=f"Purchase order {po.number} from {business.name}",
                text=text,
                html=text.replace("\n", "<br>"),
                business_id=business.id,
            )
        po.status = "sent"
        await _emit(session, business.id, "ops.po.sent", "purchase_order", po.id, "sent", po.project_id)
        return ExecutionResult(
            data={"po_id": str(po.id)}, amount_minor=po.amount_minor, currency=po.currency, summary=f"Sent {po.number}."
        )


async def _drop_order(ctx: BusContext) -> dict[str, Any] | None:
    """The order's card was answered no, or nobody answered: the order is off, not waiting for ever."""
    async with ctx.services.db.tenant(ctx.business_id) as session:
        po = await session.scalar(
            select(PurchaseOrder)
            .where(PurchaseOrder.decision_id == uuid.UUID(ctx.data["decision_id"]))
            .with_for_update()
        )
        if po is None or po.status != "draft":
            return {"skipped": "not waiting"}
        po.status = "cancelled"
        return {"po_id": str(po.id), "status": po.status}


def _is_order(data: dict[str, Any]) -> bool:
    return data.get("action_type") == SEND_PO.key


on("spine.decision.rejected", "ops.cancel_rejected_order", when=_is_order)(_drop_order)
on("spine.decision.expired", "ops.cancel_expired_order", when=_is_order)(_drop_order)


async def delivered(session: AsyncSession, business: Business, po_id: uuid.UUID, *, invoice_ref: str) -> PurchaseOrder:
    from projectx.modules.finance.service import book_bill, propose_payment

    po = await session.get(PurchaseOrder, po_id, with_for_update=True)
    if po is None:
        raise NotFound("Order not found")
    if po.status != "sent":
        raise Conflict(f"This order is {po.status}")
    vendor = await session.get(Vendor, po.vendor_id)
    assert vendor is not None
    bill, _ = await book_bill(
        session,
        business,
        source_key=f"po:{po.id}",
        supplier=vendor.name,
        category=po.category,
        amount_minor=po.amount_minor,
        currency=po.currency,
        due_date=today_in(business.timezone) + timedelta(days=14),
    )
    bill.notes = f"{po.number}, vendor invoice {invoice_ref}"[:2000]
    po.status, po.bill_id = "delivered", bill.id
    await propose_payment(session, business, bill, why=f"{vendor.name} delivered {po.number}.")
    await _emit(session, business.id, "ops.po.delivered", "purchase_order", po.id, "delivered", po.project_id)
    return po


async def daily(services: Services, business_id: uuid.UUID) -> None:
    """Chase overdue purchase orders once."""
    from projectx.spine.notifications.service import notify

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        late = list(
            (
                await session.execute(
                    select(PurchaseOrder)
                    .where(
                        PurchaseOrder.status == "sent", PurchaseOrder.due_on < today, PurchaseOrder.chased_at.is_(None)
                    )
                    .with_for_update()
                )
            ).scalars()
        )
        for po in late:
            vendor = await session.get(Vendor, po.vendor_id)
            if vendor and vendor.email:
                text = (
                    f"Hello {vendor.name},\n\nPurchase order {po.number} was due on {po.due_on:%d %b %Y}. "
                    "When can we expect it?\n"
                )
                await queue_email(
                    session,
                    to=vendor.email,
                    subject=f"{po.number}: checking in",
                    text=text,
                    html=text.replace("\n", "<br>"),
                    business_id=business_id,
                    agent=True,
                )
            po.chased_at = utcnow()
        if late:
            await notify(
                session,
                business_id,
                kind="ops.po_late",
                title=f"{count(len(late), 'vendor order')} late; the vendors have been chased",
                link="/work?tab=suppliers",
            )


async def numbers(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    checks = list((await session.execute(select(QualityCheck.passed))).scalars())
    margins = list((await session.execute(select(JobMargin.margin_bp, JobMargin.on_time))).all())
    with_bp = [m[0] for m in margins if m[0] is not None]
    timed = [m[1] for m in margins if m[1] is not None]
    return {
        "delivery": {
            "rework_rate": round(sum(not c for c in checks) / len(checks), 3) if checks else None,
            "avg_margin_bp": sum(with_bp) // len(with_bp) if with_bp else None,
            "on_time_rate": round(sum(timed) / len(timed), 3) if timed else None,
        }
    }
