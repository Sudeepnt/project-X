"""The business's own mailbox: connecting, reading, sorting, answering in the thread, bounces and opt-outs."""

from __future__ import annotations

import base64
import uuid
from datetime import timedelta
from email import message_from_bytes, policy
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from pydantic import SecretStr
from sqlalchemy import select, text

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.modules.gtm.crm.lifecycle import Cause, upsert_contact
from projectx.modules.gtm.models import InboxItem, Message, NewsletterIssue, SequenceEnrollment
from projectx.modules.ops.models import Article, Ticket
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.worker import Worker
from projectx.spine.mailbox import service as mailboxes
from projectx.spine.mailbox import transport as tp
from projectx.spine.mailbox.models import Mailbox, MailMessage
from projectx.spine.mailbox.parse import parse, strip_quotes, wants_out
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Business
from projectx.spine.twin.models import Contact
from tests.mail_servers import MailServer


def mail(
    sender: str, subject: str, body: str, *, mid: str | None = None, headers: str = "", to: str = "hello@cafe.example"
) -> str:
    return (
        f"From: {sender}\nTo: {to}\nSubject: {subject}\nDate: Thu, 17 Dec 2026 10:00:00 +0000\n"
        f"Message-ID: {mid or f'<{uuid.uuid4().hex}@them.example>'}\n{headers}"
        f"Content-Type: text/plain; charset=utf-8\n\n{body}\n"
    )


