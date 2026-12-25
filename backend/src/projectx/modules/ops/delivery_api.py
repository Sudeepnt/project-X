"""Quality checks, time and capacity, job margins, vendors and purchase orders."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from projectx.api.deps import AdminDep, BusinessDep, EditorDep
from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in
from projectx.modules.ops import delivery
from projectx.modules.ops.models import Project
from projectx.spine.tenancy.models import Business

router = APIRouter(prefix="/api/v1/b/{business_id}/ops", tags=["operations"])


class OpsSettingsIn(BaseModel):
    quality_gate: bool = False
    quality_checklist: list[str] = Field(default_factory=lambda: list(delivery.DEFAULT_CHECKLIST), max_length=20)
    weekly_hours: int = Field(default=40, ge=1, le=80)
    default_cost_per_hour_minor: int = Field(default=0, ge=0)


@router.put("/delivery-settings")
async def settings(body: OpsSettingsIn, ctx: AdminDep) -> dict[str, Any]:
    business = await ctx.session.get(Business, ctx.business_id, with_for_update=True)
    assert business is not None
    business.settings = {**(business.settings or {}), "ops": body.model_dump()}
    return body.model_dump()


class CheckIn(BaseModel):
    results: dict[str, bool]
    notes: dict[str, str] = Field(default_factory=dict)


@router.post("/tasks/{task_id}/quality", status_code=201)
async def quality(task_id: uuid.UUID, body: CheckIn, ctx: EditorDep) -> dict[str, Any]:
    qc = await delivery.check(ctx.session, ctx.business, task_id, body.results, body.notes, ctx.user.id)
    return {"id": str(qc.id), "passed": qc.passed, "items": qc.items}


class TimeIn(BaseModel):
    project_id: uuid.UUID
    employee_id: uuid.UUID | None = None
    contractor_id: uuid.UUID | None = None
    day: date | None = None
    minutes: int
    billable: bool = True
    note: str = Field(default="", max_length=300)


@router.post("/time", status_code=201)
async def log_time(body: TimeIn, ctx: EditorDep) -> dict[str, Any]:
    fields = body.model_dump()
    fields["day"] = fields["day"] or today_in(ctx.business.timezone)
    t = await delivery.log_time(ctx.session, ctx.business_id, **fields)
    return {"id": str(t.id), "minutes": t.minutes}


@router.get("/capacity")
async def capacity(ctx: BusinessDep, week: date | None = None) -> dict[str, Any]:
    day = week or today_in(ctx.business.timezone)
    return {"week": delivery.monday(day).isoformat(), "people": await delivery.capacity(ctx.session, ctx.business, day)}


class PlanIn(BaseModel):
    employee_id: uuid.UUID
    project_id: uuid.UUID
    week: date
    hours: int


@router.put("/capacity/plan")
async def plan(body: PlanIn, ctx: EditorDep) -> dict[str, Any]:
    return await delivery.plan_hours(
        ctx.session, ctx.business, body.employee_id, body.project_id, body.week, body.hours
    )


@router.get("/projects/{project_id}/margin")
async def margin(project_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    project = await ctx.session.get(Project, project_id)
    if project is None:
        raise NotFound("Project not found")
    m = await delivery.cost_job(ctx.session, ctx.business, project, record=False)  # looking is not an event
    return {
        "project_id": str(project_id),
        "currency": m.currency,
        "revenue_minor": m.revenue_minor,
        "time_cost_minor": m.time_cost_minor,
        "other_cost_minor": m.other_cost_minor,
        "margin_minor": m.margin_minor,
        "margin_bp": m.margin_bp,
        "on_time": m.on_time,
        "rework": m.rework,
    }


class VendorIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(default="", max_length=320)
    service: str = Field(default="", max_length=200)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


@router.post("/vendors", status_code=201)
async def add_vendor(body: VendorIn, ctx: EditorDep) -> dict[str, Any]:
    v = delivery.Vendor(
        business_id=ctx.business_id,
        name=body.name,
        email=body.email,
        service=body.service,
        currency=(body.currency or ctx.business.currency).upper(),
    )
    ctx.session.add(v)
    await ctx.session.flush()
    return {"id": str(v.id), "name": v.name}


class OrderIn(BaseModel):
    vendor_id: uuid.UUID
    project_id: uuid.UUID | None = None
    description: str = Field(min_length=2, max_length=5000)
    amount_minor: int = Field(gt=0)
    due_on: date
    category: str = Field(default="cost", pattern="^(cost|software|other)$")


async def _pos(ctx: BusinessDep, orders: list[delivery.PurchaseOrder]) -> list[dict[str, Any]]:
    """Orders with the names a screen shows beside the ids, and the card that pays a delivered order's bill."""
    from projectx.modules.finance.models import Bill

    s = ctx.session
    vendors: dict[uuid.UUID, str] = {}
    jobs: dict[uuid.UUID, str] = {}
    pay: dict[uuid.UUID, uuid.UUID | None] = {}
    if orders:
        named = await s.execute(
            select(delivery.Vendor.id, delivery.Vendor.name).where(
                delivery.Vendor.id.in_({po.vendor_id for po in orders})
            )
        )
        vendors = {row[0]: row[1] for row in named.all()}
    job_ids = {po.project_id for po in orders if po.project_id}
    if job_ids:
        named = await s.execute(select(Project.id, Project.name).where(Project.id.in_(job_ids)))
        jobs = {row[0]: row[1] for row in named.all()}
    bill_ids = {po.bill_id for po in orders if po.bill_id}
    if bill_ids:
        cards = await s.execute(select(Bill.id, Bill.decision_id).where(Bill.id.in_(bill_ids)))
        pay = {row[0]: row[1] for row in cards.all()}
    out = []
    for po in orders:
        pay_id = pay.get(po.bill_id) if po.bill_id else None
        out.append(
            {
                **_po(po),
                "vendor_name": vendors.get(po.vendor_id),
                "project_name": jobs.get(po.project_id) if po.project_id else None,
                "pay_decision_id": str(pay_id) if pay_id else None,
            }
        )
    return out


