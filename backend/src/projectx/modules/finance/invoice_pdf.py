"""The invoice as a PDF, with what the law asks an invoice to say.

In India a tax invoice names the supplier with address and GSTIN, a number and date, the recipient with address and
GSTIN when registered, the place of supply with its state, each line with its SAC, the taxable value, each tax (CGST
and SGST, or IGST) with rate and amount, whether tax is payable on reverse charge, and the supplier's signatory.
Elsewhere it is a plain invoice with the same parts that apply. The words are real text (searchable, copyable),
in the brand font that ships with the app, so the rupee sign and any name print the same everywhere.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fpdf import FPDF

from projectx.kernel.money import format_money
from projectx.modules.finance.models import Invoice

FONTS = Path(__file__).resolve().parents[1] / "gtm" / "content" / "fonts"
logging.getLogger("fontTools").setLevel(logging.WARNING)  # it logs every table of every font it subsets
INK, MUTED, RULE = (20, 24, 38), (96, 104, 120), (214, 219, 228)


def key(business_id: object, invoice_id: object) -> str:
    """Where an issued invoice's PDF is kept: the copy that was sent."""
    return f"invoices/{business_id}/{invoice_id}.pdf"


def render(inv: Invoice, parties: dict[str, Any], *, how_to_pay: str = "", draft: bool = False) -> bytes:
    seller, buyer = parties.get("seller") or {}, parties.get("buyer") or {}
    india = bool(inv.tax_lines) or bool(parties.get("place_of_supply"))

    def money(minor: object) -> str:
        return format_money(int(str(minor)), inv.currency)

    pdf = FPDF(format="A4", unit="mm")
    pdf.set_margins(16, 16, 16)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_font("Inter", "", str(FONTS / "Inter-Medium.ttf"))
    pdf.add_font("Inter", "B", str(FONTS / "InterDisplay-Bold.ttf"))
    # Only a registered supplier issues a tax invoice: without a GSTIN it is a plain invoice.
    taxed = india and inv.tax_minor > 0 and bool(seller.get("tax_number"))
    title = ("Draft " if draft else "") + ("Tax invoice" if taxed else "Invoice")
    pdf.set_title(f"{title} {inv.number}")
    pdf.set_author(str(seller.get("name") or ""))
    pdf.add_page()
    width = pdf.epw

    # Who issues it, and the invoice's own details on the right.
    pdf.set_text_color(*INK)
    pdf.set_font("Inter", "B", 18)
    pdf.cell(width / 2, 9, title)
    pdf.set_font("Inter", "B", 11)
    pdf.cell(width / 2, 9, inv.number, align="R", new_x="LMARGIN", new_y="NEXT")
    top = pdf.get_y() + 2
    pdf.set_y(top)
    _party(pdf, seller, width / 2 - 4)
    left_end = pdf.get_y()
    pdf.set_xy(16 + width / 2, top)
    facts = [
        ("Date", inv.issue_date.isoformat() if inv.issue_date else "Not issued yet"),
        ("Due", inv.due_date.isoformat() if inv.due_date else ""),
    ]
    if india:
        abroad = (buyer.get("country") or "IN").upper() != "IN"
        facts.append(
            ("Place of supply", str(parties.get("place_of_supply") or ("Outside India" if abroad else "Not given")))
        )
        facts.append(("Reverse charge", "No"))
    for label, value in facts:
        pdf.set_x(16 + width / 2)
        pdf.set_font("Inter", "", 9)
        pdf.set_text_color(*MUTED)
        pdf.cell(width / 4, 5, label)
        pdf.set_text_color(*INK)
        pdf.cell(width / 4, 5, value, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(left_end, pdf.get_y()) + 6)

    # Who it is for.
    pdf.set_font("Inter", "B", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(width, 5, "Bill to", new_x="LMARGIN", new_y="NEXT")
    _party(pdf, buyer, width)
    pdf.ln(5)

    # The lines.
    code = seller.get("service_code") if india else None
    head = ["Description", *(["SAC"] if code else []), "Qty", "Rate", "Amount"]
    widths = (width - 88, 18, 12, 29, 29) if code else (width - 70, 12, 29, 29)
    pdf.set_draw_color(*RULE)
    pdf.set_font("Inter", "", 9)
    with pdf.table(
        col_widths=widths,
        text_align=("LEFT", *(("LEFT",) if code else ()), "RIGHT", "RIGHT", "RIGHT"),
        line_height=6,
        borders_layout="HORIZONTAL_LINES",
        headings_style=_heading(),
        first_row_as_headings=True,
    ) as table:
        table.row(head)
        for line in inv.lines:
            table.row(
                [
                    str(line["description"]),
                    *([str(code)] if code else []),
                    str(line["quantity"]),
                    money(line["unit_minor"]),
                    money(line["amount_minor"]),
                ]
            )
    pdf.ln(3)

    # The totals: the taxable value, each tax, the total and what is left to pay.
    rows = [("Taxable value" if india else "Subtotal", money(inv.subtotal_minor))]
    if inv.tax_lines:
        rows += [(f"{t['name']} {float(t['rate_bp']) / 100:g}%", money(t["minor"])) for t in inv.tax_lines]
    elif inv.tax_minor:
        rows.append((f"Tax {inv.tax_rate_bp / 100:g}%", money(inv.tax_minor)))
    rows.append(("Total", money(inv.total_minor)))
    if inv.paid_minor:
        rows += [("Paid", money(inv.paid_minor)), ("Balance due", money(inv.total_minor - inv.paid_minor))]
    for label, value in rows:
        bold = label in ("Total", "Balance due")
        pdf.set_font("Inter", "B" if bold else "", 10 if bold else 9)
        pdf.set_text_color(*(INK if bold else MUTED))
        pdf.set_x(16 + width - 90)
        pdf.cell(50, 6, label)
        pdf.set_text_color(*INK)
        pdf.cell(40, 6, value, align="R", new_x="LMARGIN", new_y="NEXT")

    for heading, body in (("How to pay", how_to_pay), ("Notes", inv.notes)):
        if body and body.strip():
            pdf.ln(5)
            pdf.set_font("Inter", "B", 9)
            pdf.set_text_color(*MUTED)
            pdf.cell(width, 5, heading, new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Inter", "", 9)
            pdf.set_text_color(*INK)
            pdf.multi_cell(width, 5, body.strip(), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(10)
    pdf.set_font("Inter", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(width, 5, f"For {seller.get('name') or ''}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)
    pdf.cell(width, 5, "Authorised signatory", align="R", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _party(pdf: FPDF, who: dict[str, Any], width: float) -> None:
    x = pdf.get_x()
    pdf.set_text_color(*INK)
    pdf.set_font("Inter", "B", 10)
    pdf.multi_cell(width, 5, str(who.get("name") or ""), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Inter", "", 9)
    lines = [str(who.get("address") or "").strip()]
    if who.get("tax_number"):
        lines.append(f"GSTIN {who['tax_number']}" if who.get("state") else f"Tax number {who['tax_number']}")
    if who.get("state"):
        lines.append(f"State {who['state']}")
    for text in [t for t in lines if t]:
        pdf.set_x(x)
        pdf.multi_cell(width, 4.6, text, new_x="LMARGIN", new_y="NEXT")


def _heading() -> Any:
    from fpdf.fonts import FontFace

    return FontFace(family="Inter", emphasis="BOLD", color=MUTED)
