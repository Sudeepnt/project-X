"""India's GST on invoices: GSTINs checked, CGST and SGST within a state, IGST between states and abroad, the
parties kept as issued, and the right tax chosen in the books app."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from projectx.modules.finance import accounting as acc
from projectx.modules.finance import books_sync, gst
from projectx.modules.finance.models import BillingDetails, Invoice
from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.service import Actor
from projectx.spine.twin.models import Contact
from tests.conftest import new_business


def gstin(state: str, pan: str = "ABCDE1234F") -> str:
    first = f"{state}{pan}1Z"
    return first + gst.check_char(first)


def test_gstins_are_checked_and_name_their_state() -> None:
    assert gst.valid_gstin("27AAPFU0939F1ZV")  # the example in the GST portal's own help
    assert gst.state_of(" 27aapfu0939f1zv ") == "27"
    assert not gst.valid_gstin("27AAPFU0939F1ZW")  # one character off
    assert not gst.valid_gstin("25AAPFU0939F1ZV")  # no such state
    assert not gst.valid_gstin("27AAPFU0939F1Z")
    assert gst.label("29") == "29-Karnataka" and gst.label("99") is None


def test_one_state_halves_the_tax_another_state_or_abroad_is_igst() -> None:
    same = gst.supply("29", None, "29", 1800, 1801)
    assert same.place == "29" and not same.interstate
    assert same.lines == [
        {"name": "CGST", "rate_bp": 900, "minor": 900},
        {"name": "SGST", "rate_bp": 900, "minor": 901},  # the odd paisa goes to one half; the parts add up
    ]
    other = gst.supply("29", "IN", "27", 1800, 1800)
    assert other.place == "27" and other.lines == [{"name": "IGST", "rate_bp": 1800, "minor": 1800}]
    abroad = gst.supply("29", "US", None, 1800, 1800)
    assert abroad.place is None and abroad.interstate and abroad.lines[0]["name"] == "IGST"
    unknown = gst.supply("29", None, None, 1800, 1800)  # no address on record: the supplier's own state
    assert unknown.place == "29" and [t["name"] for t in unknown.lines] == ["CGST", "SGST"]
    assert [t["name"] for t in gst.supply("04", None, "04", 500, 100).lines] == ["CGST", "UTGST"]
    assert gst.supply("29", None, "27", 0, 0).lines == []


async def test_invoices_carry_their_place_of_supply_taxes_and_parties(services: Services, founder: Any) -> None:
    business = await new_business(founder, country="IN")
    base = f"/api/v1/b/{business['id']}"
    fin = f"{base}/finance"
    mine = gstin("29")
    bad = await founder.put(f"{fin}/settings", json={"tax_number": mine[:-1] + "0" if mine[-1] != "0" else mine[:-1]})
    assert bad.status_code == 422
    clash = await founder.put(f"{fin}/settings", json={"tax_number": mine, "state": "27"})
    assert clash.status_code == 422 and "Karnataka" in clash.text
    res = await founder.put(
        f"{fin}/settings",
        json={
            "tax_rate_bp": 1800,
            "legal_name": "Sweet Cakes Private Limited",
            "address": "1 MG Road, Bengaluru 560001",
            "tax_number": mine.lower(),
            "service_code": "998314",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["tax_number"] == mine and res.json()["state"] == "29"

    async def customer(name: str, billing: dict[str, Any] | None) -> str:
        c = (
            await founder.post(
                f"{base}/gtm/contacts", json={"email": f"{uuid.uuid4().hex[:8]}@example.com", "name": name}
            )
        ).json()
        if billing is not None:
            put = await founder.put(f"{fin}/customers/{c['id']}/billing", json=billing)
            assert put.status_code == 200, put.text
        return str(c["id"])

    theirs = gstin("27", "PQRST5678K")
    mumbai = await customer("Mumbai Media", {"legal_name": "Mumbai Media LLP", "tax_number": theirs})
    local = await customer("Bengaluru Books", {"address": "2 Church Street", "state": "29"})
    nowhere = await customer("Walk-in", None)
    abroad = await customer("Boston Co", {"country": "us", "address": "1 Main St"})

    async def invoice(contact_id: str) -> dict[str, Any]:
        lines = [{"description": "Video edit", "quantity": 1, "unit_minor": 100_000}]
        made = await founder.post(f"{fin}/invoices", json={"contact_id": contact_id, "lines": lines})
        assert made.status_code == 201, made.text
        return dict(made.json())

    inter = await invoice(mumbai)
    assert inter["place_of_supply"] == "27-Maharashtra" and inter["tax_minor"] == 18_000
    assert inter["tax_lines"] == [{"name": "IGST", "rate_bp": 1800, "minor": 18_000}]
    intra = await invoice(local)
    assert [(t["name"], t["minor"]) for t in intra["tax_lines"]] == [("CGST", 9_000), ("SGST", 9_000)]
    assert (await invoice(nowhere))["place_of_supply"] == "29-Karnataka"
    export = await invoice(abroad)
    assert export["place_of_supply"] is None and export["tax_lines"][0]["name"] == "IGST"

    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        inv = await s.get(Invoice, uuid.UUID(inter["id"]))
        assert inv is not None
        from projectx.modules.finance import service as fin_service
        from projectx.spine.tenancy.models import Business

        owner = await s.get(Business, bid)
        assert owner is not None
        await fin_service.issue(s, owner, inv, actor=Actor.system("test"))
        email_text, _ = fin_service._invoice_email(owner, inv, "Asha")
    assert "IGST 18%: " in email_text
    view = (await founder.get(f"{fin}/invoices")).json()["items"]
    sent = next(i for i in view if i["id"] == inter["id"])
    assert sent["parties"]["seller"] == {
        "name": "Sweet Cakes Private Limited",
        "address": "1 MG Road, Bengaluru 560001",
        "tax_number": mine,
        "state": "29-Karnataka",
        "service_code": "998314",
    }
    assert sent["parties"]["buyer"]["name"] == "Mumbai Media LLP" and sent["parties"]["buyer"]["tax_number"] == theirs
    assert sent["parties"]["place_of_supply"] == "27-Maharashtra"

    # Later edits don't change an invoice that was sent.
    await founder.put(f"{fin}/customers/{mumbai}/billing", json={"legal_name": "Renamed LLP", "tax_number": theirs})
    again = next(i for i in (await founder.get(f"{fin}/invoices")).json()["items"] if i["id"] == inter["id"])
    assert again["parties"]["buyer"]["name"] == "Mumbai Media LLP"

    # A person who asks to be forgotten loses their billing details; issued invoices stay, as tax law requires.
    from projectx.modules.gtm.compliance.service import erase_contact

    async with services.db.tenant(bid) as s:
        person = await s.get(Contact, uuid.UUID(local))
        assert person is not None
        await erase_contact(s, person, actor=Actor.system("test"))
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        assert await s.get(BillingDetails, uuid.UUID(local)) is None
        assert await s.get(BillingDetails, uuid.UUID(mumbai)) is not None


def test_the_books_app_gets_the_gst_group_or_igst_by_the_invoice() -> None:
    taxes = [
        acc.TaxChoice("g18", "GST18", 1800),
        acc.TaxChoice("i18", "IGST18", 1800),
        acc.TaxChoice("g5", "GST5", 500),
    ]
    chosen, missing = books_sync.prefill(acc.Choices(taxes=taxes), {}, {"1800", "1800:igst", "500", "500:igst"})
    assert chosen["taxes"] == {"1800": "g18", "1800:igst": "i18", "500": "g5"}
    assert missing == ["tax 5% between states (IGST)"]

    inv = Invoice(
        number="INV-00001",
        currency="INR",
        tax_rate_bp=1800,
        tax_lines=[{"name": "IGST", "rate_bp": 1800, "minor": 1800}],
        place_of_supply="27",
        parties={"buyer": {"tax_number": "27PQRST5678K1ZX", "country": None}},
    )
    assert books_sync.tax_key(inv) == "1800:igst"
    gst_of = books_sync._gst_of(inv)
    assert gst_of == {"place_of_supply": "MH", "gst_treatment": "business_gst", "buyer_tax_number": "27PQRST5678K1ZX"}
    doc = acc.DocOut(
        local_id=uuid.uuid4(),
        number="INV-00001",
        customer="c1",
        currency="INR",
        issued=date(2026, 12, 18),
        due=date(2026, 12, 18),
        lines=[acc.LineOut("Video edit", 1, 100_000)],
        total_minor=118_000,
        tax="i18",
        **gst_of,
    )
    body = acc.ZohoBooks._gst(doc)
    assert body == {"place_of_supply": "MH", "gst_treatment": "business_gst", "gst_no": "27PQRST5678K1ZX"}
    plain = Invoice(number="X", currency="USD", tax_rate_bp=0, tax_lines=[], place_of_supply=None, parties={})
    assert books_sync.tax_key(plain) == "0" and books_sync._gst_of(plain) == {}
