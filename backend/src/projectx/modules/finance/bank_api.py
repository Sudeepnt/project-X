"""Bank accounts, statement uploads, matching and the month-end close."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select, tuple_

from projectx.api.deps import BusinessDep, EditorDep, OwnerDep
from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.modules.finance import bank, books, paging
from projectx.modules.finance.models import Bill, Invoice

router = APIRouter(prefix="/api/v1/b/{business_id}/finance/bank", tags=["finance: bank and close"])
MAX_UPLOAD = 5 * 1024 * 1024


class AccountIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    currency: str = Field(min_length=3, max_length=3)


@router.post("/accounts", status_code=201)
async def add_account(body: AccountIn, ctx: OwnerDep) -> dict[str, Any]:
    a = bank.BankAccount(business_id=ctx.business_id, name=body.name, currency=body.currency.upper())
    ctx.session.add(a)
    await ctx.session.flush()
    return {"id": str(a.id), "name": a.name, "currency": a.currency, "provider": a.provider}


@router.get("/accounts")
async def accounts(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(bank.BankAccount))).scalars()
    return {
        "items": [
            {
                "id": str(a.id),
                "name": a.name,
                "currency": a.currency,
                "provider": a.provider,
                "last_synced_at": a.last_synced_at.isoformat() if a.last_synced_at else None,
            }
            for a in rows
        ],
        "feeds": sorted(bank.FEEDS),  # licensed data providers available on this server
    }


@router.post("/accounts/{account_id}/statement")
async def upload_statement(account_id: uuid.UUID, file: UploadFile, ctx: EditorDep) -> dict[str, Any]:
    """The bank's own CSV or OFX export: the free way to feed the books."""
    a = await ctx.session.get(bank.BankAccount, account_id)
    if a is None:
        raise NotFound("Bank account not found")
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise ValidationFailed("Statements up to 5 MB")
    text = raw.decode("utf-8-sig", errors="replace")
    lines = bank.parse_ofx(text) if "<OFX" in text.upper()[:2000] else bank.parse_csv(text)
    added = await bank.add_lines(ctx.session, ctx.business_id, a, lines)
    await ctx.session.commit()
    result = await bank.match_all(ctx.services, ctx.business_id)
    return {"lines": len(lines), "new": added, **result}


@router.get("/transactions")
async def transactions(
    ctx: BusinessDep, status: str | None = None, limit: int = 200, cursor: str | None = None
) -> dict[str, Any]:
    """Newest first. More than `limit`: follow `next_cursor`. `counts` and `accounts` come with the first page."""
    tx, n = bank.BankTransaction, max(1, min(limit, 1000))
    q = select(tx).order_by(tx.posted_on.desc(), tx.id.desc()).limit(n + 1)
    if status:
        q = q.where(tx.status == status)
    if cursor:
        q = q.where(tuple_(tx.posted_on, tx.id) < paging.at(cursor))
    rows = list((await ctx.session.execute(q)).scalars())
    items = [bank.tx_view(t) for t in rows[:n]]
    await _name_matches(ctx, items)
    out: dict[str, Any] = {
        "items": items,
        "next_cursor": paging.encode(rows[n - 1].posted_on, rows[n - 1].id) if len(rows) > n else None,
    }
    if not cursor:
        counted = await ctx.session.execute(select(tx.status, func.count()).group_by(tx.status))
        out["counts"] = {s: int(c) for s, c in counted.all()}
        names = {code: name for code, name, _ in books.CHART}
        # What a line can be called when it is neither a bill nor an invoice, for money out and for money in.
        out["accounts"] = {
            "out": [{"key": k, "name": names[code]} for k, code in bank.EXPENSE_ACCOUNTS.items()],
            "in": [{"key": k, "name": names[code]} for k, code in bank.INCOME_ACCOUNTS.items()],
        }
    return out


@router.get("/transactions/{tx_id}")
async def transaction(tx_id: uuid.UUID, ctx: BusinessDep) -> dict[str, Any]:
    t = await ctx.session.get(bank.BankTransaction, tx_id)
    if t is None:
        raise NotFound("Bank line not found")
    items = [bank.tx_view(t)]
    await _name_matches(ctx, items)
    return items[0]


async def _name_matches(ctx: BusinessDep, items: list[dict[str, Any]]) -> None:
    """What each sorted line was matched to, in words: the invoice's number, the bill's supplier."""
    wanted: dict[str, set[uuid.UUID]] = {"invoice": set(), "bill": set()}
    for item in items:
        m = item["matched"]
        if m and m["type"] in wanted:
            try:
                wanted[m["type"]].add(uuid.UUID(str(m["id"])))
            except ValueError:
                continue
    labels: dict[str, str] = {}
    if wanted["invoice"]:
        found = await ctx.session.execute(select(Invoice.id, Invoice.number).where(Invoice.id.in_(wanted["invoice"])))
        labels.update({str(i): number for i, number in found.all()})
    if wanted["bill"]:
        found = await ctx.session.execute(select(Bill.id, Bill.supplier).where(Bill.id.in_(wanted["bill"])))
        labels.update({str(i): supplier for i, supplier in found.all()})
    for item in items:
        if item["matched"]:
            item["matched"]["label"] = labels.get(str(item["matched"]["id"]))


class MatchIn(BaseModel):
    kind: str = Field(pattern="^(invoice|bill|payment|account|ignore)$")
    ref: str | None = Field(default=None, max_length=100)
    account: str | None = Field(default=None, max_length=30)


@router.post("/transactions/{tx_id}/match")
async def match(tx_id: uuid.UUID, body: MatchIn, ctx: EditorDep) -> dict[str, Any]:
    t = await bank.confirm(ctx.session, ctx.business, tx_id, kind=body.kind, ref=body.ref, account=body.account)
    return bank.tx_view(t)


@router.get("/close/{period}")
async def close_checklist(period: str, ctx: BusinessDep) -> dict[str, Any]:
    return await bank.checklist(ctx.session, ctx.business, _period(period))


@router.post("/close/{period}", status_code=202)
async def close(period: str, ctx: EditorDep) -> dict[str, Any]:
    row = await bank.propose_close(ctx.services, ctx.business_id, _period(period))
    return bank.close_view(row)


@router.get("/closes")
async def closes(ctx: BusinessDep) -> dict[str, Any]:
    rows = (await ctx.session.execute(select(bank.MonthClose).order_by(bank.MonthClose.period.desc()))).scalars()
    return {"items": [bank.close_view(c) for c in rows]}


def _period(period: str) -> str:
    try:
        bank.bounds(period)
    except ValueError:
        raise ValidationFailed("Use YYYY-MM") from None
    return period
