"""Quotes become invoices when the customer accepts; credit notes settle open invoices or refund through payables;
usage is billed monthly; the cash forecast is made and checked; budgets, management reports, investor updates and
the data room work from the books."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import today_in
from projectx.modules.finance import bank, books, planning, selling
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact
from tests.test_blueprint_gaps import b


def fin(business: dict[str, Any], path: str) -> str:
    return b(business, f"/finance{path}")


async def _contact(services: Services, bid: uuid.UUID) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        c = Contact(
            business_id=bid, name="Anita Rao", email=f"anita-{uuid.uuid4().hex[:4]}@client.example", stage="lead"
        )
        s.add(c)
        await s.flush()
        return c.id


async def _approve(founder: Any, business: dict[str, Any], decision_id: str, services: Services) -> None:
    r = await founder.post(b(business, f"/decisions/{decision_id}/approve"), json={})
    assert r.status_code == 200, r.text
    await Worker(services).run_until_idle()


async def test_a_quote_becomes_an_invoice_and_credits_settle_or_refund(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contact(services, bid)
    q = await founder.post(
        fin(business, "/quotes"),
        json={"contact_id": str(cid), "lines": [{"description": "Brand sprint", "quantity": 2, "unit_minor": 50_000}]},
    )
    assert q.status_code == 201, q.text
    assert q.json()["status"] == "draft"
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    await _approve(founder, business, q.json()["decision_id"], services)
    mail = next(m for m in services.sent_emails[before:] if m["subject"].startswith("Quote "))  # type: ignore[attr-defined]
    token = mail["text"].split("/quote/")[1].split()[0]

    public = await client.get(f"/api/v1/public/quotes/{token}")
    assert public.status_code == 200 and public.json()["status"] == "sent"
    assert (await client.get("/api/v1/public/quotes/bogus")).status_code == 404
    yes = await client.post(f"/api/v1/public/quotes/{token}/answer", json={"accept": True})
    assert yes.json() == {"status": "accepted"}
    twice = await client.post(f"/api/v1/public/quotes/{token}/answer", json={"accept": False})
    assert twice.status_code == 409

    quote = (await founder.get(fin(business, "/quotes"))).json()["items"][0]
    invoices = (await founder.get(fin(business, "/invoices"))).json()["items"]
    inv = next(i for i in invoices if i["id"] == quote["invoice_id"])
    async with services.db.tenant(bid) as s:
        send = await s.scalar(select(Decision.id).where(Decision.action_type == "finance.send_invoice"))
    await _approve(founder, business, str(send), services)  # send the invoice
    inv = next(i for i in (await founder.get(fin(business, "/invoices"))).json()["items"] if i["id"] == inv["id"])
    total = inv["total_minor"]

    # credit part of the open balance: it settles that much
    too_much = await founder.post(
        fin(business, f"/invoices/{inv['id']}/credit-notes"), json={"amount_minor": total + 1, "reason": "x"}
    )
    assert too_much.status_code == 422
    c1 = await founder.post(
        fin(business, f"/invoices/{inv['id']}/credit-notes"),
        json={"amount_minor": total // 4, "reason": "Late delivery"},
    )
    assert c1.status_code == 201, c1.text
    await _approve(founder, business, c1.json()["decision_id"], services)

    # the customer pays the rest, then a further credit can only be a refund
    from projectx.modules.gtm.crm.payments import record_payment

    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        await record_payment(
            s,
            biz,
            provider="stripe",
            external_id="pi_q",
            amount_minor=total - total // 4,
            currency=biz.currency,
            contact_id=cid,
        )
    await Worker(services).run_until_idle()
    inv = next(i for i in (await founder.get(fin(business, "/invoices"))).json()["items"] if i["id"] == inv["id"])
    assert inv["status"] == "paid"
    c2 = await founder.post(
        fin(business, f"/invoices/{inv['id']}/credit-notes"), json={"amount_minor": total // 4, "reason": "Goodwill"}
    )
    await _approve(founder, business, c2.json()["decision_id"], services)
    notes = {n["id"]: n for n in (await founder.get(fin(business, "/credit-notes"))).json()["items"]}
    assert notes[c1.json()["id"]]["credited_minor"] == total // 4 and notes[c1.json()["id"]]["refund_minor"] == 0
    refund = notes[c2.json()["id"]]
    assert refund["refund_minor"] == total // 4 and refund["refund_bill_id"]
    bill = next(x for x in (await founder.get(fin(business, "/bills"))).json()["items"] if x["category"] == "refund")
    await _approve(founder, business, bill["decision_id"], services)
    sheet = (await founder.get(fin(business, "/reports/balance-sheet"))).json()
    assert sheet["balanced"] is True
    pnl = (await founder.get(fin(business, "/reports/pnl"))).json()
    assert pnl["total_income_minor"] == 100_000 - 2 * (100_000 // 4)


async def test_usage_is_billed_once_a_month(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contact(services, bid)
    m = await founder.post(
        fin(business, "/usage/meters"),
        json={"key": "api-calls", "name": "API calls", "unit": "call", "unit_price_minor": 2, "included_units": 100},
    )
    assert m.status_code == 201
    day = date(2026, 11, 10)
    for key, qty in (("e1", 300), ("e2", 50), ("e1", 300)):
        r = await founder.post(
            fin(business, "/usage"),
            json={
                "meter": "api-calls",
                "contact_id": str(cid),
                "quantity": qty,
                "occurred_on": day.isoformat(),
                "idempotency_key": key,
            },
        )
        assert r.status_code == 200
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        assert await selling.bill_usage(s, biz, date(2026, 11, 1)) == 1
        assert await selling.bill_usage(s, biz, date(2026, 11, 1)) == 0
    inv = (await founder.get(fin(business, "/invoices"))).json()["items"][0]
    assert inv["subtotal_minor"] == (350 - 100) * 2 and "beyond 100 included" in inv["lines"][0]["description"]


async def test_forecast_report_investor_update_and_data_room(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        await books.setup(s, biz)
        today = today_in(biz.timezone)
        await books.post(
            s,
            bid,
            entry_date=today - timedelta(days=40),
            memo="Owner money",
            source=("test", uuid.uuid4(), "eq"),
            currency=biz.currency,
            lines=[(books.CASH, 500_000, 0), (books.EQUITY, 0, 500_000)],
        )
        await books.post(
            s,
            bid,
            entry_date=today - timedelta(days=35),
            memo="Hosting",
            source=("test", uuid.uuid4(), "x"),
            currency=biz.currency,
            lines=[(books.OTHER, 90_000, 0), (books.CASH, 0, 90_000)],
        )
    f = (await founder.get(fin(business, "/forecast"))).json()
    assert f["start_cash_minor"] == 410_000 and len(f["weeks"]) == 13
    assert f["weeks"][-1]["closing"] < 410_000  # the usual spend comes out every week

    await planning.weekly(services, bid)
    async with services.db.tenant(bid) as s:
        await s.execute(update(planning.CashForecast).values(made_on=today - timedelta(days=28)))
        biz = await s.get(Business, bid)
        assert biz is not None
        assert await planning.check_forecasts(s, biz, today) == 1
    assert (await founder.get(fin(business, "/forecast"))).json()["past_error_bp"] is not None

    period = (today - timedelta(days=35)).strftime("%Y-%m")
    put = await founder.put(fin(business, f"/budget/{period}"), json={"lines": {"6200": 50_000}})
    assert put.status_code == 200
    bad = await founder.put(fin(business, f"/budget/{period}"), json={"lines": {"9999": 1}})
    assert bad.status_code == 422

    await founder.put(fin(business, "/investors"), json={"emails": ["angel@fund.example"]})
    async with services.db.tenant(bid) as s:  # the report is kept, filed and written up once the month is closed
        s.add(bank.MonthClose(business_id=bid, period=period, status="closed"))
    report = (await founder.get(fin(business, f"/reports/management/{period}"))).json()
    assert report["balance_sheet"]["balanced"] is True
    assert set(report["receivables_by_age"]) == {"current", "1_30", "31_60", "61_90", "over_90"}
    ups = (await founder.get(fin(business, "/investor-updates"))).json()["items"]
    assert len(ups) == 1 and "What went well" in ups[0]["text"]
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    await _approve(founder, business, ups[0]["decision_id"], services)
    assert any(m["to"] == "angel@fund.example" for m in services.sent_emails[before:])  # type: ignore[attr-defined]

    room = (await founder.get(fin(business, "/data-room"))).json()
    assert any(d["title"] == f"Management report {period}" for d in room["documents"])
    link = await founder.post(fin(business, "/data-room/links"), json={"label": "Seed fund", "folders": ["finance"]})
    token = link.json()["url"].rsplit("/", 1)[1]
    listing = (await client.get(f"/api/v1/public/data-room/{token}")).json()
    doc = listing["documents"][0]
    opened = await client.get(f"/api/v1/public/data-room/{token}/{doc['id']}")
    assert opened.status_code == 200 and opened.json()["body"]["period"] == period
    assert (await founder.get(fin(business, "/data-room"))).json()["links"][0]["views"] == 1
    await founder.post(fin(business, f"/data-room/links/{link.json()['id']}/revoke"))
    assert (await client.get(f"/api/v1/public/data-room/{token}")).status_code == 404
