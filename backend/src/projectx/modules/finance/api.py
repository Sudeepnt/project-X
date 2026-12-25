"""Finance endpoints: invoices, bills, tax filings, reports and settings."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, tuple_

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.time import today_in
from projectx.modules.finance import books, gst, lookups, paging
from projectx.modules.finance import service as fin
from projectx.modules.finance.models import Bill, BillingDetails, Invoice, TaxFiling
from projectx.modules.finance.payments import CustomerSubscription, Plan, cancel_subscription, pay_url, subscribe_url
from projectx.spine.decisions import service as decisions
from projectx.spine.ledger.service import Actor
from projectx.spine.twin.models import Contact

router = APIRouter(prefix="/api/v1/b/{business_id}/finance", tags=["finance"])


class LineIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    quantity: int = Field(default=1, ge=1, le=100_000)
    unit_minor: int = Field(ge=0)


class InvoiceIn(BaseModel):
    lines: list[LineIn] = Field(min_length=1, max_length=100)
    contact_id: uuid.UUID | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str = Field(default="", max_length=2000)


class BillIn(BaseModel):
    supplier: str = Field(min_length=1, max_length=200)
    category: str = Field(default="other", pattern="^(software|cost|rent|other)$")
    amount_minor: int = Field(gt=0)
    due_date: date
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str = Field(default="", max_length=2000)


class SettingsIn(BaseModel):
    invoice_prefix: str | None = Field(default=None, max_length=12)
    payment_terms_days: int | None = Field(default=None, ge=0, le=180)
    tax_name: str | None = Field(default=None, max_length=20)
    tax_rate_bp: int | None = Field(default=None, ge=0, le=5000)
    tax_period: str | None = Field(default=None, pattern="^(monthly|quarterly)$")
    tax_due_day: int | None = Field(default=None, ge=1, le=28)
    dunning_days: list[int] | None = Field(default=None, max_length=6)
    escalate_after_days: int | None = Field(default=None, ge=7, le=365)
    # How to pay by transfer, as it should read on an invoice: bank, account, IBAN or IFSC, UPI id
    payment_details: str | None = Field(default=None, max_length=1000)
    # Who issues the invoices, as printed on them. In India: the GSTIN, the state (taken from the GSTIN) and the
    # SAC of the services sold.
    legal_name: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=1000)
    tax_number: str | None = Field(default=None, max_length=30)
    state: str | None = Field(default=None, pattern=r"^[0-9]{2}$")
    service_code: str | None = Field(default=None, pattern=r"^[0-9]{4,8}$")


def _tax_details(india: bool, tax_number: str | None, state: str | None) -> tuple[str | None, str | None]:
    """The tax number cleaned, and the state: from the GSTIN in India, where both must agree."""
    number = tax_number.strip().upper() or None if tax_number is not None else None
    if not india:
        return number, None
    if number is not None and not gst.valid_gstin(number):
        raise ValidationFailed("That GSTIN isn't valid: check the 15 characters")
    from_number = gst.state_of(number)
    if state is not None and state not in gst.STATES:
        raise ValidationFailed("Unknown state code")
    if from_number and state and state != from_number:
        raise ValidationFailed(f"The GSTIN is registered in {gst.label(from_number)}, not {gst.label(state)}")
    return number, from_number or state


@router.get("/settings")
async def get_settings(ctx: BusinessDep) -> dict[str, Any]:
    s = await books.setup(ctx.session, ctx.business)
    return {k: getattr(s, k) for k in SettingsIn.model_fields}


@router.put("/settings")
async def put_settings(body: SettingsIn, ctx: OwnerDep) -> dict[str, Any]:
    s = await books.setup(ctx.session, ctx.business)
    changes = body.model_dump(exclude_unset=True)
    if "tax_number" in changes or "state" in changes:
        india = (ctx.business.country or "").upper() == "IN"
        number = changes.get("tax_number", s.tax_number)
        changes["tax_number"], changes["state"] = _tax_details(india, number, changes.get("state", s.state))
    for k, v in changes.items():
        value = sorted({int(d) for d in v if 1 <= int(d) <= 120}) if k == "dunning_days" and v is not None else v
        setattr(s, k, "" if k == "address" and v is None else value)
    return {k: getattr(s, k) for k in SettingsIn.model_fields}


class BillingIn(BaseModel):
    """What an invoice to this customer says about them. In India the GSTIN decides the state; without either, the
    place of supply is your own state."""

    legal_name: str | None = Field(default=None, max_length=200)
    address: str = Field(default="", max_length=1000)
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    tax_number: str | None = Field(default=None, max_length=30)
    state: str | None = Field(default=None, pattern=r"^[0-9]{2}$")


def _billing_form(ctx: BusinessDep) -> dict[str, Any]:
    """What the form for a customer's details asks, so no screen has to know a country's rules: what the tax number
    is called here, and the states to choose from where the tax depends on the state."""
    india = (ctx.business.country or "").upper() == "IN"
    return {
        "tax_number_label": "GSTIN" if india else "Tax number",
        "tax_number_hint": (
            "15 characters. The state is read from it." if india else "As it should be printed on the invoice."
        ),
        "states": [{"code": code, "name": name} for code, (name, _) in gst.STATES.items()] if india else [],
    }


def _billing_view(contact_id: uuid.UUID, b: BillingDetails | None) -> dict[str, Any]:
    return {
        "contact_id": str(contact_id),
        "legal_name": b.legal_name if b else None,
        "address": b.address if b else "",
        "country": b.country if b else None,
        "tax_number": b.tax_number if b else None,
        "state": b.state if b else None,
        "state_name": gst.label(b.state) if b else None,
    }


@router.get("/customers/{contact_id}/billing")
async def get_billing(contact_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    if await ctx.session.get(Contact, contact_id) is None:
        raise NotFound("Contact not found")
    return _billing_view(contact_id, await ctx.session.get(BillingDetails, contact_id)) | {"form": _billing_form(ctx)}


@router.put("/customers/{contact_id}/billing")
async def put_billing(contact_id: uuid.UUID, body: BillingIn, ctx: EditorDep) -> dict[str, Any]:
    contact = await ctx.session.get(Contact, contact_id)
    if contact is None or contact.erased_at is not None:
        raise NotFound("Contact not found")
    country = body.country.upper() if body.country else None
    india = (ctx.business.country or "").upper() == "IN" and country in (None, "IN")
    number, state = _tax_details(india, body.tax_number, body.state)
    row = await ctx.session.get(BillingDetails, contact_id)
    if row is None:
        row = BillingDetails(business_id=ctx.business_id, contact_id=contact_id)
        ctx.session.add(row)
    row.legal_name, row.address, row.country = body.legal_name, body.address, country
    row.tax_number, row.state = number, state
    return _billing_view(contact_id, row) | {"form": _billing_form(ctx)}


@router.get("/invoices")
async def list_invoices(
    ctx: BusinessDep,
    status: str | None = None,
    contact_id: uuid.UUID | None = None,
    q: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Newest first. `q` looks in the number and the customer's name. More than one page: follow `next_cursor`."""
    from projectx.modules.finance.money_api import invoice_rows

    stmt = select(Invoice)
    if status:
        stmt = stmt.where(Invoice.status.in_(status.split(",")))
    if contact_id:
        stmt = stmt.where(Invoice.contact_id == contact_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        who = select(Contact.id).where(
            Contact.erased_at.is_(None), or_(Contact.name.ilike(like), Contact.company.ilike(like))
        )
        stmt = stmt.where(or_(Invoice.number.ilike(like), Invoice.contact_id.in_(who)))
    rows, more = await lookups.page(ctx.session, stmt, Invoice, cursor, limit, default=200)
    return {"items": await invoice_rows(ctx, rows), "next_cursor": more}


@router.post("/invoices", status_code=201)
async def create_invoice(body: InvoiceIn, ctx: EditorDep) -> dict[str, Any]:
    from projectx.modules.finance.money_api import invoice_rows

    await lookups.known_customer(ctx.session, body.contact_id)
    inv, _ = await fin.create_invoice(
        ctx.session,
        ctx.business,
        source_key=f"manual:{uuid.uuid4()}",
        lines=[line.model_dump() for line in body.lines],
        currency=body.currency,
        contact_id=body.contact_id,
        notes=body.notes,
        actor=Actor.user(ctx.user.id),
    )
    await ctx.session.refresh(inv)
    return (await invoice_rows(ctx, [inv]))[0]


async def _invoice(ctx: BusinessDep, invoice_id: uuid.UUID) -> Invoice:
    inv = await ctx.session.get(Invoice, invoice_id, with_for_update=True)
    if inv is None:
        raise NotFound("Invoice not found")
    return inv


@router.post("/invoices/{invoice_id}/send")
async def send_invoice(invoice_id: uuid.UUID, ctx: EditorDep) -> dict[str, Any]:
    inv = await _invoice(ctx, invoice_id)
    if inv.status != "draft":
        raise ValidationFailed("Only drafts can be sent")
    # Asked twice (a second click, a second person): the card that already waits is the answer, not a second card.
    waiting = await lookups.waiting_cards(ctx.session, "invoice", [inv.id], fin.SEND_INVOICE.key)
    decision_id = waiting.get(inv.id) or await fin.propose_send(
        ctx.session, ctx.business, inv, why="You asked to send it."
    )
    return fin.invoice_view(inv) | {"decision_id": str(decision_id) if decision_id else None}


@router.post("/invoices/{invoice_id}/void")
async def void_invoice(invoice_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    inv = await _invoice(ctx, invoice_id)
    if inv.status == "void":
        return fin.invoice_view(inv)
    await fin.void(ctx.session, ctx.business, inv, actor=Actor.user(ctx.user.id))
    # A card still asking to send it has nothing left to send.
    waiting = await lookups.waiting_cards(ctx.session, "invoice", [inv.id], fin.SEND_INVOICE.key)
    if inv.id in waiting:
        await decisions.cancel(ctx.session, ctx.business_id, waiting[inv.id], reason="The invoice was cancelled.")
    return fin.invoice_view(inv)


# The kinds a person can choose when typing a bill in; other parts of the product book their own kinds.
BILL_KINDS = (
    ("cost", "Cost of sales"),
    ("software", "Software and subscriptions"),
    ("rent", "Rent"),
    ("other", "Other"),
)


@router.get("/bills")
async def list_bills(
    ctx: BusinessDep, status: str | None = None, sort: str = "due", cursor: str | None = None, limit: int = 200
) -> dict[str, Any]:
    """Soonest due first; `sort=-due` for latest first. More than `limit`: follow `next_cursor`."""
    newest, n = sort == "-due", max(1, min(limit, 200))
    stmt = select(Bill)
    if status:
        stmt = stmt.where(Bill.status.in_(status.split(",")))
    if cursor:
        at = paging.at(cursor)
        stmt = stmt.where(tuple_(Bill.due_date, Bill.id) < at if newest else tuple_(Bill.due_date, Bill.id) > at)
    stmt = stmt.order_by(Bill.due_date.desc(), Bill.id.desc()) if newest else stmt.order_by(Bill.due_date, Bill.id)
    rows = list((await ctx.session.execute(stmt.limit(n + 1))).scalars())
    return {
        "items": [fin.bill_view(b) for b in rows[:n]],
        "next_cursor": paging.encode(rows[n - 1].due_date, rows[n - 1].id) if len(rows) > n else None,
        "kinds": [{"key": key, "label": label} for key, label in BILL_KINDS],
    }


@router.get("/bills/{bill_id}")
async def one_bill(bill_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    bill = await ctx.session.get(Bill, bill_id)
    if bill is None:
        raise NotFound("Bill not found")
    return fin.bill_view(bill)


@router.post("/bills", status_code=201)
async def add_bill(body: BillIn, ctx: EditorDep) -> dict[str, Any]:
    bill, _ = await fin.book_bill(
        ctx.session,
        ctx.business,
        source_key=f"manual:{uuid.uuid4()}",
        supplier=body.supplier,
        category=body.category,
        amount_minor=body.amount_minor,
        currency=body.currency or ctx.business.currency,
        due_date=body.due_date,
        notes=body.notes,
    )
    await fin.propose_payment(ctx.session, ctx.business, bill, why="A bill was added.")
    return fin.bill_view(bill)


@router.get("/tax")
async def tax_filings(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(TaxFiling).order_by(TaxFiling.period_start.desc()).limit(48))).scalars()
    return {"items": [fin.filing_view(f) for f in rows]}


@router.get("/reports/pnl")
async def pnl(ctx: BusinessDep, start: date | None = None, end: date | None = None) -> dict[str, Any]:
    await books.setup(ctx.session, ctx.business)
    today = today_in(ctx.business.timezone)
    return await books.profit_and_loss(ctx.session, start or today.replace(day=1), end or today + timedelta(days=1))


@router.get("/reports/balance-sheet")
async def balance_sheet(ctx: BusinessDep) -> dict[str, Any]:
    await books.setup(ctx.session, ctx.business)
    return await books.balance_sheet(ctx.session)


@router.get("/reports/runway")
async def runway(ctx: BusinessDep) -> dict[str, Any]:
    await books.setup(ctx.session, ctx.business)
    return await books.runway(ctx.session, today_in(ctx.business.timezone))


class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    amount_minor: int = Field(gt=0)
    interval: str = Field(default="month", pattern="^(month|year)$")
    currency: str | None = Field(default=None, min_length=3, max_length=3)


def _plan_view(ctx: BusinessDep, p: Plan) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "name": p.name,
        "amount_minor": p.amount_minor,
        "currency": p.currency,
        "interval": p.interval,
        "active": p.active,
        "subscribe_url": subscribe_url(ctx.services, ctx.business_id, p.id),
    }


@router.get("/plans")
async def plans(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(Plan).order_by(Plan.amount_minor))).scalars()
    return {"items": [_plan_view(ctx, p) for p in rows]}


