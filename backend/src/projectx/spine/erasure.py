"""What happens to every table that points at a person when that person asks to be forgotten.

``ERASED``: their words and details in it go (by whom). ``KEPT``: the row stays, and why. A test fails when a table
with a link to a contact is in neither, so a new feature can't quietly keep a person the founder promised to forget.
The same list of tables drives the export a person can ask for (``linked_tables``): what is new is in it by itself.
"""

from __future__ import annotations

import uuid

from sqlalchemy import MetaData, Table, Text, cast, null, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.db.base import Base

ERASED: dict[str, str] = {
    "calendar_events": "gtm.compliance: their address and the link go; the meeting stays",
    "consents": "gtm.compliance: the evidence goes; that they agreed, and to what, stays",
    "deals": "gtm.compliance: title, notes and details go; the amounts stay",
    "fin_billing_details": "finance: deleted",
    "gtm_community_members": "gtm.compliance: deleted",
    "gtm_inbox_items": "gtm.compliance: text and names go",
    "gtm_lead_research": "gtm.compliance: deleted",
    "gtm_meeting_notes": "gtm.compliance: the text goes",
    "gtm_meeting_preps": "gtm.compliance: deleted",
    "gtm_messages": "gtm.compliance: subject and text go",
    "gtm_outreach": "gtm.compliance: subject and text go",
    "gtm_sequence_enrollments": "gtm.compliance: stopped",
    "mail_messages": "gtm.compliance: addresses, subject and text go",
    "ops_ticket_messages": "ops: every word of the conversation goes, on both sides",
    "ops_tickets": "ops: subject and text go",
    "map_extras": "spine.map: deleted",
    "map_links": "spine.map: what is about a person on the record it leads from goes; the record and the link stay",
    "product_site_visitors": "product: deleted",
    "touches": "gtm.compliance: the details go",
}

_IDS = "holds ids, dates and amounts only; the contact it points at is empty"
KEPT: dict[str, str] = {
    "contact_stage_changes": _IDS,
    "cs_health": _IDS,
    "cs_onboarding": _IDS,
    "cs_renewals": _IDS,
    "fin_invoices": "tax law: an issued invoice keeps the details it was issued with",
    "fin_quotes": "part of the same sale as the invoice",
    "fin_subscriptions": _IDS,
    "fin_usage_records": _IDS,
    "gtm_data_requests": "proof that the request was answered; holds a hash of the address",
    "gtm_link_clicks": _IDS,
    "gtm_registrations": _IDS,
    "gtm_review_asks": _IDS,
    "legal_contracts": "a signed agreement is kept while a claim under it is possible",
    "network_partners": "a business relationship; the person's details are on the contact, which is empty",
    "ops_projects": "work done and billed",
    "payments": "tax law: money received",
    "product_feedback": _IDS,
}


# What people type or a model was sent has no link to a contact: found by the person's e-mail address or full name.
# Table -> the columns looked in, and what the row is left with.
TYPED: dict[str, tuple[tuple[str, ...], dict[str, object]]] = {
    "model_calls": (("prompt", "response"), {"prompt": null(), "response": null()}),
    "assistant_turns": (
        ("text", "understood", "reply", "plan", "results"),
        {"text": "[erased]", "understood": "", "reply": "[erased]", "plan": {}, "reflections": [], "results": []},
    ),
    "strategy_questions": (("text", "reply"), {"text": "[erased]", "reply": ""}),
}


async def erase_typed(session: AsyncSession, business_id: uuid.UUID, email: str | None, name: str | None) -> None:
    """A first name alone is not searched for: it would clear what was written about somebody else."""
    words = [w for w in (email, name if name and " " in name.strip() else None) if w]
    if not words:
        return
    for key, (columns, blank) in TYPED.items():
        t = Base.metadata.tables[key]
        found = or_(*(cast(t.c[c], Text).icontains(w.strip(), autoescape=True) for c in columns for w in words))
        await session.execute(update(t).where(t.c.business_id == business_id, found).values(**blank))


def linked_tables(metadata: MetaData) -> list[Table]:
    """Every table with a link to a contact."""
    return [t for _, t in sorted(metadata.tables.items()) if "contact_id" in t.columns]
