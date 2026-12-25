"""What the Books screens lean on: honest errors instead of crashes, a month end that can really be closed (last
day included, one card only, plain words when it isn't ready), reports that save nothing until the month is closed,
a data room that takes files, hands out a page address and checks whose file it is, and lists that go on past the
first answer."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from projectx.kernel.errors import NotFound
from projectx.kernel.time import today_in
from projectx.modules.finance import bank, books, planning
from projectx.modules.finance.models import Bill, Invoice, TaxFiling
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_blueprint_gaps import b


def fin(business: dict[str, Any], path: str) -> str:
    return b(business, f"/finance{path}")


async def _last_month(services: Services, bid: uuid.UUID) -> tuple[date, date, str]:
    """The books set up, and last month's first day, last day and currency."""
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        await books.setup(s, biz)
        end = today_in(biz.timezone).replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end, biz.currency


async def _statement(founder: Any, business: dict[str, Any], account_id: str, csv: str) -> dict[str, Any]:
    r = await founder.post(
        fin(business, f"/bank/accounts/{account_id}/statement"), files={"file": ("bank.csv", csv, "text/csv")}
    )
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


async def test_a_month_with_money_on_its_last_day_closes_once_and_says_why_not_in_plain_words(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    start, end, cur = await _last_month(services, bid)
    period = start.strftime("%Y-%m")
    acct = (await founder.post(fin(business, "/bank/accounts"), json={"name": "Main account", "currency": cur})).json()
    up = await _statement(
        founder,
        business,
        acct["id"],
        f"Date,Description,Amount,Balance\n{end.isoformat()},Owner pays in,5000.00,5000.00\n"
        f"{end.isoformat()},Card machine fee,-12.00,4988.00\n",
    )
    assert up["new"] == 2 and up["unmatched"] == 2

    # a reference that is not an id is a plain "no", never a crash
    first = (await founder.get(fin(business, "/bank/transactions?status=unmatched&limit=1"))).json()
    assert first["counts"] == {"unmatched": 2} and first["next_cursor"]
    assert {a["key"] for a in first["accounts"]["out"]} == set(bank.EXPENSE_ACCOUNTS)
    assert [a["key"] for a in first["accounts"]["in"]] == list(bank.INCOME_ACCOUNTS)
    second = (
        await founder.get(fin(business, f"/bank/transactions?status=unmatched&limit=1&cursor={first['next_cursor']}"))
    ).json()
    assert second["next_cursor"] is None and "counts" not in second
    lines = first["items"] + second["items"]
    assert len({x["id"] for x in lines}) == 2
    bad = await founder.post(
        fin(business, f"/bank/transactions/{lines[0]['id']}/match"), json={"kind": "bill", "ref": "Card machine"}
    )
    assert bad.status_code == 422, bad.text

    # not ready: the reason is a sentence a person can read
    no = await founder.post(fin(business, f"/bank/close/{period}"))
    assert no.status_code == 409
    assert "not sorted yet" in no.json()["detail"] and "_" not in no.json()["detail"]

    for line in lines:
        account = "equity" if line["amount_minor"] > 0 else "payment_fees"
        ok = await founder.post(
            fin(business, f"/bank/transactions/{line['id']}/match"), json={"kind": "account", "account": account}
        )
        assert ok.status_code == 200, ok.text

    # the last day of the month counts: the books and the bank agree, and the month's costs include that day
    check = (await founder.get(fin(business, f"/bank/close/{period}"))).json()
    assert check["bank_balance_minor"] == check["book_cash_minor"] == 498_800 and check["ready"] is True, check
    close = await founder.post(fin(business, f"/bank/close/{period}"))
    assert close.status_code == 202, close.text
    assert close.json()["report"]["profit_and_loss"]["total_expenses_minor"] == 1_200

    # a second bank account added today, with nothing in it by then, does not make last month unknowable
    await founder.post(fin(business, "/bank/accounts"), json={"name": "Savings", "currency": cur})
    still = (await founder.get(fin(business, f"/bank/close/{period}"))).json()
    assert still["bank_balance_minor"] == 498_800 and still["checks"]["books_agree_with_the_bank"] is True

    # asking again while the card waits does not make a second card
    again = await founder.post(fin(business, f"/bank/close/{period}"))
    assert again.status_code == 409 and "already waiting" in again.json()["detail"]
    async with services.db.tenant(bid) as s:
        cards = await s.scalar(
            select(func.count()).select_from(Decision).where(Decision.action_type == "finance.close_month")
        )
    assert cards == 1


async def test_a_draft_invoice_written_in_the_month_holds_the_close(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    start, _end, cur = await _last_month(services, bid)
    period = start.strftime("%Y-%m")
    assert (await founder.get(fin(business, f"/bank/close/{period}"))).json()["draft_invoices"] == 0
    async with services.db.tenant(bid) as s:
        s.add(
            Invoice(
                business_id=bid,
                number="DRAFT-1",
                source_key="test:draft",
                currency=cur,
                total_minor=5_000,
                subtotal_minor=5_000,
                status="draft",
                created_at=datetime.combine(start + timedelta(days=3), datetime.min.time(), tzinfo=UTC),
            )
        )
    check = (await founder.get(fin(business, f"/bank/close/{period}"))).json()
    assert check["draft_invoices"] == 1 and check["checks"]["no_draft_invoices_left_in_the_month"] is False


async def test_a_bill_the_bank_shows_as_paid_no_longer_asks_to_be_paid(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    _start, _end, cur = await _last_month(services, bid)
    due = today_in("Asia/Kolkata") + timedelta(days=5)
    made = await founder.post(
        fin(business, "/bills"),
        json={"supplier": "Lantern Print Works", "amount_minor": 42_000, "due_date": due.isoformat(), "notes": "Menus"},
    )
    assert made.status_code == 201, made.text
    bill = made.json()
    assert bill["notes"] == "Menus" and bill["paid_at"] is None and bill["created_at"]
    acct = (await founder.post(fin(business, "/bank/accounts"), json={"name": "Main account", "currency": cur})).json()
    day = today_in("Asia/Kolkata").isoformat()
    up = await _statement(
        founder, business, acct["id"], f"Date,Description,Amount\n{day},LANTERN PRINT WORKS,-420.00\n"
    )
    assert up["matched"] == 1
    async with services.db.tenant(bid) as s:
        card = await s.get(Decision, uuid.UUID(bill["decision_id"]))
        assert card is not None and card.status == "cancelled"
    listed = (await founder.get(fin(business, "/bills?status=paid"))).json()
    assert [x["supplier"] for x in listed["items"]] == ["Lantern Print Works"] and listed["items"][0]["paid_at"]
    # the sorted line says what it paid, in words
    sorted_lines = (await founder.get(fin(business, "/bank/transactions?status=matched"))).json()["items"]
    assert sorted_lines[0]["matched"]["type"] == "bill" and sorted_lines[0]["matched"]["label"] == "Lantern Print Works"
    # each can be opened by its id (a link from a notice or a card), and an unknown id is a plain "not found"
    one = (await founder.get(fin(business, f"/bank/transactions/{sorted_lines[0]['id']}"))).json()
    assert one["matched"]["label"] == "Lantern Print Works"
    assert (await founder.get(fin(business, f"/bills/{bill['id']}"))).json()["status"] == "paid"
    assert (await founder.get(fin(business, f"/bills/{uuid.uuid4()}"))).status_code == 404
    found = (await founder.get(fin(business, f"/records/{bill['id']}"))).json()
    assert found["kind"] == "bill"
    assert (await founder.get(fin(business, f"/records/{sorted_lines[0]['id']}"))).json()["kind"] == "bank_transaction"
    assert (await founder.get(fin(business, f"/records/{uuid.uuid4()}"))).status_code == 404
    # a bill the bank has paid once cannot be matched to a second bank line
    await _statement(founder, business, acct["id"], f"Date,Description,Amount\n{day},TRANSFER OUT 7741,-420.00\n")
    spare = (await founder.get(fin(business, "/bank/transactions?status=unmatched"))).json()["items"][0]
    twice = await founder.post(
        fin(business, f"/bank/transactions/{spare['id']}/match"), json={"kind": "bill", "ref": bill["id"]}
    )
    assert twice.status_code == 422 and "already matched" in twice.json()["detail"]
    assert (await founder.get(fin(business, f"/bank/transactions/{uuid.uuid4()}"))).status_code == 404


async def test_bills_go_on_past_the_first_answer_and_name_the_kinds_a_person_can_pick(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        for i in range(5):
            s.add(
                Bill(
                    business_id=bid,
                    supplier=f"Supplier {i}",
                    source_key=f"test:{i}",
                    currency="INR",
                    amount_minor=1_000 + i,
                    due_date=date(2026, 3, 1) + timedelta(days=i // 2),  # two share a day
                )
            )
    seen: list[str] = []
    cursor = ""
    for _ in range(5):
        page = (await founder.get(fin(business, f"/bills?limit=2{cursor}"))).json()
        seen += [x["supplier"] for x in page["items"]]
        if not page["next_cursor"]:
            break
        cursor = f"&cursor={page['next_cursor']}"
    assert sorted(seen) == [f"Supplier {i}" for i in range(5)] and len(seen) == 5
    newest = (await founder.get(fin(business, "/bills?sort=-due&limit=1"))).json()
    assert newest["items"][0]["supplier"] == "Supplier 4"
    assert {k["key"] for k in newest["kinds"]} == {"cost", "software", "rent", "other"}
    assert all(k["label"] for k in newest["kinds"])


async def test_a_month_that_is_not_a_month_is_a_plain_no_and_a_plan_names_its_lines(
    founder: Any, business: dict[str, Any]
) -> None:
    for path in ("/reports/management/2026-13", "/budget/abc", "/budget/2026-1"):
        r = await founder.get(fin(business, path))
        assert r.status_code == 422 and r.json()["detail"] == "Use YYYY-MM", (path, r.text)
    assert (await founder.put(fin(business, "/budget/2026-1"), json={"lines": {}})).status_code == 422
    below = await founder.put(fin(business, "/budget/2026-11"), json={"lines": {"6100": -500}})
    assert below.status_code == 422 and "below zero" in below.json()["detail"]

    assert (await founder.put(fin(business, "/budget/2026-11"), json={"lines": {"4000": 9_000}})).status_code == 200
    plan = (await founder.get(fin(business, "/budget/2026-11"))).json()
    assert plan["currency"] == "INR"
    assert plan["lines"][0]["kind"] == "income" and plan["lines"][0]["variance_minor"] == -9_000
    kinds = {a["code"]: a["kind"] for a in plan["accounts"]}
    assert kinds["4000"] == "income" and kinds["6200"] == "expense" and "1000" not in kinds

    sheet = (await founder.get(fin(business, "/reports/balance-sheet"))).json()
    assert sheet["lines"] == [] and sheet["profit_so_far_minor"] == 0 and sheet["balanced"] is True


async def test_looking_at_a_month_saves_nothing_until_it_is_closed_then_the_copy_keeps_up(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    start, end, cur = await _last_month(services, bid)
    period = start.strftime("%Y-%m")
    put = await founder.put(fin(business, "/investors"), json={"emails": ["angel@fund.example"]})
    assert put.status_code == 200
    assert (await founder.get(fin(business, "/investors"))).json() == {"emails": ["angel@fund.example"]}

    # opened before the close: the numbers are shown, nothing is kept, nobody is asked to send anything
    early = (await founder.get(fin(business, f"/reports/management/{period}"))).json()
    assert early["closed"] is False and early["period"] == period
    assert (await founder.get(fin(business, "/data-room"))).json()["documents"] == []
    assert (await founder.get(fin(business, "/investor-updates"))).json()["items"] == []

    # the month closes: the report is filed, and the investor update is drafted
    acct = (await founder.post(fin(business, "/bank/accounts"), json={"name": "Main account", "currency": cur})).json()
    await _statement(
        founder,
        business,
        acct["id"],
        f"Date,Description,Amount,Balance\n{end.isoformat()},Owner pays in,900.00,900.00\n",
    )
    line = (await founder.get(fin(business, "/bank/transactions?status=unmatched"))).json()["items"][0]
    await founder.post(
        fin(business, f"/bank/transactions/{line['id']}/match"), json={"kind": "account", "account": "equity"}
    )
    close = await founder.post(fin(business, f"/bank/close/{period}"))
    assert close.status_code == 202, close.text
    ok = await founder.post(b(business, f"/decisions/{close.json()['decision_id']}/approve"), json={})
    assert ok.status_code == 200, ok.text
    await Worker(services).run_until_idle()

    ups = (await founder.get(fin(business, "/investor-updates"))).json()["items"]
    assert len(ups) == 1 and ups[0]["period"] == period and ups[0]["subject"] and ups[0]["sent_at"] is None
    room = (await founder.get(fin(business, "/data-room"))).json()
    assert [d["title"] for d in room["documents"]] == [f"Management report {period}"]

    # the copy investors open follows the books
    link = await founder.post(fin(business, "/data-room/links"), json={"label": "Seed fund", "folders": ["finance"]})
    assert link.status_code == 201, link.text
    url = link.json()["url"]
    assert "/data-room/" in url and "/api/" not in url  # a page, not raw data
    token = url.rsplit("/", 1)[1]
    listing = (await client.get(f"/api/v1/public/data-room/{token}")).json()
    assert listing["from"] == business["name"] and listing["documents"][0]["source"] == "report"
    await founder.put(fin(business, f"/budget/{period}"), json={"lines": {"6200": 7_700}})
    fresh = (await founder.get(fin(business, f"/reports/management/{period}"))).json()
    assert fresh["closed"] is True and fresh["budget_variance"][0]["budget_minor"] == 7_700
    opened = (await client.get(f"/api/v1/public/data-room/{token}/{listing['documents'][0]['id']}")).json()
    assert opened["body"]["budget_variance"][0]["budget_minor"] == 7_700


async def test_the_data_room_takes_a_file_gives_the_link_again_and_checks_whose_file_it_is(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    up = await founder.post(
        fin(business, "/data-room/documents/upload"),
        data={"folder": "legal", "title": ""},
        files={"file": ("Founders agreement.pdf", pdf, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    assert up.json()["title"] == "Founders agreement" and up.json()["folder"] == "legal"
    not_a_document = await founder.post(
        fin(business, "/data-room/documents/upload"),
        data={"folder": "legal"},
        files={"file": ("run.sh", b"#!/bin/sh\necho hi\n", "text/plain")},
    )
    assert not_a_document.status_code == 422
    wrong_folder = await founder.post(
        fin(business, "/data-room/documents/upload"),
        data={"folder": "secrets"},
        files={"file": ("a.pdf", pdf, "application/pdf")},
    )
    assert wrong_folder.status_code == 422

    # a stored file can be filed by name only when it is this business's own
    other = await new_business(founder)
    theirs = await founder.post(
        fin(business, "/data-room/documents"),
        json={"folder": "legal", "title": "Not ours", "blob_key": f"{other['id']}/assets/x.pdf"},
    )
    assert theirs.status_code == 422, theirs.text

    odd = await founder.post(
        fin(business, "/data-room/links"), json={"label": "Odd", "folders": ["secrets", "finance"], "days": 1}
    )
    assert odd.status_code == 422
    made = await founder.post(
        fin(business, "/data-room/links"), json={"label": "Riverbend Angels", "folders": ["legal", "legal"], "days": 7}
    )
    assert made.status_code == 201, made.text
    room = (await founder.get(fin(business, "/data-room"))).json()
    assert room["links"][0]["url"] == made.json()["url"] and room["links"][0]["folders"] == ["legal"]

    token = made.json()["url"].rsplit("/", 1)[1]
    listing = (await client.get(f"/api/v1/public/data-room/{token}")).json()
    assert [d["source"] for d in listing["documents"]] == ["upload"]
    opened = (await client.get(f"/api/v1/public/data-room/{token}/{up.json()['id']}")).json()
    assert opened["body"] is None and "/files/" in opened["download"]
    key = f"{business['id']}/data-room/{up.json()['id']}.pdf"
    assert (await services.blobs.get(key))[0] == pdf

    # taking a document out: the link stops showing it and the file is gone
    assert (await founder.delete(fin(business, f"/data-room/documents/{up.json()['id']}"))).status_code == 204
    assert (await client.get(f"/api/v1/public/data-room/{token}")).json()["documents"] == []
    assert (await client.get(f"/api/v1/public/data-room/{token}/{up.json()['id']}")).status_code == 404
    with pytest.raises(NotFound):
        await services.blobs.get(key)
    assert (await founder.delete(fin(business, f"/data-room/documents/{up.json()['id']}"))).status_code == 404

    assert (await founder.post(fin(business, f"/data-room/links/{made.json()['id']}/revoke"))).status_code == 200
    assert (await founder.get(fin(business, "/data-room"))).json()["links"][0]["url"] is None


async def test_a_tax_return_points_to_its_card(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    card = uuid.uuid4()
    async with services.db.tenant(bid) as s:
        s.add(
            TaxFiling(
                business_id=bid,
                period_start=date(2026, 10, 1),
                period_end=date(2026, 10, 31),
                due_date=date(2026, 11, 20),
                tax_name="Tax",
                output_tax_minor=1_800,
                currency="INR",
                decision_id=card,
            )
        )
    item = (await founder.get(fin(business, "/tax"))).json()["items"][0]
    assert item["decision_id"] == str(card) and item["filed_at"] is None and item["status"] == "ready"
    assert planning.FOLDERS[0] == "finance"


def test_a_statement_printed_newest_first_is_read_oldest_first() -> None:
    day = date(2026, 11, 30)
    up = [
        bank.Line("a", day, 500_000, "In", 500_000),
        bank.Line("b", day, -1_200, "Fee", 498_800),
    ]
    assert [x.external_id for x in bank._oldest_first(up)] == ["a", "b"]
    assert [x.external_id for x in bank._oldest_first(up[::-1])] == ["a", "b"]  # same day: the balance says which
    later = bank.Line("c", date(2026, 12, 1), -300, "Tea", None)
    assert [x.external_id for x in bank._oldest_first([later, up[1], up[0]])] == ["a", "b", "c"]  # the dates say which
