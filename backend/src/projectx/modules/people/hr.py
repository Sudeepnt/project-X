"""People and payroll packs (blueprint §6: HR "onboarding; records and policies; performance reviews; learning;
offboarding", payroll "reimbursements; contractor payouts"; graded by days to hire, new hires still there at 90 days,
errors per run, paid on time).

- Checklists. Hiring starts an onboarding checklist and a leaving date starts an offboarding one; steps have owners and
  due dates. Some steps tick themselves from the records (access removed, final pay made, policies acknowledged);
  the rest are ticked by people. Finished checklists are the proof.
- Reviews. Probation reviews at 90 days and review cycles on the months the business picks; a review is done when
  the manager's part is in.
- Learning. Courses can be required for everyone or a team; new people are enrolled on their first day.
- Policies. Each version needs everyone's acknowledgement; a new version asks again.
- Claims. Out-of-pocket expenses become bills to the person (paid through payables, a person approves the money);
  company-card spending is booked straight to its expense account.
- Contractors. A contractor's invoice becomes a bill and a payment card.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, Index, Integer, SmallInteger, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import today_in, utcnow
from projectx.modules.people.models import Employee
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("people.hr")

ONBOARDING = (
    ("contracts_signed", "Employment agreement and NDA signed", "founder", -3),
    ("access_ready", "Accounts and tools set up", "founder", 0),
    ("policies_acknowledged", "Policies read and acknowledged", "employee", 7),
    ("intro_meetings", "Introductions to the team and key customers", "manager", 5),
    ("first_goals", "Goals for the first 90 days written down", "manager", 14),
)
OFFBOARDING = (
    ("access_removed", "Every account and tool removed", "founder", 0),
    ("devices_returned", "Laptop, cards and keys returned", "manager", 0),
    ("handover", "Work handed over: open tasks, customers, passwords in the vault", "manager", -2),
    ("final_pay", "Final pay made", "founder", 30),
    ("exit_interview", "Exit conversation held and notes kept", "manager", 0),
)
AUTO_STEPS = {"access_ready", "access_removed", "final_pay", "policies_acknowledged"}


class Checklist(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_checklists"
    __table_args__ = (Index("uq_people_checklist", "business_id", "employee_id", "kind", unique=True),)

    employee_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(12))  # onboarding | offboarding
    steps: Mapped[list[Any]] = mapped_column(default=list)  # [{key, title, owner, due, done_at, by}]
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | done
    completed_at: Mapped[datetime | None]


class PerformanceReview(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_reviews"
    __table_args__ = (Index("uq_people_review", "business_id", "employee_id", "cycle", unique=True),)

    employee_id: Mapped[uuid.UUID]
    cycle: Mapped[str] = mapped_column(String(20))  # probation | 2026-H2 ...
    due_date: Mapped[date] = mapped_column(Date)
    self_notes: Mapped[str | None] = mapped_column(Text)
    manager_notes: Mapped[str | None] = mapped_column(Text)
    rating: Mapped[int | None] = mapped_column(SmallInteger)  # 1-5
    goals: Mapped[list[Any]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | done
    completed_at: Mapped[datetime | None]


class Course(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_courses"

    title: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500), default="")
    required_for: Mapped[list[Any]] = mapped_column(default=list)  # ["*"] everyone, or team names
    due_days: Mapped[int] = mapped_column(Integer, default=30)


class Enrollment(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_enrollments"
    __table_args__ = (Index("uq_people_enrollment", "business_id", "course_id", "employee_id", unique=True),)

    course_id: Mapped[uuid.UUID]
    employee_id: Mapped[uuid.UUID]
    due_date: Mapped[date] = mapped_column(Date)
    completed_at: Mapped[datetime | None]


class Policy(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_policies"

    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="active")


class Acknowledgement(IdMixin, TenantMixin, Base):
    __tablename__ = "people_acknowledgements"
    __table_args__ = (Index("uq_people_ack", "business_id", "policy_id", "version", "employee_id", unique=True),)

    policy_id: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column(Integer)
    employee_id: Mapped[uuid.UUID]
    acknowledged_at: Mapped[datetime]


class ExpenseClaim(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_expense_claims"

    employee_id: Mapped[uuid.UUID | None]
    paid_by: Mapped[str] = mapped_column(String(10))  # employee | company
    spent_on: Mapped[date] = mapped_column(Date)
    amount_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    category: Mapped[str] = mapped_column(String(20))  # cost | software | other | travel
    description: Mapped[str] = mapped_column(String(500))
    receipt_key: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(12), default="submitted")  # submitted | approved | rejected | paid
    bill_id: Mapped[uuid.UUID | None]
    decided_by: Mapped[uuid.UUID | None]


class Contractor(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "people_contractors"

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), default="")
    currency: Mapped[str] = mapped_column(String(3))
    rate_minor: Mapped[int | None]  # per hour, if billed by time
    status: Mapped[str] = mapped_column(String(10), default="active")


class HrEvent(EventData):
    ref_id: str
    kind: str
    status: str


for _key, _desc in (
    ("people.checklist.completed", "An onboarding or offboarding checklist was finished"),
    ("people.review.completed", "A performance review was completed"),
    ("people.learning.completed", "Someone finished a course"),
    ("people.policy.acknowledged", "Someone acknowledged a policy version"),
    ("people.claim.approved", "An expense claim was approved and booked"),
    ("people.claim.paid", "An approved expense claim was paid"),
    ("people.contractor.invoiced", "A contractor's invoice became a bill"),
):
    register_event(_key, _desc, HrEvent)


async def _emit(
    session: AsyncSession, business_id: uuid.UUID, type_: str, ref: uuid.UUID, kind: str, status: str
) -> None:
    await append(
        session,
        business_id=business_id,
        type=type_,
        actor=AGENT,
        subject=(kind, ref),
        data={"ref_id": str(ref), "kind": kind, "status": status},
    )


# ---------------------------------------------------------------- checklists


def _steps(template: tuple[tuple[str, str, str, int], ...], anchor: date) -> list[dict[str, Any]]:
    return [
        {"key": k, "title": t, "owner": o, "due": (anchor + timedelta(days=d)).isoformat(), "done_at": None, "by": None}
        for k, t, o, d in template
    ]


async def start_checklist(session: AsyncSession, business_id: uuid.UUID, e: Employee, kind: str) -> Checklist:
    existing = await session.scalar(select(Checklist).where(Checklist.employee_id == e.id, Checklist.kind == kind))
    if existing is not None:
        return existing
    anchor = e.start_date if kind == "onboarding" else (e.end_date or today_in("UTC"))
    c = Checklist(
        business_id=business_id,
        employee_id=e.id,
        kind=kind,
        steps=_steps(ONBOARDING if kind == "onboarding" else OFFBOARDING, anchor),
    )
    session.add(c)
    await session.flush()
    return c


async def tick(session: AsyncSession, business_id: uuid.UUID, c: Checklist, key: str, by: str) -> Checklist:
    steps = [dict(s) for s in c.steps]
    step = next((s for s in steps if s["key"] == key), None)
    if step is None:
        raise NotFound("No such step")
    if step["done_at"] is None:
        step["done_at"], step["by"] = utcnow().isoformat(), by
    c.steps = steps
    if c.status == "open" and all(s["done_at"] for s in steps):
        c.status, c.completed_at = "done", utcnow()
        await _emit(session, business_id, "people.checklist.completed", c.id, c.kind, "done")
    return c


async def _auto_ticks(session: AsyncSession, business_id: uuid.UUID, c: Checklist) -> None:
    """Steps the records can prove."""
    from projectx.modules.legal.models import Access
    from projectx.modules.people.models import PayrollRun, Payslip

    e = await session.get(Employee, c.employee_id)
    if e is None:
        return
    pending = {s["key"] for s in c.steps if not s["done_at"]} & AUTO_STEPS
    if "access_ready" in pending:
        open_access = await session.scalar(
            select(func.count()).select_from(Access).where(Access.employee_id == e.id, Access.status == "to_grant")
        )
        any_access = await session.scalar(select(func.count()).select_from(Access).where(Access.employee_id == e.id))
        if any_access and not open_access:
            await tick(session, business_id, c, "access_ready", "records")
    if "access_removed" in pending:
        left_open = await session.scalar(
            select(func.count())
            .select_from(Access)
            .where(Access.employee_id == e.id, Access.status.in_(("granted", "to_grant", "to_revoke")))
        )
        if not left_open:
            await tick(session, business_id, c, "access_removed", "records")
    if "final_pay" in pending and e.end_date is not None:
        paid = await session.scalar(
            select(func.count())
            .select_from(Payslip)
            .join(PayrollRun, PayrollRun.id == Payslip.run_id)
            .where(Payslip.employee_id == e.id, PayrollRun.status == "paid", PayrollRun.period_end >= e.end_date)
        )
        if paid:
            await tick(session, business_id, c, "final_pay", "records")
    if "policies_acknowledged" in pending:
        policies = list((await session.execute(select(Policy).where(Policy.status == "active"))).scalars())
        acked = 0
        for p in policies:
            acked += bool(
                await session.scalar(
                    select(Acknowledgement.id).where(
                        Acknowledgement.policy_id == p.id,
                        Acknowledgement.version == p.version,
                        Acknowledgement.employee_id == e.id,
                    )
                )
            )
        if acked == len(policies):
            await tick(session, business_id, c, "policies_acknowledged", "records")


@on("people.employee.hired", "people.start_onboarding")
async def on_hired(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        e = await session.get(Employee, uuid.UUID(ctx.data["employee_id"]))
        if e is None:
            return {"skipped": "employee gone"}
        c = await start_checklist(session, ctx.business_id, e, "onboarding")
        session.add(
            PerformanceReview(
                business_id=ctx.business_id,
                employee_id=e.id,
                cycle="probation",
                due_date=e.start_date + timedelta(days=90),
            )
        )
        enrolled = await _enroll(session, ctx.business_id, e)
        return {"checklist_id": str(c.id), "courses": enrolled}


@on("people.employee.leaving", "people.start_offboarding")
async def on_leaving(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        e = await session.get(Employee, uuid.UUID(ctx.data["employee_id"]))
        if e is None:
            return {"skipped": "employee gone"}
        c = await start_checklist(session, ctx.business_id, e, "offboarding")
        return {"checklist_id": str(c.id)}


# ---------------------------------------------------------------- learning and policies


async def _enroll(session: AsyncSession, business_id: uuid.UUID, e: Employee) -> int:
    n = 0
    for course in (await session.execute(select(Course))).scalars():
        if "*" in course.required_for or e.team in course.required_for:
            exists = await session.scalar(
                select(Enrollment.id).where(Enrollment.course_id == course.id, Enrollment.employee_id == e.id)
            )
            if exists is None:
                session.add(
                    Enrollment(
                        business_id=business_id,
                        course_id=course.id,
                        employee_id=e.id,
                        due_date=max(e.start_date, today_in("UTC")) + timedelta(days=course.due_days),
                    )
                )
                n += 1
    return n


async def add_course(session: AsyncSession, business_id: uuid.UUID, **fields: Any) -> Course:
    c = Course(business_id=business_id, **fields)
    session.add(c)
    await session.flush()
    for e in (await session.execute(select(Employee).where(Employee.status.in_(("onboarding", "active"))))).scalars():
        await _enroll(session, business_id, e)
    return c


async def complete_course(session: AsyncSession, business_id: uuid.UUID, enrollment_id: uuid.UUID) -> Enrollment:
    en = await session.get(Enrollment, enrollment_id, with_for_update=True)
    if en is None:
        raise NotFound("Enrollment not found")
    if en.completed_at is None:
        en.completed_at = utcnow()
        await _emit(session, business_id, "people.learning.completed", en.id, "enrollment", "done")
    return en


async def publish_policy(
    session: AsyncSession, business_id: uuid.UUID, policy_id: uuid.UUID | None, title: str, body: str
) -> Policy:
    if policy_id is None:
        p = Policy(business_id=business_id, title=title, body=body)
        session.add(p)
    else:
        found = await session.get(Policy, policy_id, with_for_update=True)
        if found is None:
            raise NotFound("Policy not found")
        p = found
        p.title, p.body, p.version = title, body, p.version + 1  # everyone acknowledges the new version
    await session.flush()
    return p


async def acknowledge(
    session: AsyncSession, business_id: uuid.UUID, policy_id: uuid.UUID, employee_id: uuid.UUID
) -> Acknowledgement:
    p = await session.get(Policy, policy_id)
    if p is None or p.status != "active":
        raise NotFound("Policy not found")
    ack = await session.scalar(
        select(Acknowledgement).where(
            Acknowledgement.policy_id == p.id,
            Acknowledgement.version == p.version,
            Acknowledgement.employee_id == employee_id,
        )
    )
    if ack is None:
        ack = Acknowledgement(
            business_id=business_id,
            policy_id=p.id,
            version=p.version,
            employee_id=employee_id,
            acknowledged_at=utcnow(),
        )
        session.add(ack)
        await session.flush()
        await _emit(session, business_id, "people.policy.acknowledged", ack.id, "acknowledgement", f"v{p.version}")
    return ack


# ---------------------------------------------------------------- reviews


async def complete_review(
    session: AsyncSession,
    business_id: uuid.UUID,
    review_id: uuid.UUID,
    *,
    self_notes: str | None,
    manager_notes: str | None,
    rating: int | None,
    goals: list[str] | None,
) -> PerformanceReview:
    r = await session.get(PerformanceReview, review_id, with_for_update=True)
    if r is None:
        raise NotFound("Review not found")
    if r.status == "done":
        raise Conflict("This review is done")
    if self_notes is not None:
        r.self_notes = self_notes
    if goals is not None:
        r.goals = goals
    if manager_notes is not None:
        if rating is None or not 1 <= rating <= 5:
            raise ValidationFailed("The manager's part needs a rating from 1 to 5")
        r.manager_notes, r.rating = manager_notes, rating
        r.status, r.completed_at = "done", utcnow()
        await _emit(session, business_id, "people.review.completed", r.id, r.cycle, "done")
    return r


def _cycle_name(today: date) -> str:
    return f"{today.year}-H{1 if today.month <= 6 else 2}"


async def daily(services: Services, business_id: uuid.UUID) -> None:
    """Tick what the records prove, open review cycles, and remind about overdue steps."""
    from projectx.spine.notifications.service import notify

    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        for c in (await session.execute(select(Checklist).where(Checklist.status == "open"))).scalars():
            await _auto_ticks(session, business_id, c)
        months = ((business.settings or {}).get("people") or {}).get("review_months", [6, 12])
        if today.month in months and today.day == 1:
            cycle = _cycle_name(today)
            staff = (await session.execute(select(Employee).where(Employee.status == "active"))).scalars()
            for e in staff:
                exists = await session.scalar(
                    select(PerformanceReview.id).where(
                        PerformanceReview.employee_id == e.id, PerformanceReview.cycle == cycle
                    )
                )
                if exists is None:
                    session.add(
                        PerformanceReview(
                            business_id=business_id, employee_id=e.id, cycle=cycle, due_date=today + timedelta(days=21)
                        )
                    )
        overdue_reviews = await session.scalar(
            select(func.count())
            .select_from(PerformanceReview)
            .where(PerformanceReview.status == "open", PerformanceReview.due_date < today)
        )
        if overdue_reviews:
            await notify(
                session,
                business_id,
                kind="people.reviews_overdue",
                title=f"{overdue_reviews} performance review(s) are overdue",
                link="/people/reviews",
            )


# ---------------------------------------------------------------- expense claims and contractors


async def submit_claim(session: AsyncSession, business: Business, **fields: Any) -> ExpenseClaim:
    if fields["amount_minor"] <= 0:
        raise ValidationFailed("The amount must be more than zero")
    if fields["paid_by"] == "employee" and not fields.get("employee_id"):
        raise ValidationFailed("Who paid?")
    if fields.get("employee_id") and await session.get(Employee, fields["employee_id"]) is None:
        raise NotFound("Employee not found")
    c = ExpenseClaim(business_id=business.id, **fields)
    session.add(c)
    await session.flush()
    return c


async def decide_claim(
    session: AsyncSession, business: Business, claim_id: uuid.UUID, *, approve: bool, user_id: uuid.UUID
) -> ExpenseClaim:
    """Approving books it: out-of-pocket becomes a bill to the person (payment still asks first); company-card spend
    goes straight to its expense account."""
    from projectx.modules.finance import books
    from projectx.modules.finance.service import book_bill, propose_payment

    c = await session.get(ExpenseClaim, claim_id, with_for_update=True)
    if c is None:
        raise NotFound("Claim not found")
    if c.status != "submitted":
        raise Conflict(f"This claim is already {c.status}")
    c.decided_by = user_id
    if not approve:
        c.status = "rejected"
        return c
    account = {"cost": books.COST, "software": books.SOFTWARE, "travel": books.OTHER}.get(c.category, books.OTHER)
    if c.paid_by == "company":
        await books.post(
            session,
            business.id,
            entry_date=await books.open_day(session, business, c.spent_on),
            memo=c.description[:300],
            source=("expense_claim", c.id, "book"),
            currency=c.currency,
            lines=[(account, c.amount_minor, 0), (books.CASH, 0, c.amount_minor)],
        )
        c.status = "paid"
    else:
        e = await session.get(Employee, c.employee_id) if c.employee_id else None
        bill, _ = await book_bill(
            session,
            business,
            source_key=f"claim:{c.id}",
            supplier=f"Reimburse {e.name if e else 'employee'}",
            category="reimbursement",
            expense_account=account,
            amount_minor=c.amount_minor,
            currency=c.currency,
            due_date=today_in(business.timezone) + timedelta(days=7),
        )
        c.bill_id = bill.id
        c.status = "approved"
        await propose_payment(session, business, bill, why="An approved expense claim.")
    await _emit(session, business.id, "people.claim.approved", c.id, "expense_claim", c.status)
    return c


@on("finance.bill.paid", "people.claim_paid", when=lambda d: d.get("category") == "reimbursement")
async def on_claim_paid(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        c = await session.scalar(
            select(ExpenseClaim).where(ExpenseClaim.bill_id == uuid.UUID(ctx.data["bill_id"])).with_for_update()
        )
        if c is None or c.status == "paid":
            return None
        c.status = "paid"
        await _emit(session, ctx.business_id, "people.claim.paid", c.id, "expense_claim", "paid")
        return {"claim_id": str(c.id)}


async def contractor_invoice(
    session: AsyncSession,
    business: Business,
    contractor_id: uuid.UUID,
    *,
    reference: str,
    amount_minor: int | None,
    hours: float | None,
    due_date: date,
) -> Any:
    from projectx.modules.finance import books
    from projectx.modules.finance.service import book_bill, propose_payment

    c = await session.get(Contractor, contractor_id)
    if c is None or c.status != "active":
        raise NotFound("Contractor not found")
    if amount_minor is None:
        if hours is None or c.rate_minor is None:
            raise ValidationFailed("Give the amount, or hours for a contractor with an hourly rate")
        amount_minor = round(hours * c.rate_minor)
    if amount_minor <= 0:
        raise ValidationFailed("The amount must be more than zero")
    bill, created = await book_bill(
        session,
        business,
        source_key=f"contractor:{c.id}:{reference}"[:120],
        supplier=c.name,
        category="contractor",
        expense_account=books.COST,
        amount_minor=amount_minor,
        currency=c.currency,
        due_date=due_date,
    )
    if created:
        await propose_payment(session, business, bill, why=f"{c.name}'s invoice {reference}.")
        await _emit(session, business.id, "people.contractor.invoiced", bill.id, "bill", "open")
    return bill


async def numbers(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    open_lists = await session.scalar(select(func.count()).select_from(Checklist).where(Checklist.status == "open"))
    reviews_open = await session.scalar(
        select(func.count()).select_from(PerformanceReview).where(PerformanceReview.status == "open")
    )
    claims = await session.scalar(
        select(func.count()).select_from(ExpenseClaim).where(ExpenseClaim.status == "submitted")
    )
    return {
        "hr": {"open_checklists": open_lists or 0, "open_reviews": reviews_open or 0, "claims_waiting": claims or 0}
    }
