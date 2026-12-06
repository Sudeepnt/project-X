"""Importing history at onboarding: preview checks every row and writes nothing, commit runs in the background,
invoices and bills land on their own past dates in the books and the ledger, and nothing reaches anyone: no
reminder, no email, no subscriber, no proposal. The same file twice changes nothing."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select

from projectx.modules.finance import books
from projectx.modules.finance.models import Bill, Invoice
from projectx.services import Services
from projectx.spine import history_import as hi
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.twin.models import Contact

TODAY = date.today()


def _d(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def imp(business: dict[str, Any], path: str = "") -> str:
    return f"/api/v1/b/{business['id']}/onboarding/import{path}"


INVOICES = (
    "Date,Total,Paid On,Email,Customer,Number,Currency\n"
    f"{_d(200)},1180.00,{_d(190)},ann@example.com,Ann,A-1,INR\n"
    f"{_d(120)},2360.00,{_d(100)},ann@example.com,Ann,A-2,INR\n"
    f"{_d(60)},590.00,,bob@example.com,Bob,A-3,INR\n"  # open and long overdue
    f"{_d(30)},500.00,yes,,No Email Co,,INR\n"  # paid, no email, no number
    "not a date,100,,,x,,INR\n"
    f"{_d(10)},-5,,,y,,INR\n"
    f"{(TODAY + timedelta(days=3)).isoformat()},100,,,z,,INR\n"
)


async def test_preview_checks_every_row_and_writes_nothing(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bad_kind = await founder.post(imp(business, "/preview"), json={"kind": "payroll", "csv": "a,b\n1,2\n"})
    assert bad_kind.status_code == 422
    no_cols = await founder.post(imp(business, "/preview"), json={"kind": "invoices", "csv": "foo,bar\n1,2\n"})
    assert no_cols.status_code == 422 and "date" in no_cols.text
    r = await founder.post(imp(business, "/preview"), json={"kind": "invoices", "csv": INVOICES})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "previewed" and p["rows"] == 7 and p["valid_rows"] == 4 and p["problem_count"] == 3
    reasons = {x["row"]: x["reason"] for x in p["problems"]}
    assert set(reasons) == {6, 7, 8} and "date" in reasons[6].lower() and "future" in reasons[8]
    assert p["summary"]["paid_minor"] == 118_000 + 236_000 + 50_000 and p["summary"]["open_minor"] == 59_000
    assert p["summary"]["open_rows"] == 1 and p["summary"]["currencies"] == ["INR"]
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(func.count()).select_from(Invoice)) == 0  # a preview writes nothing
        assert await s.scalar(select(func.count()).select_from(Contact)) == 0
    assert (await founder.post(imp(business, f"/{uuid.uuid4()}/commit"))).status_code == 404


async def test_invoices_land_on_their_own_dates_without_reaching_anyone(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    mail_kinds = ["gtm.run_automations", "spine.send_email"]
    async with services.db.session() as s:
        before = await s.scalar(select(func.count()).select_from(Job).where(Job.kind.in_(mail_kinds)))
    p = (await founder.post(imp(business, "/preview"), json={"kind": "invoices", "csv": INVOICES})).json()
    done = await founder.post(imp(business, f"/{p['id']}/commit"))
    assert done.status_code == 200 and done.json()["status"] == "running"
    assert (await founder.post(imp(business, f"/{p['id']}/commit"))).status_code == 409
    await Worker(services).run_until_idle()
    final = (await founder.get(imp(business, f"/{p['id']}"))).json()
    assert final["status"] == "done" and final["created"] == 4 and final["already_there"] == 0

    async with services.db.tenant(bid) as s:
        invoices = list((await s.execute(select(Invoice).order_by(Invoice.issue_date))).scalars())
        assert [i.number for i in invoices][:3] == ["A-1", "A-2", "A-3"] and len(invoices) == 4
        assert [i.status for i in invoices] == ["paid", "paid", "sent", "paid"]
        assert invoices[0].issue_date == TODAY - timedelta(days=200)
        assert invoices[0].paid_at is not None and invoices[0].paid_at.date() == TODAY - timedelta(days=190)
        assert invoices[3].number.startswith("IMP-")
        bal = await books.balances(s)
        assert bal[books.CASH] == 118_000 + 236_000 + 50_000  # money received
        assert bal[books.AR] == 59_000  # still owed
        assert bal[books.REVENUE] + bal[books.TAX] == 118_000 + 236_000 + 59_000 + 50_000
        # revenue is on the issue date, not today
        old = await books.balances(s, end=TODAY - timedelta(days=150))
        assert old[books.REVENUE] + old[books.TAX] == 118_000
        paid_events = list(
            (
                await s.execute(
                    select(LedgerEvent)
                    .where(LedgerEvent.type == "finance.invoice.paid")
                    .order_by(LedgerEvent.occurred_at)
                )
            ).scalars()
        )
        assert len(paid_events) == 3 and paid_events[0].occurred_at.date() == TODAY - timedelta(days=190)
        contacts = {c.email: c for c in (await s.execute(select(Contact))).scalars()}
        assert set(contacts) == {"ann@example.com", "bob@example.com"}
        assert all(
            c.email_status == "unknown" and c.source == "import" and c.stage == "customer" for c in contacts.values()
        )
        # nothing was reacted to: no proposals, no mail, no automations, and the open invoice isn't chased
        assert await s.scalar(select(func.count()).select_from(Decision)) == 0
        open_invoice = invoices[2]
        assert open_invoice.escalated_at is not None and open_invoice.reminders_sent
    async with services.db.session() as s:  # no mail and no automation jobs came from the import
        assert await s.scalar(select(func.count()).select_from(Job).where(Job.kind.in_(mail_kinds))) == before
    async with services.db.tenant(bid) as s:
        assert (await s.get(hi.HistoryImport, uuid.UUID(p["id"]))).source is None  # the file's text isn't kept

    # the same file again changes nothing
    again = (await founder.post(imp(business, "/preview"), json={"kind": "invoices", "csv": INVOICES})).json()
    await founder.post(imp(business, f"/{again['id']}/commit"))
    await Worker(services).run_until_idle()
    second = (await founder.get(imp(business, f"/{again['id']}"))).json()
    assert second["created"] == 0 and second["already_there"] == 4
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(func.count()).select_from(Invoice)) == 4
        assert (await books.balances(s))[books.CASH] == 404_000
        ev = await s.scalar(
            select(func.count()).select_from(LedgerEvent).where(LedgerEvent.type == "spine.history.imported")
        )
        assert ev == 2


async def test_open_invoices_are_chased_only_when_the_owner_says_so(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    csv_text = f"Date,Total,Email\n{_d(90)},1000.00,late@example.com\n"
    p = (
        await founder.post(imp(business, "/preview"), json={"kind": "invoices", "csv": csv_text, "chase_open": True})
    ).json()
    assert p["options"] == {"chase_open": True}
    await founder.post(imp(business, f"/{p['id']}/commit"))
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        inv = await s.scalar(select(Invoice))
        assert inv is not None and inv.escalated_at is None and inv.reminders_sent == [] and inv.status == "sent"


async def test_contacts_and_bills(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    contacts = (
        "Email,Name,Type,Tags\n"
        "a@example.com,A,customer,vip;press\n"
        "b@example.com,B,lead,\n"
        "a@example.com,A again,customer,\n"  # the same person twice in the file
        ",,,\n"
        "bad-email,C,lead,\n"
    )
    p = (await founder.post(imp(business, "/preview"), json={"kind": "contacts", "csv": contacts})).json()
    assert p["valid_rows"] == 3 and p["problem_count"] == 2 and p["summary"]["customers"] == 2
    await founder.post(imp(business, f"/{p['id']}/commit"))
    await Worker(services).run_until_idle()
    done = (await founder.get(imp(business, f"/{p['id']}"))).json()
    assert done["created"] == 2 and done["already_there"] == 1
    async with services.db.tenant(bid) as s:
        a = await s.scalar(select(Contact).where(Contact.email == "a@example.com"))
        assert (
            a is not None and a.tags == ["vip", "press"] and a.unsubscribed_at is None and a.email_status == "unknown"
        )

    bills = (
        f"Supplier,Date,Total,Paid On,Category\n"
        f"Cloud Co,{_d(80)},300.00,{_d(70)},software\n"
        f"Landlord,{_d(40)},5000.00,,rent\n"
    )
    b = (await founder.post(imp(business, "/preview"), json={"kind": "bills", "csv": bills})).json()
    await founder.post(imp(business, f"/{b['id']}/commit"))
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        rows = {x.supplier: x for x in (await s.execute(select(Bill))).scalars()}
        assert rows["Cloud Co"].status == "paid" and rows["Landlord"].status == "open"
        bal = await books.balances(s)
        assert bal[books.SOFTWARE] == 30_000 and bal[books.OTHER] == 500_000 and bal[books.AP] == 500_000
        assert bal[books.CASH] == -30_000
        assert await s.scalar(select(func.count()).select_from(Decision)) == 0


async def test_rows_in_a_closed_month_are_reported_not_written(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.modules.finance.models import FinanceSettings
    from projectx.spine.tenancy.models import Business

    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        b = await s.get(Business, bid)
        assert b is not None
        settings = await books.setup(s, b)
        settings.locked_through = TODAY - timedelta(days=100)
    csv_text = f"Date,Total\n{_d(150)},100.00\n{_d(20)},200.00\n"
    p = (await founder.post(imp(business, "/preview"), json={"kind": "invoices", "csv": csv_text})).json()
    await founder.post(imp(business, f"/{p['id']}/commit"))
    await Worker(services).run_until_idle()
    final = (await founder.get(imp(business, f"/{p['id']}"))).json()
    assert final["status"] == "done" and final["created"] == 1 and final["problem_count"] == 1
    assert "closed" in final["problems"][0]["reason"] and final["problems"][0]["row"] == 2
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(func.count()).select_from(Invoice)) == 1
        assert await s.get(FinanceSettings, bid) is not None
