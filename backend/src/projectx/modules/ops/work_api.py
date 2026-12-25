"""What the Work screens read back: the lists behind the create routes (suppliers, logged time, who can log
time), one job with its checks, the delivery settings, and a few small acts a person needs (edit or publish an
article, put a job on hold and take it off, look at customers now instead of tomorrow morning).

Lists are cut with a cursor. Nothing here sends anything or moves money.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.api.deps import BusinessDep, EditorDep
from projectx.kernel.errors import Conflict, NotFound
from projectx.kernel.pagination import clamp_limit, decode_cursor, encode_cursor
from projectx.modules.ops import delivery, success
from projectx.modules.ops import service as ops
from projectx.modules.ops.models import Article, Project, Task, Ticket
from projectx.modules.ops.views import article_view, customer_names
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}", tags=["operations"])


# ---------------------------------------------------------------- which record is this


@router.get("/ops/lookup/{record_id}")
async def lookup(record_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    """A link carries only an id: say what it is, so the screen can open the right thing."""
    s = ctx.session
    if await s.get(Project, record_id) is not None:
        return {"kind": "project", "id": str(record_id)}
    if await s.get(Ticket, record_id) is not None:
        return {"kind": "ticket", "id": str(record_id)}
    task = await s.get(Task, record_id)
    if task is not None:
        return {"kind": "project", "id": str(task.project_id)}
    if await s.get(Article, record_id) is not None:
        return {"kind": "help_article", "id": str(record_id)}
    if await s.get(delivery.PurchaseOrder, record_id) is not None:
        return {"kind": "purchase_order", "id": str(record_id)}
    if await s.get(delivery.Vendor, record_id) is not None:
        return {"kind": "vendor", "id": str(record_id)}
    if await s.get(success.CustomerOnboarding, record_id) is not None:
        return {"kind": "customer_onboarding", "id": str(record_id)}
    if await s.get(success.ArticleGap, record_id) is not None:
        return {"kind": "article_gap", "id": str(record_id)}
    raise NotFound("Nothing here has that address")


# ---------------------------------------------------------------- one job


async def _project(ctx: BusinessDep, project_id: uuid.UUID, *, lock: bool = False) -> Project:
    project = await ctx.session.get(Project, project_id, with_for_update=lock)
    if project is None:
        raise NotFound("Project not found")
    return project


async def job_view(session: AsyncSession, business: Business, project: Project) -> dict[str, Any]:
    """The job as the lists give it, plus what only one open job needs: the customer and each step's last check."""
    tasks = list((await session.execute(select(Task).where(Task.project_id == project.id))).scalars())
    view = ops.project_view(project, tasks)
    names = await customer_names(session, [project.contact_id])
    view["customer_name"] = names.get(project.contact_id) if project.contact_id else None
    checks = (
        await session.execute(
            select(delivery.QualityCheck)
            .where(delivery.QualityCheck.project_id == project.id)
            .order_by(delivery.QualityCheck.created_at)
        )
    ).scalars()
    last: dict[str, dict[str, Any]] = {}
    for qc in checks:  # oldest first, so the newest check of a step wins
        last[str(qc.task_id)] = {
            "id": str(qc.id),
            "passed": qc.passed,
            "items": qc.items,
            "checked_at": qc.created_at.isoformat(),
        }
    for t in view["tasks"]:
        t["last_check"] = last.get(t["id"])
    settings = delivery_settings(business)
    view["quality_gate"] = settings["quality_gate"]
    view["quality_checklist"] = settings["quality_checklist"]
    return view


