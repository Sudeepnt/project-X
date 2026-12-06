"""Bank statements feed the books, certain lines match by themselves, the rest wait for a person, and a month closes
only when every line is matched and the books agree with the bank; a closed month takes no more entries."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import today_in
from projectx.modules.finance import bank, books
from projectx.modules.finance.models import Bill, Invoice
from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_blueprint_gaps import b


def f(business: dict[str, Any], path: str) -> str:
    return b(business, f"/finance/bank{path}")


def test_statements_parse_from_csv_and_ofx() -> None:
    lines = bank.parse_csv(
        'Date,Narration,Money In,Money Out,Balance\n03/11/2026,Client pay,"1,200.50",,1200.50\n'
        "04/11/2026,Rent,,(300.00),900.50\n"
    )
    assert [(x.amount_minor, x.balance_minor) for x in lines] == [(120_050, 120_050), (-30_000, 90_050)]
    ofx = (
        "<OFX><BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261105<TRNAMT>-12.30<FITID>A1<NAME>Cafe"
        "</STMTTRN><STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261106120000<TRNAMT>99<FITID>A2<MEMO>Refund</STMTTRN>"
        "</BANKTRANLIST></OFX>"
    )
    assert [(x.external_id, x.amount_minor) for x in bank.parse_ofx(ofx)] == [("A1", -1230), ("A2", 9900)]
    with pytest.raises(ValidationFailed):
        bank.parse_csv("Foo,Bar\n1,2\n")


async def test_a_month_is_matched_reconciled_closed_and_reopened(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        await books.setup(s, biz)
        today = today_in(biz.timezone)
        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
        cur = biz.currency
        s.add(
            Invoice(
                business_id=bid,
                number="INV-0042",
                source_key="test:42",
                currency=cur,
                total_minor=11_800,
                subtotal_minor=11_800,
                status="sent",
                issue_date=start,
                due_date=start + timedelta(days=14),
            )
        )
        s.add(
            Bill(
                business_id=bid,
                supplier="Figma",
                category="software",
                source_key="test:figma",
                currency=cur,
                amount_minor=1_500,
                due_date=start + timedelta(days=5),
            )
        )
        await s.flush()
        for memo, lines in (
            ("Issued INV-0042", [(books.AR, 11_800, 0), (books.REVENUE, 0, 11_800)]),
            ("Figma bill", [(books.SOFTWARE, 1_500, 0), (books.AP, 0, 1_500)]),
        ):
            await books.post(
                s, bid, entry_date=start, memo=memo, source=("test", uuid.uuid4(), "x"), currency=cur, lines=lines
            )
    period = start.strftime("%Y-%m")
    acct = await founder.post(f(business, "/accounts"), json={"name": "Main account", "currency": cur})
    assert acct.status_code == 201, acct.text
    d = [(start + timedelta(days=i)).isoformat() for i in (2, 5, 9)]
    csv = (
        "Date,Description,Amount,Balance\n"
        f"{d[0]},Payment INV-0042 from Acme,118.00,118.00\n"
        f"{d[1]},FIGMA SUBSCRIPTION,-15.00,103.00\n"
        f"{d[2]},Coffee beans,-3.00,100.00\n"
    )
    up = await founder.post(
        f(business, f"/accounts/{acct.json()['id']}/statement"), files={"file": ("nov.csv", csv, "text/csv")}
    )
    assert up.status_code == 200, up.text
    assert up.json() == {"lines": 3, "new": 3, "matched": 2, "unmatched": 1}
    again = await founder.post(
        f(business, f"/accounts/{acct.json()['id']}/statement"), files={"file": ("nov.csv", csv, "text/csv")}
    )
    assert again.json()["new"] == 0  # the same statement twice adds nothing
    await Worker(services).run_until_idle()  # the payment is booked the usual way

    not_yet = (await founder.get(f(business, f"/close/{period}"))).json()
    assert not_yet["ready"] is False and not_yet["unmatched"] == 1
    assert (await founder.post(f(business, f"/close/{period}"))).status_code == 409

    lines = (await founder.get(f(business, "/transactions?status=unmatched"))).json()["items"]
    assert len(lines) == 1 and lines[0]["description"] == "Coffee beans"
    wrong = await founder.post(f(business, f"/transactions/{lines[0]['id']}/match"), json={"kind": "account"})
    assert wrong.status_code == 422
    put = await founder.post(
        f(business, f"/transactions/{lines[0]['id']}/match"), json={"kind": "account", "account": "cost"}
    )
    assert put.status_code == 200 and put.json()["status"] == "matched"

    ready = (await founder.get(f(business, f"/close/{period}"))).json()
    assert ready["ready"] is True, ready
    assert ready["bank_balance_minor"] == ready["book_cash_minor"] == 10_000
    async with services.db.tenant(bid) as s:
        inv = (await s.execute(Invoice.__table__.select().where(Invoice.number == "INV-0042"))).one()
        assert inv.status == "paid"

    close = await founder.post(f(business, f"/close/{period}"))
    assert close.status_code == 202, close.text
    card = close.json()["decision_id"]
    assert (await founder.post(b(business, f"/decisions/{card}/approve"), json={})).status_code == 200
    await Worker(services).run_until_idle()
    closes = (await founder.get(f(business, "/closes"))).json()["items"]
    assert closes[0]["status"] == "closed" and closes[0]["days_to_close"] == (today - end).days
    assert closes[0]["report"]["profit_and_loss"]["net_minor"] == 11_800 - 1_500 - 300

    async with services.db.tenant(bid) as s:
        with pytest.raises(ValidationFailed, match="closed through"):
            await books.post(
                s,
                bid,
                entry_date=end,
                memo="late",
                source=("test", uuid.uuid4(), "late"),
                currency=cur,
                lines=[(books.CASH, 100, 0), (books.REVENUE, 0, 100)],
            )

    undo = await founder.post(b(business, f"/decisions/{card}/undo"), json={})
    assert undo.status_code in (200, 202), undo.text
    await Worker(services).run_until_idle()
    assert (await founder.get(f(business, "/closes"))).json()["items"][0]["status"] == "reopened"
    async with services.db.tenant(bid) as s:
        await books.post(
            s,
            bid,
            entry_date=end,
            memo="late but allowed",
            source=("test", uuid.uuid4(), "late"),
            currency=cur,
            lines=[(books.CASH, 100, 0), (books.REVENUE, 0, 100)],
        )
