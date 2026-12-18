"""The invoice as a PDF: what an Indian tax invoice must show, the copy that was sent kept and attached to the email,
and a draft that says it is one."""

from __future__ import annotations

import io
import uuid
from typing import Any

from pypdf import PdfReader

from projectx.modules.finance import gst, invoice_pdf
from projectx.modules.finance.models import Invoice
from projectx.services import Services
from projectx.spine import files
from projectx.spine.jobs.worker import Worker
from tests.conftest import new_business


def gstin(state: str, pan: str = "ABCDE1234F") -> str:
    first = f"{state}{pan}1Z"
    return first + gst.check_char(first)


def words(data: bytes) -> str:
    return " ".join(" ".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages).split())


async def test_an_issued_invoice_is_a_tax_invoice_pdf_kept_and_sent(services: Services, founder: Any) -> None:
    business = await new_business(founder, country="IN")
    base = f"/api/v1/b/{business['id']}"
    fin = f"{base}/finance"
    mine, theirs = gstin("29"), gstin("27", "PQRST5678K")
    res = await founder.put(
        f"{fin}/settings",
        json={
            "tax_rate_bp": 1800,
            "legal_name": "Sweet Cakes Private Limited",
            "address": "1 MG Road, Bengaluru 560001",
            "tax_number": mine,
            "service_code": "998314",
            "payment_details": "UPI sweetcakes@okbank",
        },
    )
    assert res.status_code == 200, res.text
    email = f"{uuid.uuid4().hex[:8]}@example.com"
    contact = (await founder.post(f"{base}/gtm/contacts", json={"email": email, "name": "Asha"})).json()
    billing = {"legal_name": "Mumbai Media LLP", "address": "5 Marine Drive, Mumbai", "tax_number": theirs}
    assert (await founder.put(f"{fin}/customers/{contact['id']}/billing", json=billing)).status_code == 200
    lines = [{"description": "Video edit", "quantity": 2, "unit_minor": 50_000}]
    made = (await founder.post(f"{fin}/invoices", json={"contact_id": contact["id"], "lines": lines})).json()

    draft = await founder.get(f"{fin}/invoices/{made['id']}/pdf")
    assert draft.status_code == 200 and draft.headers["content-type"] == "application/pdf"
    seen = words(draft.content)
    assert "Draft Tax invoice" in seen and "Not issued yet" in seen
    assert "Mumbai Media LLP" in seen and f"GSTIN {theirs}" in seen
    assert "UPI sweetcakes@okbank" in seen  # how to pay, even on a draft

    sent = (await founder.post(f"{fin}/invoices/{made['id']}/send")).json()
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    approved = await founder.post(f"{base}/decisions/{sent['decision_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    await Worker(services).run_until_idle()

    mails = [m for m in services.sent_emails[before:] if m["to"] == email]  # type: ignore[attr-defined]
    assert len(mails) == 1
    (attached,) = mails[0]["attachments"]
    assert attached.filename == f"{made['number']}.pdf" and attached.mime == "application/pdf"
    text = words(attached.data)
    assert text.startswith(f"Tax invoice {made['number']}")
    for part in (
        "Sweet Cakes Private Limited",
        f"GSTIN {mine}",
        "State 29-Karnataka",
        "Mumbai Media LLP",
        "5 Marine Drive, Mumbai",
        f"GSTIN {theirs}",
        "Place of supply 27-Maharashtra",
        "Reverse charge No",
        "SAC",
        "998314",
        "Taxable value ₹1,000.00",
        "IGST 18% ₹180.00",
        "Total ₹1,180.00",
        "For Sweet Cakes Private Limited",
        "Authorised signatory",
    ):
        assert part in text, part

    # The download is the copy that was sent, even after the customer's details change.
    bid = uuid.UUID(business["id"])
    stored, mime = await services.blobs.get(invoice_pdf.key(bid, made["id"]))
    assert mime == "application/pdf" and stored == attached.data
    await founder.put(f"{fin}/customers/{contact['id']}/billing", json={**billing, "legal_name": "Renamed LLP"})
    again = await founder.get(f"{fin}/invoices/{made['id']}/pdf")
    assert again.content == attached.data
    assert invoice_pdf.key(bid, made["id"]).startswith(tuple(files.prefixes(bid)))


def test_a_plain_invoice_outside_india_has_no_gst_parts() -> None:
    inv = Invoice(
        number="INV-00007",
        currency="USD",
        lines=[{"description": "Consulting", "quantity": 1, "unit_minor": 20_000, "amount_minor": 20_000}],
        subtotal_minor=20_000,
        tax_rate_bp=1000,
        tax_minor=2_000,
        total_minor=22_000,
        paid_minor=5_000,
        tax_lines=[],
        notes="Thanks for your business.",
    )
    parties = {"seller": {"name": "Northwind LLC", "tax_number": "12-3456789"}, "buyer": {"name": "Contoso"}}
    text = words(invoice_pdf.render(inv, parties))
    assert text.startswith("Invoice INV-00007")
    assert "Tax number 12-3456789" in text and "GSTIN" not in text and "Place of supply" not in text
    assert "Subtotal $200.00" in text and "Tax 10% $20.00" in text and "Total $220.00" in text
    assert "Paid $50.00" in text and "Balance due $170.00" in text and "Thanks for your business." in text


async def test_without_a_gstin_it_is_a_plain_invoice_and_the_card_says_why(services: Services, founder: Any) -> None:
    """Found in the live smoke run: an Indian business that hadn't given its GSTIN or state sent an invoice whose PDF
    said "Tax invoice" and "Place of supply: Outside India" beside CGST and SGST."""
    business = await new_business(founder, country="IN")
    base = f"/api/v1/b/{business['id']}"
    fin = f"{base}/finance"
    assert (await founder.put(f"{fin}/settings", json={"tax_rate_bp": 1800})).status_code == 200
    contact = (await founder.post(f"{base}/gtm/contacts", json={"email": f"{uuid.uuid4().hex[:8]}@example.com"})).json()
    lines = [{"description": "Video edit", "quantity": 1, "unit_minor": 100_000}]
    made = (await founder.post(f"{fin}/invoices", json={"contact_id": contact["id"], "lines": lines})).json()

    text = words((await founder.get(f"{fin}/invoices/{made['id']}/pdf")).content)
    assert text.startswith(f"Draft Invoice {made['number']}") and "Tax invoice" not in text
    assert "Place of supply Not given" in text and "Outside India" not in text

    sent = (await founder.post(f"{fin}/invoices/{made['id']}/send")).json()
    card = (await founder.get(f"{base}/decisions/{sent['decision_id']}")).json()
    assert "GSTIN isn't in the finance settings" in card["why_now"]
