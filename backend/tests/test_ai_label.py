"""Every agent message is labelled as coming from an AI (blueprint §12, §15): email (html, text, header), WhatsApp and
public replies. System documents are not labelled, and a label is never added twice."""

from __future__ import annotations

import uuid
from typing import Any

from projectx.services import Services
from projectx.spine import ai_label
from projectx.spine.integrations.mailing import sender_for
from projectx.spine.jobs.worker import Worker
from projectx.spine.lifecycle import queue_email


def test_the_label_is_added_once_in_each_shape() -> None:
    html, text = ai_label.email("Acme", "<p>Hi</p>", "Hi")
    assert ai_label.MARK in html and ai_label.MARK in text and "Acme" in text
    assert ai_label.email("Acme", html, text) == (html, text)  # twice is harmless
    assert ai_label.text_message("Acme", "Thanks!", short=True) == "Thanks! — AI agent for Acme"
    again = ai_label.text_message("Acme", "Thanks!", short=True)
    assert ai_label.text_message("Acme", again, short=True) == again
    assert "<script>" not in ai_label.email("<script>", "", "")[0]  # a business name can't inject markup


async def test_agent_mail_is_labelled_and_system_mail_is_not(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    sent: list[dict[str, Any]] = services.sent_emails  # type: ignore[attr-defined]
    sent.clear()
    async with services.db.tenant(bid) as s:
        await queue_email(
            s, to="a@example.com", subject="Chase", html="<p>Pay</p>", text="Pay", business_id=bid, agent=True
        )
        await queue_email(s, to="b@example.com", subject="Invoice", html="<p>Doc</p>", text="Doc", business_id=bid)
    await Worker(services).run_until_idle()
    by_to = {m["to"]: m for m in sent}
    agent, system = by_to["a@example.com"], by_to["b@example.com"]
    assert ai_label.MARK in agent["text"] and ai_label.MARK in agent["html"]
    assert agent["headers"]["X-AI-Generated"] == "true"
    assert business["name"] in agent["text"]
    assert ai_label.MARK not in system["text"] and "X-AI-Generated" not in (system.get("headers") or {})


async def test_the_sender_labels_what_an_agent_wrote(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    sent: list[dict[str, Any]] = services.sent_emails  # type: ignore[attr-defined]
    sent.clear()
    mail = await sender_for(services, bid)
    await mail.send(to="c@example.com", subject="Hi", html="<p>x</p>", text="x", agent_for="Acme")
    await mail.send(to="d@example.com", subject="Hi", html="<p>x</p>", text="x")
    by_to = {m["to"]: m for m in sent}
    assert ai_label.MARK in by_to["c@example.com"]["text"]
    assert by_to["c@example.com"]["headers"] == ai_label.HEADER
    assert ai_label.MARK not in by_to["d@example.com"]["text"]


async def test_a_real_payment_reminder_goes_out_labelled(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from datetime import timedelta

    from sqlalchemy import select

    from projectx.kernel.time import today_in
    from projectx.modules.finance import service as fin
    from projectx.spine.decisions.models import Decision
    from projectx.spine.tenancy.models import Business
    from projectx.spine.twin.models import Contact

    bid = uuid.UUID(business["id"])
    sent: list[dict[str, Any]] = services.sent_emails  # type: ignore[attr-defined]
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        c = Contact(
            business_id=bid,
            email="payer@example.com",
            name="Pat",
            stage="lead",
            status="new",
            handles={},
            attributes={},
            tags=[],
        )
        s.add(c)
        await s.flush()
        inv, _ = await fin.create_invoice(
            s, biz, source_key="label:1", lines=[{"description": "Work", "unit_minor": 10_000}], contact_id=c.id
        )
        await fin.issue(s, biz, inv, actor=fin.AGENT)
        inv.due_date = today_in(biz.timezone) - timedelta(days=8)
    await fin.daily(services, bid)
    async with services.db.tenant(bid) as s:
        did = await s.scalar(select(Decision.id).where(Decision.action_type == "finance.send_reminder"))
    assert did is not None
    sent.clear()
    assert did is not None  # a routine reminder runs by itself under the default policy
    await Worker(services).run_until_idle()
    reminder = next(m for m in sent if m["to"] == "payer@example.com" and "Reminder" in m["subject"])
    assert ai_label.MARK in reminder["text"] and reminder["headers"]["X-AI-Generated"] == "true"