@router.get("/ops/projects/{project_id}")
async def project(project_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    return await job_view(ctx.session, ctx.business, await _project(ctx, project_id))


class HoldIn(BaseModel):
    reason: str = Field(min_length=2, max_length=300)


@router.post("/ops/projects/{project_id}/hold")
async def hold(project_id: uuid.UUID, body: HoldIn, ctx: EditorDep) -> dict[str, Any]:
    p = await _project(ctx, project_id, lock=True)
    if p.status == "done":
        raise Conflict("This job is finished")
    if p.status != "on_hold":
        p.status, p.hold_reason = "on_hold", body.reason
        await ops._project_event(ctx.session, ctx.business_id, "ops.project.on_hold", p)
    return await job_view(ctx.session, ctx.business, p)


@router.post("/ops/projects/{project_id}/resume")
async def resume(project_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    """Take a job off hold (an overdue invoice puts it there; nothing else took it off again)."""
    p = await _project(ctx, project_id, lock=True)
    if p.status == "on_hold":
        p.status, p.hold_reason = "active", None
    return await job_view(ctx.session, ctx.business, p)


# ---------------------------------------------------------------- help articles


class ArticleChange(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=50_000)
    published: bool | None = None


@router.patch("/ops/articles/{article_id}")
async def change_article(article_id: uuid.UUID, body: ArticleChange, ctx: EditorDep) -> dict[str, Any]:
    a = await ctx.session.get(Article, article_id, with_for_update=True)
    if a is None:
        raise NotFound("Article not found")
    if body.title is not None:
        a.title = body.title
    if body.body is not None:
        a.body = body.body
    if body.published is not None:
        a.published = body.published
    await ctx.session.flush()
    await ctx.session.refresh(a)
    return article_view(a)


# ---------------------------------------------------------------- suppliers


def vendor_view(v: delivery.Vendor) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "name": v.name,
        "email": v.email,
        "service": v.service,
        "currency": v.currency,
        "status": v.status,
    }


def _page(rows: list[Any], n: int) -> str | None:
    return encode_cursor(rows[n - 1].created_at, rows[n - 1].id) if len(rows) > n else None


def _after(model: Any, cursor: str | None) -> list[Any]:
    """Newest first: the rows older than the cursor."""
    if not cursor:
        return []
    ts, last_id = decode_cursor(cursor)
    return [or_(model.created_at < ts, (model.created_at == ts) & (model.id < last_id))]


@router.get("/ops/vendors")
async def vendors(ctx: BusinessDep, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    n = clamp_limit(limit or 200)
    V = delivery.Vendor
    rows = list(
        (
            await ctx.session.execute(
                select(V).where(*_after(V, cursor)).order_by(V.created_at.desc(), V.id.desc()).limit(n + 1)
            )
        ).scalars()
    )
    return {"items": [vendor_view(v) for v in rows[:n]], "next_cursor": _page(rows, n)}


# ---------------------------------------------------------------- time


@router.get("/ops/workers")
async def workers(ctx: BusinessDep) -> dict[str, Any]:
    """Everyone whose time can be logged: the team, and the contractors who work for the business."""
    from projectx.modules.people.hr import Contractor
    from projectx.modules.people.models import Employee

    staff = await ctx.session.execute(
        select(Employee.id, Employee.name)
        .where(Employee.status.in_(("active", "onboarding", "leaving")))
        .order_by(Employee.name)
    )
    outside = await ctx.session.execute(
        select(Contractor.id, Contractor.name).where(Contractor.status == "active").order_by(Contractor.name)
    )
    return {
        "items": [{"id": str(i), "name": name, "kind": "employee"} for i, name in staff.all()]
        + [{"id": str(i), "name": name, "kind": "contractor"} for i, name in outside.all()]
    }


@router.get("/ops/time")
async def time_entries(
    ctx: BusinessDep,
    project_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    from projectx.modules.people.hr import Contractor
    from projectx.modules.people.models import Employee

    n = clamp_limit(limit)
    T = delivery.TimeEntry
    filters = _after(T, cursor)
    if project_id:
        filters.append(T.project_id == project_id)
    if employee_id:
        filters.append(T.employee_id == employee_id)
    rows = list(
        (
            await ctx.session.execute(select(T).where(*filters).order_by(T.created_at.desc(), T.id.desc()).limit(n + 1))
        ).scalars()
    )
    shown = rows[:n]
    people: dict[uuid.UUID, str] = {}
    employee_ids = {t.employee_id for t in shown if t.employee_id}
    contractor_ids = {t.contractor_id for t in shown if t.contractor_id}
    if employee_ids:
        found = await ctx.session.execute(select(Employee.id, Employee.name).where(Employee.id.in_(employee_ids)))
        people.update({row[0]: row[1] for row in found.all()})
    if contractor_ids:
        found = await ctx.session.execute(
            select(Contractor.id, Contractor.name).where(Contractor.id.in_(contractor_ids))
        )
        people.update({row[0]: row[1] for row in found.all()})
    jobs: dict[uuid.UUID, str] = {}
    if shown:
        found = await ctx.session.execute(
            select(Project.id, Project.name).where(Project.id.in_({t.project_id for t in shown}))
        )
        jobs = {row[0]: row[1] for row in found.all()}
    return {
        "items": [
            {
                "id": str(t.id),
                "project_id": str(t.project_id),
                "project_name": jobs.get(t.project_id),
                "employee_id": str(t.employee_id) if t.employee_id else None,
                "contractor_id": str(t.contractor_id) if t.contractor_id else None,
                "person_name": people.get(t.employee_id or t.contractor_id),  # type: ignore[arg-type]
                "day": t.day.isoformat(),
                "minutes": t.minutes,
                "billable": t.billable,
                "note": t.note,
            }
            for t in shown
        ],
        "next_cursor": _page(rows, n),
    }


# ---------------------------------------------------------------- how we deliver


def delivery_settings(business: Business) -> dict[str, Any]:
    """The four values as they are used, with the defaults filled in where nothing was saved."""
    saved = dict((business.settings or {}).get("ops") or {})
    return {
        "quality_gate": bool(saved.get("quality_gate", False)),
        "quality_checklist": delivery.checklist(business),
        "weekly_hours": int(saved.get("weekly_hours", 40)),
        "default_cost_per_hour_minor": int(saved.get("default_cost_per_hour_minor", 0)),
        "currency": business.currency,
    }


@router.get("/ops/delivery-settings")
async def read_settings(ctx: BusinessDep) -> dict[str, Any]:
    return delivery_settings(ctx.business)


# ---------------------------------------------------------------- look at customers now


@job("ops.check_customers", max_attempts=3, timeout_s=900, priority=60)
async def check_customers(ctx: JobContext) -> dict[str, Any]:
    """What the morning and Monday runs do for customers, for one business, when a person asks."""
    business_id = ctx.require_business()
    await success.daily(ctx.services, business_id)
    await success.weekly(ctx.services, business_id)
    return {"checked": True}


@router.post("/success/check", status_code=202)
async def check_now(ctx: EditorDep) -> dict[str, Any]:
    """Queue the check; the lists fill in a few seconds. Asking again while one is waiting joins that one."""
    waiting = await ctx.session.scalar(
        select(Job.id)
        .where(
            Job.business_id == ctx.business_id,
            Job.kind == "ops.check_customers",
            Job.status.in_(("queued", "running")),
        )
        .limit(1)
    )
    job_id = waiting or await enqueue(ctx.session, "ops.check_customers", {}, business_id=ctx.business_id)
    return {"status": "queued", "job_id": str(job_id) if job_id else None}
