"""What the "getting paid" screen leans on: lists that name the customer and the card that waits, one invoice whole,
money typed in against the invoice it pays, things charged by use that can be listed and changed, quotes that can be
sent again or taken back, and plain refusals where a bad request used to slip through or crash."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import today_in
from projectx.modules.finance import selling
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.twin.models import Contact, Payment
from tests.conftest import new_business
from tests.test_blueprint_gaps import b

LINE = [{"description": "Design day", "quantity": 2, "unit_minor": 50_000}]
NOBODY = "01a2ab41-0000-7000-8000-000000000000"


def fin(business: dict[str, Any], path: str) -> str:
    return b(business, f"/finance{path}")


async def _contact(services: Services, bid: uuid.UUID, company: str = "Bluegate Studio") -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        c = Contact(
            business_id=bid,
            name="Anita Rao",
            company=company,
            email=f"anita-{uuid.uuid4().hex[:6]}@client.example",
            stage="lead",
        )
        s.add(c)
        await s.flush()
        return c.id


async def _approve(founder: Any, business: dict[str, Any], decision_id: str, services: Services) -> None:
    r = await founder.post(b(business, f"/decisions/{decision_id}/approve"), json={})
    assert r.status_code == 200, r.text
    await Worker(services).run_until_idle()


async def _sent_invoice(founder: Any, business: dict[str, Any], services: Services, cid: uuid.UUID) -> dict[str, Any]:
    made = await founder.post(fin(business, "/invoices"), json={"contact_id": str(cid), "lines": LINE})
    assert made.status_code == 201, made.text
    card = (await founder.post(fin(business, f"/invoices/{made.json()['id']}/send"))).json()["decision_id"]
    await _approve(founder, business, card, services)
    one = await founder.get(fin(business, f"/invoices/{made.json()['id']}"))
    assert one.status_code == 200 and one.json()["status"] == "sent", one.text
    out: dict[str, Any] = one.json()
    return out


async def test_an_invoice_names_its_customer_and_a_second_send_is_the_same_card(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contact(services, bid)
    made = await founder.post(
        fin(business, "/invoices"), json={"contact_id": str(cid), "lines": LINE, "notes": "Net 14"}
    )
    assert made.status_code == 201, made.text
    inv = made.json()
    assert inv["customer_name"] == "Bluegate Studio" and inv["notes"] == "Net 14" and inv["source"] == "manual"
    assert inv["decision_id"] is None and inv["created_at"]

    first = await founder.post(fin(business, f"/invoices/{inv['id']}/send"))
    again = await founder.post(fin(business, f"/invoices/{inv['id']}/send"))
    assert first.json()["decision_id"] and again.json()["decision_id"] == first.json()["decision_id"]
    async with services.db.tenant(bid) as s:
        cards = (await s.execute(select(Decision.id).where(Decision.subject_id == uuid.UUID(inv["id"])))).all()
    assert len(cards) == 1

    listed = (await founder.get(fin(business, "/invoices"))).json()
    assert listed["next_cursor"] is None
    assert listed["items"][0]["decision_id"] == first.json()["decision_id"]
    assert (await founder.get(fin(business, "/invoices?q=bluegate"))).json()["items"][0]["id"] == inv["id"]
    assert (await founder.get(fin(business, "/invoices?q=nobody-by-this-name"))).json()["items"] == []

    # a draft has nothing to pay, so no link is handed out; cancelling it takes its card away too
    assert (await founder.get(fin(business, f"/invoices/{inv['id']}/pay-link"))).status_code == 409
    gone = await founder.post(fin(business, f"/invoices/{inv['id']}/void"))
    assert gone.json()["status"] == "void"
    assert (await founder.get(fin(business, f"/invoices/{inv['id']}/pay-link"))).status_code == 409
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(Decision.status).where(Decision.id == cards[0][0])) == "cancelled"
    assert (await founder.get(fin(business, f"/invoices/{NOBODY}"))).status_code == 404


async def test_invoices_come_in_pages(services: Services, founder: Any, business: dict[str, Any]) -> None:
    for _ in range(3):
        assert (await founder.post(fin(business, "/invoices"), json={"lines": LINE})).status_code == 201
    one = (await founder.get(fin(business, "/invoices?limit=2"))).json()
    assert len(one["items"]) == 2 and one["next_cursor"]
    two = (await founder.get(fin(business, f"/invoices?limit=2&cursor={one['next_cursor']}"))).json()
    assert len(two["items"]) == 1 and two["next_cursor"] is None
    assert {i["id"] for i in one["items"]}.isdisjoint({i["id"] for i in two["items"]})


async def test_a_customer_that_is_not_there_is_refused_in_plain_words(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contact(services, bid)
    for path, body in (
        ("/invoices", {"contact_id": NOBODY, "lines": LINE}),
        ("/quotes", {"contact_id": NOBODY, "lines": LINE}),
    ):
        r = await founder.post(fin(business, path), json=body)
        assert r.status_code == 422 and "contacts" in r.json()["detail"], r.text

    meter = {"key": "extra_kg", "name": "Extra coffee", "unit": "kg", "unit_price_minor": 90_000, "included_units": 2}
    assert (await founder.post(fin(business, "/usage/meters"), json=meter)).status_code == 201
    twice = await founder.post(fin(business, "/usage/meters"), json=meter)
    assert twice.status_code == 409 and "already" in twice.json()["detail"]
    use = {"meter": "extra_kg", "quantity": 5, "idempotency_key": "k1"}
    ghost = await founder.post(fin(business, "/usage"), json=use | {"contact_id": NOBODY})
    assert ghost.status_code == 422
    assert (await founder.post(fin(business, "/usage"), json=use | {"contact_id": str(cid)})).json() == {
        "recorded": True
    }

    # the things charged for can be listed, with this month's count, and the month's use says what it comes to
    listed = (await founder.get(fin(business, "/usage/meters"))).json()["items"]
    assert [(m["key"], m["used_this_month"], m["status"]) for m in listed] == [("extra_kg", 5, "active")]
    month = (await founder.get(fin(business, "/usage"))).json()
    (row,) = month["items"]
    assert row["customer_name"] == "Bluegate Studio" and row["quantity"] == 5 and row["billable_units"] == 3
    assert row["amount_minor"] == 3 * 90_000 and month["more"] is False and month["invoiced_on"].endswith("-01")
    assert month["is_current"] is True and month["starts_on"].endswith("-01")
    earlier = (await founder.get(fin(business, f"/usage?month={month['previous_month']}"))).json()
    assert earlier["items"] == [] and earlier["next_month"] == month["month"] and earlier["is_current"] is False
    assert (await founder.get(fin(business, "/usage?month=nonsense"))).status_code == 422

    changed = await founder.put(
        fin(business, f"/usage/meters/{listed[0]['id']}"), json={"unit_price_minor": 80_000, "status": "off"}
    )
    assert changed.status_code == 200 and changed.json()["unit_price_minor"] == 80_000
    assert changed.json()["status"] == "off" and changed.json()["name"] == "Extra coffee"
    stopped = await founder.post(fin(business, "/usage"), json=use | {"contact_id": str(cid), "idempotency_key": "k2"})
    assert stopped.status_code == 404
    assert (await founder.put(fin(business, f"/usage/meters/{NOBODY}"), json={"name": "Gone"})).status_code == 404


async def test_money_typed_in_pays_the_invoice_it_names(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contact(services, bid)
    older = await _sent_invoice(founder, business, services, cid)
    newer = await _sent_invoice(founder, business, services, cid)
    total = newer["total_minor"]

    too_much = await founder.post(fin(business, f"/invoices/{newer['id']}/payments"), json={"amount_minor": total + 1})
    assert too_much.status_code == 422 and "still owed" in too_much.json()["detail"]
    future = await founder.post(
        fin(business, f"/invoices/{newer['id']}/payments"),
        json={"amount_minor": 100, "paid_on": (today_in("Asia/Kolkata") + timedelta(days=2)).isoformat()},
    )
    assert future.status_code == 422
    for bad in (0, -5):
        assert (
            await founder.post(fin(business, f"/invoices/{newer['id']}/payments"), json={"amount_minor": bad})
        ).status_code == 422

    body = {"amount_minor": 40_000, "reference": "NEFT-0042", "paid_on": today_in("Asia/Kolkata").isoformat()}
    paid = await founder.post(fin(business, f"/invoices/{newer['id']}/payments"), json=body)
    assert paid.status_code == 201, paid.text
    assert paid.json()["customer_name"] == "Bluegate Studio" and paid.json()["counted_before"] is False
    same = await founder.post(fin(business, f"/invoices/{newer['id']}/payments"), json=body)
    assert same.json()["id"] == paid.json()["id"] and same.json()["counted_before"] is True
    await Worker(services).run_until_idle()

    one = (await founder.get(fin(business, f"/invoices/{newer['id']}"))).json()
    assert one["status"] == "partially_paid" and one["paid_minor"] == 40_000 and one["credited_minor"] == 0
    assert [p["amount_minor"] for p in one["payments"]] == [40_000]
    assert (await founder.get(fin(business, f"/invoices/{older['id']}"))).json()["paid_minor"] == 0

    listed = (await founder.get(fin(business, "/payments"))).json()
    assert listed["items"][0]["invoice_number"] == newer["number"] and listed["next_cursor"] is None
    assert (await founder.get(fin(business, f"/payments?invoice_id={older['id']}"))).json()["items"] == []

    # a credit is told apart from money: both settle the invoice, only one arrived
    credit = await founder.post(
        fin(business, f"/invoices/{newer['id']}/credit-notes"), json={"amount_minor": 10_000, "reason": "Late delivery"}
    )
    assert credit.status_code == 201 and credit.json()["invoice_number"] == newer["number"]
    assert credit.json()["reason"] == "Late delivery" and credit.json()["decision_id"]
    await _approve(founder, business, credit.json()["decision_id"], services)
    one = (await founder.get(fin(business, f"/invoices/{newer['id']}"))).json()
    assert one["paid_minor"] == 50_000 and one["credited_minor"] == 10_000
    assert one["can_credit_minor"] == total - 10_000
    # a credit that was turned down takes up no room: the next one can still be for all that is left
    turned = await founder.post(
        fin(business, f"/invoices/{newer['id']}/credit-notes"), json={"amount_minor": total - 10_000, "reason": "No"}
    )
    assert (await founder.get(fin(business, f"/invoices/{newer['id']}"))).json()["can_credit_minor"] == 0
    no = await founder.post(
        b(business, f"/decisions/{turned.json()['decision_id']}/reject"), json={"reason_code": "not_needed"}
    )
    assert no.status_code == 200, no.text
    assert (await founder.get(fin(business, f"/invoices/{newer['id']}"))).json()["can_credit_minor"] == total - 10_000
    assert one["credit_notes"][0]["status"] == "issued" and one["credit_notes"][0]["decision_id"] is None
    notes = (await founder.get(fin(business, f"/credit-notes?invoice_id={newer['id']}"))).json()["items"]
    # a link that names a record by id alone finds what it is: a credit and a payment open their invoice
    for rid, kind in ((newer["id"], "invoice"), (notes[0]["id"], "credit_note"), (paid.json()["id"], "payment")):
        found = (await founder.get(fin(business, f"/receivables/{rid}"))).json()
        assert found["kind"] == kind and found["invoice_id"] == newer["id"], found
    assert (await founder.get(fin(business, f"/receivables/{NOBODY}"))).status_code == 404
    assert notes[0]["customer_name"] == "Bluegate Studio" and notes[0]["currency"] == "INR"

    link = await founder.get(fin(business, f"/invoices/{newer['id']}/pay-link"))
    assert link.status_code == 200 and "/pay/" in link.json()["url"]

    top = (await founder.get(fin(business, "/receivables"))).json()
    own = top["totals"][0]
    assert own["currency"] == "INR" and own["open_invoices"] == 2
    assert own["owed_minor"] == older["total_minor"] + total - 50_000
    assert own["received_month_minor"] == 40_000 and own["overdue_minor"] == 0
    assert top["waiting_for_yes"] == 0 and top["takes_online_payments"] is False and top["says_how_to_pay"] is False

    # a paid or unsent invoice takes no more money
    draft = (await founder.post(fin(business, "/invoices"), json={"lines": LINE})).json()
    not_yet = await founder.post(fin(business, f"/invoices/{draft['id']}/payments"), json={"amount_minor": 100})
    assert not_yet.status_code == 409 and "sent" in not_yet.json()["detail"]


async def test_a_typed_payment_is_more_than_zero_and_a_refund_is_kept_as_a_minus(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contact(services, bid)
    for bad in (-5, 0):
        r = await founder.post(b(business, "/gtm/payments"), json={"amount_minor": bad, "contact_id": str(cid)})
        assert r.status_code == 422 and "more than zero" in r.json()["detail"], r.text
    ghost = await founder.post(b(business, "/gtm/payments"), json={"amount_minor": 500, "contact_id": NOBODY})
    assert ghost.status_code == 422
    inv = await _sent_invoice(founder, business, services, cid)
    back = await founder.post(
        b(business, "/gtm/payments"), json={"amount_minor": 700, "contact_id": str(cid), "kind": "refund"}
    )
    assert back.status_code == 201 and back.json()["amount_minor"] == -700 and back.json()["status"] == "refunded"
    await Worker(services).run_until_idle()
    # money given back is never set against an open invoice as if it had come in
    assert (await founder.get(fin(business, f"/invoices/{inv['id']}"))).json()["paid_minor"] == 0
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(Payment.invoice_id).where(Payment.id == uuid.UUID(back.json()["id"]))) is None


async def test_a_quote_gives_its_link_and_can_be_sent_again_or_taken_back(
    services: Services, founder: Any, business: dict[str, Any], client: Any
) -> None:
    bid = uuid.UUID(business["id"])
    cid = await _contact(services, bid)
    made = await founder.post(
        fin(business, "/quotes"), json={"contact_id": str(cid), "lines": LINE, "notes": "Spring refresh"}
    )
    assert made.status_code == 201, made.text
    q = made.json()
    assert q["customer_name"] == "Bluegate Studio" and q["notes"] == "Spring refresh" and q["decision_id"]
    assert q["customer_url"] is None  # nothing to open before it is sent

    # turned down: it is a draft with no card; asking again makes one card, asking twice still one
    no = await founder.post(b(business, f"/decisions/{q['decision_id']}/reject"), json={"reason_code": "bad_timing"})
    assert no.status_code == 200, no.text
    listed = (await founder.get(fin(business, "/quotes"))).json()
    assert listed["items"][0]["status"] == "draft" and listed["items"][0]["decision_id"] is None
    again = await founder.post(fin(business, f"/quotes/{q['id']}/send"))
    assert again.status_code == 200 and again.json()["decision_id"] not in (None, q["decision_id"])
    twice = await founder.post(fin(business, f"/quotes/{q['id']}/send"))
    assert twice.json()["decision_id"] == again.json()["decision_id"]

    await _approve(founder, business, again.json()["decision_id"], services)
    sent = (await founder.get(fin(business, f"/quotes/{q['id']}"))).json()
    assert (await founder.get(fin(business, f"/receivables/{q['id']}"))).json()["kind"] == "quote"
    assert sent["status"] == "sent" and sent["decision_id"] is None
    web = services.settings.web_url
    assert sent["customer_url"].startswith(f"{web}/quote/")
    token = sent["customer_url"].rsplit("/", 1)[1]
    assert (await founder.post(fin(business, f"/quotes/{q['id']}/send"))).status_code == 422
    seen = await client.get(f"/api/v1/public/quotes/{token}")
    assert seen.status_code == 200 and seen.json()["status"] == "sent" and seen.json()["answered_at"] is None
    assert "notes" not in seen.json() and "customer_name" not in seen.json()

    # taken back: the customer's page says so and can no longer accept
    back = await founder.post(fin(business, f"/quotes/{q['id']}/withdraw"))
    assert back.status_code == 200 and back.json()["status"] == "withdrawn"
    assert (await client.get(f"/api/v1/public/quotes/{token}")).json()["status"] == "withdrawn"
    late = await client.post(f"/api/v1/public/quotes/{token}/answer", json={"accept": True})
    assert late.status_code == 409
    assert (await founder.post(fin(business, f"/quotes/{q['id']}/withdraw"))).status_code == 409

    # a draft taken back loses its card
    other = (await founder.post(fin(business, "/quotes"), json={"lines": LINE})).json()
    dropped = await founder.post(fin(business, f"/quotes/{other['id']}/withdraw"))
    assert dropped.json()["status"] == "withdrawn"
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(Decision.status).where(Decision.id == uuid.UUID(other["decision_id"]))) == (
            "cancelled"
        )

    # past its date the customer's page already says expired, before the nightly check
    third = (await founder.post(fin(business, "/quotes"), json={"lines": LINE})).json()
    await _approve(founder, business, third["decision_id"], services)
    third = (await founder.get(fin(business, f"/quotes/{third['id']}"))).json()
    async with services.db.tenant(bid) as s:
        await s.execute(
            update(selling.Quote)
            .where(selling.Quote.id == uuid.UUID(third["id"]))
            .values(valid_until=today_in("Asia/Kolkata") - timedelta(days=1))
        )
    old = await client.get(f"/api/v1/public/quotes/{third['customer_url'].rsplit('/', 1)[1]}")
    assert old.json()["status"] == "expired"


async def test_the_customer_details_form_comes_from_the_server(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    cid = await _contact(services, uuid.UUID(business["id"]))
    plain = (await founder.get(fin(business, f"/customers/{cid}/billing"))).json()
    assert plain["form"]["states"] == [] and plain["form"]["tax_number_label"] == "Tax number"

    india = await new_business(founder, country="IN")
    there = await _contact(services, uuid.UUID(india["id"]))
    form = (await founder.get(fin(india, f"/customers/{there}/billing"))).json()["form"]
    assert form["tax_number_label"] == "GSTIN" and {"code": "29", "name": "Karnataka"} in form["states"]
    saved = await founder.put(
        fin(india, f"/customers/{there}/billing"), json={"legal_name": "Bluegate Studio LLP", "state": "29"}
    )
    assert saved.status_code == 200 and saved.json()["state_name"] and saved.json()["form"]["states"]

    subs = (await founder.get(fin(business, "/subscriptions"))).json()
    assert subs == {"items": [], "next_cursor": None}
