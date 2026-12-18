"""Delivery reports for mail sent from the platform's address reach the business that sent it; only true ones count."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select

from projectx.kernel.time import utcnow
from projectx.modules.gtm.models.nurture import Sequence, SequenceEnrollment
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.integrations.mailing import sender_for
from projectx.spine.jobs.worker import Worker
from projectx.spine.mail import Mailer
from projectx.spine.mailbox.platform_bounces import PlatformCursor, PlatformMail, read_reports
from projectx.spine.twin.models import Contact
from tests.mail_servers import MailServer
from tests.test_mailbox import BOUNCE


async def test_a_report_to_the_platform_marks_the_address_dead_for_the_business_that_sent(
    services: Services,
    founder: Any,
    business: dict[str, Any],
    mail_server: MailServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with services.db.session() as s:  # a platform table: start from the mailbox's beginning
        await s.execute(delete(PlatformCursor))
    assert await read_reports(services, utcnow()) == {"read": 0, "marked": 0}  # no bounce mailbox set up: nothing
    bid = uuid.UUID(business["id"])
    tag = uuid.uuid4().hex[:8]
    dead, alive = f"gone-{tag}@x.example", f"here-{tag}@x.example"
    for email in (dead, alive):
        made = await founder.post(f"/api/v1/b/{bid}/gtm/contacts", json={"email": email, "name": "Someone"})
        assert made.status_code == 201, made.text
    async with services.db.tenant(bid) as s:
        gone = await s.scalar(select(Contact).where(Contact.email == dead))
        sequence = await s.scalar(select(Sequence).limit(1))
        assert gone is not None and sequence is not None  # every business starts with the standard sequences
        s.add(
            SequenceEnrollment(
                business_id=bid, sequence_id=sequence.id, contact_id=gone.id, status="active", next_run_at=utcnow()
            )
        )

    # The business has no mailbox of its own: the mail leaves from the platform's address and is noted.
    sender = await sender_for(services, bid, personal=True)
    sent_to_dead = await sender.send(to=dead, subject="Hello", html="<p>Hi</p>", text="Hi")
    sent_to_alive = await sender.send(to=alive, subject="Hello", html="<p>Hi</p>", text="Hi")
    async with services.db.session() as s:
        note = await s.get(PlatformMail, sent_to_dead)
    assert note is not None and note.business_id == bid and dead not in note.to_hash and len(note.to_hash) == 64

    mail_server.arrive(BOUNCE.format(n=1, address=dead, status="5.1.1", original=sent_to_dead))
    # Fakes: a report naming another address than the mail went to, and one about a mail we never sent.
    mail_server.arrive(BOUNCE.format(n=2, address=alive, status="5.1.1", original=sent_to_dead))
    mail_server.arrive(BOUNCE.format(n=3, address=alive, status="5.1.1", original="<never@sent.example>"))
    # A full mailbox is not a dead address.
    mail_server.arrive(BOUNCE.format(n=4, address=alive, status="5.2.2", original=sent_to_alive))
    s_ = services.settings
    monkeypatch.setattr(s_, "bounce_imap_host", "127.0.0.1")
    monkeypatch.setattr(s_, "bounce_imap_port", mail_server.imap_port)
    monkeypatch.setattr(s_, "bounce_imap_username", mail_server.address)
    monkeypatch.setattr(s_, "bounce_imap_password", SecretStr(mail_server.password))

    assert await read_reports(services, utcnow()) == {"read": 4, "marked": 1}
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        status = dict(
            (await s.execute(select(Contact.email, Contact.email_status).where(Contact.business_id == bid))).all()
        )
        stopped = (
            await s.execute(select(SequenceEnrollment.status).where(SequenceEnrollment.contact_id == gone.id))
        ).scalars()
        assert status[dead] == "bounced" and status[alive] != "bounced"
        assert list(stopped) == ["stopped"]  # the person's sequences stop too

    # Read once: the next run starts after the last report.
    assert await read_reports(services, utcnow()) == {"read": 0, "marked": 0}
    mail_server.arrive(BOUNCE.format(n=5, address=alive, status="5.1.1", original=sent_to_alive))
    assert await read_reports(services, utcnow()) == {"read": 1, "marked": 1}


async def test_platform_mail_names_the_bounce_address_as_its_envelope_sender(mail_server: MailServer) -> None:
    settings = Settings(
        smtp_host="127.0.0.1",
        smtp_port=mail_server.smtp_port,
        email_from="Project X <no-reply@platform.example>",
        bounce_address="bounces@platform.example",
    )
    await Mailer(settings).send(to="ann@x.example", subject="Hi", html="<p>Hi</p>", text="Hi")
    plain = Settings(smtp_host="127.0.0.1", smtp_port=mail_server.smtp_port, email_from="no-reply@platform.example")
    await Mailer(plain).send(to="ann@x.example", subject="Hi", html="<p>Hi</p>", text="Hi")
    assert mail_server.envelope_from == ["bounces@platform.example", "no-reply@platform.example"]
    assert b"From: Project X <no-reply@platform.example>" in mail_server.delivered[0][1]