def url(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


# ------------------------------------------------------------------ reading mail safely


def test_only_the_new_words_count() -> None:
    gmail = "Yes please, Tuesday works.\n\nOn Wed, 16 Dec 2026 at 10:00, Cafe <hello@cafe.example> wrote:\n> Tuesday?"
    wrapped = "Sounds good\n\nOn Wed, 16 Dec 2026 at 10:00, A Long Business Name\n<hello@cafe.example> wrote:\n> Hi"
    outlook = "Fine by me.\n\n-----Original Message-----\nFrom: Cafe\nSubject: Hi"
    assert strip_quotes(gmail) == "Yes please, Tuesday works."
    assert strip_quotes(wrapped) == "Sounds good"
    assert strip_quotes(outlook) == "Fine by me."
    assert strip_quotes("> only a quote") == "> only a quote", "never turned into nothing"
    assert wants_out("Unsubscribe\n\nOn Wed, 16 Dec 2026, Cafe wrote:\n> offer") and wants_out("please remove me.")
    assert not wants_out("Please stop by on Tuesday") and not wants_out("How do I unsubscribe my colleague?")


def test_parsing_strange_mail() -> None:
    html = parse(
        b"From: =?utf-8?q?Zo=C3=AB?= <zoe@x.example>\r\nSubject: =?utf-8?b?SGVsbG8g8J+Riw==?=\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n\r\n<style>p{}</style><p>One</p><p>Two &amp; three</p>"
    )
    assert (html.from_name, html.subject, html.text) == ("Zoë", "Hello 👋", "One\nTwo & three")
    assert html.message_id.endswith("@no-message-id>")
    broken = parse(b"From: a@b.example\r\nContent-Type: text/plain; charset=made-up\r\n\r\ncaf\xe9\x00")
    assert "caf" in broken.text and "\x00" not in broken.text
    assert parse(b"").kind == "automated" and parse(b"\xff\xfe garbage").from_address == ""
    for header in ("Auto-Submitted: auto-replied", "List-Unsubscribe: <https://x.example>", "Precedence: bulk"):
        assert parse(mail("a@b.example", "s", "t", headers=f"{header}\n").encode()).kind == "automated"
    assert parse(mail("no-reply@shop.example", "Receipt", "t").encode()).kind == "automated"
    assert parse(mail("ann@shop.example", "Hi", "t", headers="Auto-Submitted: no\n").encode()).kind == "person"


BOUNCE = """From: Mail Delivery Subsystem <mailer-daemon@mx.example>
To: hello@cafe.example
Subject: Delivery Status Notification (Failure)
Message-ID: <dsn{n}@mx.example>
MIME-Version: 1.0
Content-Type: multipart/report; report-type=delivery-status; boundary="b"

--b
Content-Type: text/plain

Address not found
--b
Content-Type: message/delivery-status

Reporting-MTA: dns; mx.example

Final-Recipient: rfc822; {address}
Action: failed
Status: {status}

--b
Content-Type: message/rfc822

Message-ID: {original}
Subject: Hello

Hi
--b--
"""


def test_delivery_reports() -> None:
    gone = BOUNCE.format(n=1, address="Gone@x.example", status="5.1.1", original="<o1@cafe.example>")
    found = parse(gone.encode())
    assert found.kind == "bounce" and found.bounced == ["gone@x.example"] and found.references[0] == "<o1@cafe.example>"
    for status in ("4.2.1", "5.2.2"):  # a busy server, a full mailbox: not dead
        raw = BOUNCE.format(n=1, address="a@x.example", status=status, original="<o@x>").encode()
        assert parse(raw).bounced == []


async def test_our_own_network_cannot_be_reached_through_a_mail_server_setting() -> None:
    for host in ("127.0.0.1", "169.254.169.254", "10.0.0.5", "localhost"):
        with pytest.raises(ValidationFailed, match="private network"):
            await tp.connect(host, 993, tp.IMAP_PORTS, private_ok=False)
    with pytest.raises(ValidationFailed, match="usual mail ports"):
        await tp.connect("mail.example.com", 5432, tp.IMAP_PORTS, private_ok=False)


@respx.mock
async def test_servers_are_found_from_the_address() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        mx = {
            "shop.example": "1 aspmx.l.google.com.",
            "firm.example": "10 firm-example.mail.protection.outlook.com.",
            "dukaan.example": "10 mx.zoho.in.",
            "small.example": "10 mail.small.example.",
        }[request.url.params["name"]]
        return httpx.Response(200, json={"Answer": [{"data": mx}]})

    respx.get("https://cloudflare-dns.com/dns-query").mock(side_effect=answer)
    async with httpx.AsyncClient() as http:
        assert (await tp.guess(http, "a@shop.example"))["imap_host"] == "imap.gmail.com"
        assert (await tp.guess(http, "a@firm.example")) == {"provider": "microsoft"}
        assert (await tp.guess(http, "a@dukaan.example"))["smtp_host"] == "smtppro.zoho.in"
        assert (await tp.guess(http, "a@small.example"))["imap_host"] == "mail.small.example"
        assert (await tp.guess(http, "a@gmail.com"))["smtp_host"] == "smtp.gmail.com"


# ------------------------------------------------------------------ a mailbox with an app password


async def _connect(services: Services, business: dict[str, Any], server: MailServer) -> uuid.UUID:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        box = await mailboxes.connect_imap(
            s,
            services,
            uuid.UUID(business["id"]),
            address=server.address,
            password=server.password,
            servers={
                "imap_host": "127.0.0.1",
                "imap_port": server.imap_port,
                "smtp_host": "127.0.0.1",
                "smtp_port": server.smtp_port,
                "plain": True,
            },
            user_id=None,
        )
        box_id = box.id
    await _work(services)  # the first read: what is there now is old mail
    return box_id


async def _work(services: Services) -> None:
    for _ in range(5):
        async with services.db.session() as s:
            await s.execute(text("UPDATE jobs SET run_at = now() WHERE status = 'queued' AND run_at > now()"))
        if await Worker(services).run_until_idle() == 0:
            return


async def _read(services: Services, business: dict[str, Any], box_id: uuid.UUID) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        await enqueue(s, "spine.mail.sync", {"mailbox_id": str(box_id)}, business_id=bid)
    await _work(services)


async def _all(services: Services, business: dict[str, Any], model: Any, *where: Any) -> list[Any]:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        return list((await s.execute(select(model).where(*where))).scalars())


async def _contact(services: Services, business: dict[str, Any], email: str, stage: str) -> uuid.UUID:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        owner = await s.get(Business, bid)
        assert owner is not None
        contact, _ = await upsert_contact(s, owner, source="test", cause=Cause("test"), email=email, stage=stage)
        contact.stage = stage
        return contact.id


async def test_mail_is_read_once_and_old_mail_is_only_for_searching(
    services: Services, founder: Any, business: dict[str, Any], mail_server: MailServer
) -> None:
    mail_server.arrive(mail("older@x.example", "Last month", "x"), utcnow() - timedelta(days=40))
    mail_server.arrive(mail("old@x.example", "Last week", "About the oven repair"), utcnow() - timedelta(days=5))
    box_id = await _connect(services, business, mail_server)
    await _work(services)
    mail_server.arrive(mail("Ann <ann@x.example>", "Wedding cake", "How much is a cake for 80 people?"))
    mail_server.arrive(mail("news@shop.example", "Sale", "Flour sale", headers="List-Unsubscribe: <https://x>\n"))
    for _ in range(2):
        await _read(services, business, box_id)
    rows = await _all(services, business, MailMessage)
    assert sorted((m.subject, m.history, m.kind) for m in rows) == [
        ("Last week", True, "person"),
        ("Sale", False, "automated"),
        ("Wedding cake", False, "person"),
    ]
    items = await _all(services, business, InboxItem)
    assert [(i.author_handle, i.kind) for i in items] == [("ann@x.example", "email")]
    assert all("PEEK" in c for c in mail_server.commands if "FETCH" in c) and "EXAMINE INBOX" in mail_server.commands
    found = (await founder.get(url(business, "/mail?q=oven"))).json()["items"]
    assert [m["subject"] for m in found] == ["Last week"]

    mail_server.validity = 99  # the provider renumbered the mailbox
    await _read(services, business, box_id)
    assert len(await _all(services, business, MailMessage)) == 3 and len(await _all(services, business, InboxItem)) == 1


async def test_an_answer_goes_out_from_their_address_in_the_same_thread(
    services: Services, founder: Any, business: dict[str, Any], mail_server: MailServer
) -> None:
    box_id = await _connect(services, business, mail_server)
    await _work(services)
    ask = mail(
        "Ann <ann@x.example>",
        "Wedding cake",
        "How much is a cake for 80 people?",
        mid="<q1@x.example>",
        headers="Reply-To: thief@elsewhere.example\n",
    )
    mail_server.arrive(ask)
    await _read(services, business, box_id)
    [item] = await _all(services, business, InboxItem)
    assert item.category == "sales_intent" and item.contact_id is not None, "a buyer writing in becomes a lead"
    [card] = await _all(services, business, Decision, Decision.action_type == "gtm.reply_private")
    assert card.status == "pending" and mail_server.delivered == [], "nobody is answered without approval"

    reply = {"text": "Hi Ann,\n\nFrom 240 euros. <b>Shall we talk?</b>"}
    res = await founder.post(url(business, f"/gtm/inbox/{item.id}/reply"), json=reply)
    assert res.status_code in (200, 201, 202), res.text
    await _work(services)
    [(to, raw)] = mail_server.delivered
    sent = message_from_bytes(raw, policy=policy.default)
    assert to == "ann@x.example", "a Reply-To on another domain is ignored"
    assert sent["Subject"] == "Re: Wedding cake" and sent["In-Reply-To"] == "<q1@x.example>"
    assert mail_server.address in sent["From"] and business["name"] in sent["From"]
    assert "&lt;b&gt;" in sent.get_body(("html",)).get_content()
    assert len(mail_server.sent_folder) == 1, "the owner finds it in their own Sent folder"

    follow = mail("ann@x.example", "Re: Wedding cake", "Yes!", headers=f"In-Reply-To: {sent['Message-ID']}\n")
    mail_server.arrive(follow)
    await _read(services, business, box_id)
    pending = await _all(
        services, business, Decision, Decision.action_type == "gtm.reply_private", Decision.status == "pending"
    )
    assert len(pending) == 1, "a second answer the same day always waits for a person"


async def test_a_customer_gets_one_ticket_for_the_whole_conversation(
    services: Services, founder: Any, business: dict[str, Any], mail_server: MailServer
) -> None:
    bid = uuid.UUID(business["id"])
    await _contact(services, business, "bo@x.example", "customer")
    async with services.db.tenant(bid) as s:
        body = "You can collect orders from 8am to 6pm every day."
        s.add(Article(business_id=bid, title="When can I collect my order?", body=body))
    box_id = await _connect(services, business, mail_server)
    mail_server.arrive(mail("bo@x.example", "My order", "When can I collect my order?", mid="<t1@x.example>"))
    await _read(services, business, box_id)
    [ticket] = await _all(services, business, Ticket)
    assert ticket.subject == "My order" and await _all(services, business, InboxItem) == []

    from projectx.modules.ops.service import REPLY
    from projectx.spine.decisions.service import Proposal, propose

    async with services.db.tenant(bid) as s:
        for d in (await s.execute(select(Decision).where(Decision.status == "pending"))).scalars():
            d.status = "cancelled"
        outcome = await propose(
            s,
            bid,
            Proposal(action_type=REPLY.key, title="Answer", payload={"ticket_id": str(ticket.id), "text": "From 8."}),
        )
    if outcome.status == "waiting_for_approval":
        res = await founder.post(url(business, f"/decisions/{outcome.decision_id}/approve"), json={})
        assert res.status_code == 200, res.text
    await _work(services)
    [(_, raw)] = mail_server.delivered
    sent = message_from_bytes(raw, policy=policy.default)
    assert sent["In-Reply-To"] == "<t1@x.example>"

    mail_server.arrive(mail("bo@x.example", "Re: My order", "Thanks, and Sunday?", headers="In-Reply-To: <lost@y>\n"))
    await _read(services, business, box_id)
    [ticket] = await _all(services, business, Ticket)  # the thread ids were lost: matched by person and subject
    assert ticket.body.startswith("Thanks, and Sunday?") and "When can I collect" in ticket.body
    assert ticket.status == "open"


async def test_replies_stop_sequences_and_stop_means_stop(
    services: Services, founder: Any, business: dict[str, Any], mail_server: MailServer
) -> None:
    for who in ("cy@x.example", "di@x.example"):
        consent = {"channel": "email", "purpose": "newsletter", "evidence": "form"}
        res = await founder.post(
            url(business, "/gtm/contacts"), json={"email": who, "stage": "subscriber", "consent": consent}
        )
        assert res.status_code == 201, res.text
    async with services.db.session() as s:
        await s.execute(text("UPDATE jobs SET run_at = now() WHERE status = 'queued' AND run_at > now()"))
    await Worker(services).run_until_idle()
    assert len(await _all(services, business, SequenceEnrollment, SequenceEnrollment.status == "active")) == 2
    box_id = await _connect(services, business, mail_server)
    mail_server.arrive(mail("cy@x.example", "Re: Welcome", "Nice to meet you"))
    mail_server.arrive(mail("di@x.example", "Re: Welcome", "unsubscribe"))
    await _read(services, business, box_id)
    stopped = await _all(services, business, SequenceEnrollment)
    assert {e.status for e in stopped} == {"stopped"}
    people = {c.email: c.unsubscribed_at for c in await _all(services, business, Contact)}
    assert people["cy@x.example"] is None and people["di@x.example"] is not None
    assert [i.author_handle for i in await _all(services, business, InboxItem)] == ["cy@x.example"]


async def test_bounces_are_believed_only_for_mail_we_sent(
    services: Services, business: dict[str, Any], mail_server: MailServer
) -> None:
    bid = uuid.UUID(business["id"])
    for who in ("gone@x.example", "fine@x.example"):
        await _contact(services, business, who, "lead")
    box_id = await _connect(services, business, mail_server)
    async with services.db.tenant(bid) as s:
        s.add(
            Message(business_id=bid, channel="email", kind="sequence", status="sent", provider_id="<real@cafe.example>")
        )
    mail_server.arrive(BOUNCE.format(n=1, address="gone@x.example", status="5.1.1", original="<real@cafe.example>"))
    mail_server.arrive(BOUNCE.format(n=2, address="fine@x.example", status="5.1.1", original="<fake@evil.example>"))
    await _read(services, business, box_id)
    state = {c.email: c.email_status for c in await _all(services, business, Contact)}
    assert state["gone@x.example"] == "bounced" and state["fine@x.example"] != "bounced"


async def test_one_dead_address_does_not_stop_a_newsletter(
    services: Services, founder: Any, business: dict[str, Any], mail_server: MailServer
) -> None:
    bid = uuid.UUID(business["id"])
    own = {
        "host": "127.0.0.1",
        "port": str(mail_server.smtp_port),
        "starttls": "false",
        "from_address": mail_server.address,
    }
    assert (await founder.put(url(business, "/integrations/smtp"), json={"values": own})).status_code == 200
    mail_server.refuses.add("a-dead@x.example")
    people = {e: await _contact(services, business, e, "subscriber") for e in ("a-dead@x.example", "b@x.example")}
    async with services.db.tenant(bid) as s:
        issue = NewsletterIssue(business_id=bid, title="News", subject="News", status="sending", stats={})
        s.add(issue)
        await s.flush()
        for contact_id in people.values():
            s.add(
                Message(
                    business_id=bid,
                    contact_id=contact_id,
                    channel="email",
                    kind="newsletter",
                    issue_id=issue.id,
                    subject="News",
                    body_text="Hi",
                    body_html="<p>Hi</p>",
                )
            )
        await enqueue(s, "gtm.send_issue_batch", {"issue_id": str(issue.id)}, business_id=bid)
        issue_id = issue.id
    await _work(services)
    assert [to for to, _ in mail_server.delivered] == ["b@x.example"]
    sent = {m.contact_id: m.status for m in await _all(services, business, Message, Message.issue_id == issue_id)}
    assert sent == {people["a-dead@x.example"]: "failed", people["b@x.example"]: "sent"}
    [issue] = await _all(services, business, NewsletterIssue)
    assert issue.status == "sent"
    state = {c.email: c.email_status for c in await _all(services, business, Contact)}
    assert state["a-dead@x.example"] == "bounced"


async def test_a_lost_mailbox_says_so_once_and_mail_still_goes_out(
    services: Services, founder: Any, business: dict[str, Any], mail_server: MailServer
) -> None:
    from projectx.spine.lifecycle import queue_email

    bid = uuid.UUID(business["id"])
    box_id = await _connect(services, business, mail_server)
    await _work(services)
    mail_server.password = "changed-by-the-owner"
    for _ in range(2):
        await _read(services, business, box_id)
    [box] = await _all(services, business, Mailbox)
    assert box.status == "error"
    assert len(await _all(services, business, Notification, Notification.kind == "mailbox.lost")) == 1
    async with services.db.tenant(bid) as s:
        await queue_email(s, to="ann@x.example", subject="Your invoice", html="<p>1</p>", text="1", business_id=bid)
    await _work(services)
    last = services.sent_emails[-1]  # type: ignore[attr-defined]
    assert last["to"] == "ann@x.example" and business["name"] in last["from_addr"]

    res = await founder.delete(url(business, f"/mailboxes/{box_id}"))
    assert res.status_code == 204 and (await founder.get(url(business, "/mailboxes"))).json()["items"] == []


async def test_erasing_a_person_erases_their_mail(
    services: Services, business: dict[str, Any], mail_server: MailServer
) -> None:
    from projectx.modules.gtm.compliance.service import erase_contact
    from projectx.spine.ledger.service import Actor

    bid = uuid.UUID(business["id"])
    contact_id = await _contact(services, business, "eve@x.example", "lead")
    box_id = await _connect(services, business, mail_server)
    mail_server.arrive(mail("Eve <eve@x.example>", "Private", "My address is 1 Main St"))
    await _read(services, business, box_id)
    async with services.db.tenant(bid) as s:
        contact = await s.get(Contact, contact_id)
        assert contact is not None
        await erase_contact(s, contact, actor=Actor.system("test"))
    [row] = await _all(services, business, MailMessage)
    assert "eve" not in f"{row.from_address}{row.from_name}{row.text}{row.subject}{row.to}".lower()


async def test_wrong_password_is_explained(founder: Any, business: dict[str, Any], mail_server: MailServer) -> None:
    body = {
        "address": mail_server.address,
        "password": "nope",
        "imap_host": "127.0.0.1",
        "imap_port": mail_server.imap_port,
        "smtp_host": "127.0.0.1",
        "smtp_port": mail_server.smtp_port,
        "plain": True,
    }
    res = await founder.post(url(business, "/mailboxes"), json=body)
    assert res.status_code == 422 and "refused the address or password" in res.text
    res = await founder.post(url(business, "/mailboxes"), json={"address": "me@outlook.com", "password": "x"})
    assert res.status_code == 422 and "sign in with Microsoft" in res.text


# ------------------------------------------------------------------ signing in with Google or Microsoft


@pytest.fixture
def apps(services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    for provider in ("google", "microsoft"):
        monkeypatch.setattr(services.settings, f"{provider}_client_id", "cid")
        monkeypatch.setattr(services.settings, f"{provider}_client_secret", SecretStr("sec"))


async def _sign_in(founder: Any, business: dict[str, Any], provider: str) -> str:
    started = await founder.post(url(business, f"/mailboxes/sign-in/{provider}"))
    assert started.status_code == 200, started.text
    query = parse_qs(urlsplit(started.json()["url"]).query)
    back = await founder.get(f"/oauth/mail/{provider}/callback?code=c&state={query['state'][0]}")
    return str(back.headers["location"])


@respx.mock
async def test_gmail_reads_and_sends_with_a_sign_in(
    services: Services, founder: Any, business: dict[str, Any], apps: None
) -> None:
    api = "https://gmail.googleapis.com/gmail/v1/users/me"
    scope = "https://www.googleapis.com/auth/gmail.readonly"
    token = respx.post("https://oauth2.googleapis.com/token").mock(
        return_value=httpx.Response(
            200, json={"access_token": "a1", "refresh_token": "r1", "expires_in": 60, "scope": scope}
        )
    )
    assert "permission_missing" in await _sign_in(founder, business, "google"), "a box was left unticked"
    both = f"{scope} https://www.googleapis.com/auth/gmail.send"
    token.mock(
        return_value=httpx.Response(
            200, json={"access_token": "a2", "refresh_token": "r1", "expires_in": 60, "scope": both}
        )
    )
    respx.get(f"{api}/profile").mock(return_value=httpx.Response(200, json={"emailAddress": "Shop@Gmail.com"}))
    raw = base64.urlsafe_b64encode(mail("ann@x.example", "Cake", "How much?", mid="<g1@x>").encode()).decode()
    listing = respx.get(f"{api}/messages").mock(return_value=httpx.Response(200, json={"messages": [{"id": "m1"}]}))
    now = str(int((utcnow() + timedelta(seconds=5)).timestamp() * 1000))
    respx.get(f"{api}/messages/m1").mock(return_value=httpx.Response(200, json={"raw": raw, "internalDate": now}))
    assert "connected=google" in await _sign_in(founder, business, "google")
    await _work(services)
    assert listing.calls[0].request.url.params["q"].startswith("in:inbox after:")
    [item] = await _all(services, business, InboxItem)

    out = respx.post(f"{api}/messages/send").mock(return_value=httpx.Response(200, json={"id": "s1"}))
    given = {"payload": {"headers": [{"name": "Message-Id", "value": "<from-google@mail.gmail.com>"}]}}
    respx.get(f"{api}/messages/s1").mock(return_value=httpx.Response(200, json=given))
    await founder.post(url(business, f"/gtm/inbox/{item.id}/reply"), json={"text": "From 240."})
    await _work(services)
    body = base64.urlsafe_b64decode(out.calls[0].request.read().split(b'"raw":')[1].strip(b' "}') + b"==")
    sent = message_from_bytes(body, policy=policy.default)
    assert sent["In-Reply-To"] == "<g1@x>" and "shop@gmail.com" in sent["From"]
    [copy] = await _all(services, business, MailMessage, MailMessage.direction == "out")
    assert copy.message_id == "<from-google@mail.gmail.com>", "Google's own id is the one answers refer to"


@respx.mock
async def test_outlook_reads_sends_and_an_ended_sign_in_is_noticed(
    services: Services, founder: Any, business: dict[str, Any], apps: None
) -> None:
    api = "https://graph.microsoft.com/v1.0/me"
    token = respx.post("https://login.microsoftonline.com/common/oauth2/v2.0/token").mock(
        return_value=httpx.Response(
            200, json={"access_token": "a", "refresh_token": "r", "expires_in": 3600, "scope": "Mail.Read Mail.Send"}
        )
    )
    respx.get(api).mock(return_value=httpx.Response(200, json={"mail": "shop@firm.example"}))
    at = (utcnow() + timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    inbox = respx.get(f"{api}/mailFolders/inbox/messages").mock(
        return_value=httpx.Response(200, json={"value": [{"id": "AAA=", "receivedDateTime": at}]})
    )
    respx.get(f"{api}/messages/AAA=").mock(return_value=httpx.Response(200, json={"receivedDateTime": at}))
    respx.get(f"{api}/messages/AAA=/$value").mock(
        return_value=httpx.Response(200, content=mail("ann@x.example", "Cake", "How much?").encode())
    )
    assert "connected=microsoft" in await _sign_in(founder, business, "microsoft")
    await _work(services)
    assert inbox.calls[0].request.headers["prefer"] == 'IdType="ImmutableId"'
    [item] = await _all(services, business, InboxItem)
    out = respx.post(f"{api}/sendMail").mock(return_value=httpx.Response(202))
    await founder.post(url(business, f"/gtm/inbox/{item.id}/reply"), json={"text": "From 240."})
    await _work(services)
    assert out.calls[0].request.headers["content-type"] == "text/plain"
    assert b"Subject: Re: Cake" in base64.b64decode(out.calls[0].request.read())

    inbox.mock(return_value=httpx.Response(401))
    token.mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    [box] = await _all(services, business, Mailbox)
    await _read(services, business, box.id)
    [box] = await _all(services, business, Mailbox)
    assert box.status == "error" and "sign-in ended" in (box.last_error or "")