def _po(po: delivery.PurchaseOrder) -> dict[str, Any]:
    return {
        "id": str(po.id),
        "number": po.number,
        "vendor_id": str(po.vendor_id),
        "project_id": str(po.project_id) if po.project_id else None,
        "description": po.description,
        "category": po.category,
        "created_at": po.created_at.isoformat() if po.created_at else None,
        "amount_minor": po.amount_minor,
        "currency": po.currency,
        "due_on": po.due_on.isoformat(),
        "status": po.status,
        "decision_id": str(po.decision_id) if po.decision_id else None,
        "bill_id": str(po.bill_id) if po.bill_id else None,
    }


@router.post("/purchase-orders", status_code=201)
async def order(body: OrderIn, ctx: EditorDep) -> dict[str, Any]:
    return (await _pos(ctx, [await delivery.order(ctx.session, ctx.business, **body.model_dump())]))[0]


@router.get("/purchase-orders")
async def orders(ctx: BusinessDep) -> dict[str, Any]:
    rows = await ctx.session.execute(select(delivery.PurchaseOrder).order_by(delivery.PurchaseOrder.created_at.desc()))
    return {"items": await _pos(ctx, list(rows.scalars()))}


class DeliveredIn(BaseModel):
    invoice_ref: str = Field(min_length=1, max_length=80)


@router.post("/purchase-orders/{po_id}/delivered")
async def mark_delivered(po_id: uuid.UUID, body: DeliveredIn, ctx: EditorDep) -> dict[str, Any]:
    po = await delivery.delivered(ctx.session, ctx.business, po_id, invoice_ref=body.invoice_ref)
    return (await _pos(ctx, [po]))[0]