@router.post("/plans", status_code=201)
async def add_plan(body: PlanIn, ctx: OwnerDep) -> dict[str, Any]:
    p = Plan(
        business_id=ctx.business_id,
        name=body.name,
        amount_minor=body.amount_minor,
        interval=body.interval,
        currency=(body.currency or ctx.business.currency).upper(),
    )
    ctx.session.add(p)
    await ctx.session.flush()
    return _plan_view(ctx, p)


@router.post("/plans/{plan_id}/retire")
async def retire_plan(plan_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    p = await ctx.session.get(Plan, plan_id)
    if p is None:
        raise NotFound("Plan not found")
    p.active = False  # existing subscribers keep it; nobody new can subscribe
    return _plan_view(ctx, p)


@router.get("/subscriptions")
async def subscriptions(ctx: BusinessDep, cursor: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Newest first, with the plan and the customer by name. More than one page: follow `next_cursor`."""
    rows, more = await lookups.page(
        ctx.session,
        select(CustomerSubscription).where(CustomerSubscription.status != "pending"),  # opened a page, hasn't paid
        CustomerSubscription,
        cursor,
        limit,
        default=200,
    )
    names = await lookups.customer_names(ctx.session, [s.contact_id for s in rows])
    plan_ids = {s.plan_id for s in rows if s.plan_id}
    by_plan = (
        {p.id: p for p in (await ctx.session.execute(select(Plan).where(Plan.id.in_(plan_ids)))).scalars()}
        if plan_ids
        else {}
    )
    items = []
    for s in rows:
        plan = by_plan.get(s.plan_id) if s.plan_id else None
        items.append(
            {
                "id": str(s.id),
                "plan_id": str(s.plan_id) if s.plan_id else None,
                "contact_id": str(s.contact_id) if s.contact_id else None,
                "status": s.status,
                "provider": s.provider,
                "current_period_end": s.current_period_end.isoformat() if s.current_period_end else None,
                "customer_name": names.get(s.contact_id) if s.contact_id else None,
                "plan_name": plan.name if plan else None,
                "amount_minor": plan.amount_minor if plan else None,
                "currency": plan.currency if plan else None,
                "interval": plan.interval if plan else None,
                "started_at": s.created_at.isoformat(),
            }
        )
    return {"items": items, "next_cursor": more}


@router.post("/subscriptions/{subscription_id}/cancel")
async def cancel(subscription_id: uuid.UUID, ctx: OwnerDep) -> dict[str, Any]:
    sub = await ctx.session.get(CustomerSubscription, subscription_id, with_for_update=True)
    if sub is None:
        raise NotFound("Subscription not found")
    await cancel_subscription(ctx.services, ctx.business_id, sub, ctx.session)
    return {"id": str(sub.id), "status": sub.status}


@router.get("/invoices/{invoice_id}/pdf")
async def invoice_pdf(invoice_id: uuid.UUID, ctx: BusinessDep) -> Response:
    """The invoice as a PDF. Once issued it is the copy that was sent; a draft is drawn from today's details and
    says it is a draft."""
    from projectx.modules.finance import invoice_pdf as pdf
    from projectx.modules.finance.payments import pay_links

    inv = await ctx.session.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Invoice not found")
    data: bytes | None = None
    if inv.status != "draft":
        try:
            data = (await ctx.services.blobs.get(pdf.key(ctx.business_id, inv.id)))[0]
        except NotFound:
            data = None  # issued before invoices were kept as PDFs: drawn again from what was issued
    if data is None:
        settings = await books.setup(ctx.session, ctx.business)
        if inv.status == "draft":
            await fin.apply_gst(ctx.session, ctx.business, settings, inv)
        parties = inv.parties or await fin.parties_of(ctx.session, ctx.business, settings, inv)
        links = await pay_links(ctx.services, ctx.business_id, inv) if inv.status != "draft" else []
        how = fin.how_to_pay(links, settings.payment_details, inv.number)
        data = pdf.render(inv, parties, how_to_pay=how, draft=inv.status == "draft")
    name = "".join(c if c.isalnum() or c in "-_" else "-" for c in inv.number) or "invoice"
    return Response(
        data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}.pdf"'}
    )


@router.get("/invoices/{invoice_id}/pay-link")
async def invoice_pay_link(invoice_id: uuid.UUID, ctx: BusinessDep) -> dict[str, str]:
    inv = await ctx.session.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Invoice not found")
    # A link that would only land the customer on "this can't be paid" is not handed out.
    if inv.status == "draft":
        raise Conflict("This invoice hasn't been sent yet. Send it first; then its payment link works.")
    if inv.status == "void":
        raise Conflict("This invoice was cancelled, so it can't be paid.")
    return {"url": pay_url(ctx.services, ctx.business_id, inv.id)}
