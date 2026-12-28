"""Support both ways: a client's customers asking the client, and our clients asking us.

A question is a conversation: every message on both sides, notes only the business sees, one running number. A person
can answer in their own words, a customer can ask and write back without signing in, and our people answer what is
handed to them, seeing one question and nothing else of the business."""

from __future__ import annotations

import re
import time
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel import keys
from projectx.kernel.time import utcnow
from projectx.modules.gtm.compliance.service import erase_contact
from projectx.modules.gtm.growth.public import _form_token
from projectx.modules.ops import support
from projectx.modules.ops.models import Ticket, TicketMessage
from projectx.modules.ops.service import watch_sla
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.bench.models import HelpItem
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.service import Actor
from projectx.spine.notifications.models import Notification
from projectx.spine.policy.models import AutonomyState
from projectx.spine.tenancy.models import Membership
from projectx.spine.twin.models import Contact
from tests.test_blueprint_gaps import b, other_user
from tests.test_human_help import _operator, _staff, _top_up
from tests.test_screen_staff import _assign

ARTICLE = {
    "title": "Changing your ad dates",
    "body": "You can move your ad dates up to 48 hours before the slot starts. Write to us with the new dates.",
}


async def _customer(who: Any, business: dict[str, Any], name: str = "Mira Client") -> dict[str, Any]:
    res = await who.post(
        b(business, "/gtm/contacts"), json={"email": f"c-{uuid.uuid4().hex[:8]}@example.com", "name": name}
    )
    out: dict[str, Any] = res.json()
    return out


async def _asks(who: Any, business: dict[str, Any], contact: dict[str, Any] | None = None, **more: Any) -> str:
    body = {"subject": "Is there parking?", "body": "We come by car. Is there parking?", "channel": "email", **more}
    if contact:
        body["contact_id"] = contact["id"]
    res = await who.post(b(business, "/ops/tickets"), json=body)
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


async def _do(who: Any, business: dict[str, Any], ticket: str, what: str, **body: Any) -> dict[str, Any]:
    res = await who.post(b(business, f"/ops/tickets/{ticket}/{what}"), json=body)
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


async def _see(who: Any, business: dict[str, Any], ticket: str) -> dict[str, Any]:
    out: dict[str, Any] = (await who.get(b(business, f"/ops/tickets/{ticket}"))).json()
    return out


def _token(link: str) -> str:
    return link.rsplit("/", 1)[-1]


async def test_a_person_answers_in_their_own_words(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    contact = await _customer(founder, business)
    first = await _asks(founder, business, contact)
    second = await _asks(founder, business, contact, subject="And bikes?", body="Can we bring bikes?")
    await Worker(services).run_until_idle()
    t = await _see(founder, business, first)
    assert (t["number"], (await _see(founder, business, second))["number"]) == (1, 2)
    assert t["status"] == "open" and t["waiting_since"] and [m["direction"] for m in t["messages"]] == ["in"]
    assert t["customer"]["email"] == contact["email"] and t["earlier"][0]["id"] == second

    before = len(services.sent_emails)
    t = await _do(founder, business, first, "note", text="Ask Sam about the yard first")
    t = await _do(founder, business, first, "reply", text="Yes, behind the house.\n\nThe gate code is 12 <34>.")
    assert t["status"] == "waiting" and t["waiting_since"] is None and t["first_response_at"]
    assert [(m["direction"], m["author"]) for m in t["messages"]] == [
        ("in", "customer"),
        ("note", "person"),
        ("out", "person"),
    ]
    assert t["messages"][-1]["state"] == "sending"
    await Worker(services).run_until_idle()
    t = await _see(founder, business, first)
    assert len(t["messages"]) == 3 and t["messages"][-1]["state"] == "sent"
    mails = [m for m in services.sent_emails[before:] if m["to"] == contact["email"]]
    assert len(mails) == 1 and mails[0]["subject"] == "Re: Is there parking?"
    assert "12 &lt;34&gt;" in mails[0]["html"] and "/ticket/" in mails[0]["text"]
    # The link to the conversation is random letters, which can spell anything: only the words count.
    text, html = (re.sub(r"/ticket/[\w-]+", "", mails[0][k]) for k in ("text", "html"))
    assert "Sam" not in text and "Sam" not in html  # a note never leaves
    assert "ai" not in text.lower().split() and "AI" not in html  # a person wrote it

    async with services.db.tenant(bid) as s:
        # It went through the engine as their decision, asked nobody, and taught the AI nothing about itself.
        d = (await s.scalars(select(Decision).where(Decision.subject_id == uuid.UUID(first)))).one()
        assert d.status == "executed" and d.decided_by is not None and d.requested_by.startswith("user:")
        assert await s.scalar(select(HelpItem.id).where(HelpItem.decision_id == d.id)) is None
        assert (
            await s.scalar(
                select(Notification.id).where(Notification.kind == "decision.pending", Notification.subject_id == d.id)
            )
        ) is None
        state = await s.scalar(select(AutonomyState).where(AutonomyState.action_type == "ops.reply_ticket"))
        assert state is None or state.clean_streak == 0


async def test_answers_that_cannot_be_sent_say_so(services: Services, founder: Any, business: dict[str, Any]) -> None:
    nobody = await _asks(founder, business, channel="phone")
    res = await founder.post(b(business, f"/ops/tickets/{nobody}/reply"), json={"text": "Yes"})
    assert res.status_code == 422 and "no email address" in res.json()["detail"]
    # Told on the phone: written down, nothing sent, and the clock stops.
    t = await _do(founder, business, nobody, "reply", text="Told them there is", by_hand=True, solved=True)
    assert t["status"] == "solved" and t["messages"][-1]["channel"] == "phone"
    assert t["messages"][-1]["decision_id"] is None and t["messages"][-1]["state"] == "sent"
    t = await _do(founder, business, nobody, "reopen")
    assert t["status"] == "open" and t["solved_at"] is None and t["sla_due_at"] > utcnow().isoformat()
    # Somebody new, by their address: they are on record from then on, so an answer can reach them.
    res = await founder.post(
        b(business, "/ops/tickets"),
        json={"subject": "Hello", "body": "Hi", "name": "Noor", "email": f"noor-{uuid.uuid4().hex[:6]}@example.com"},
    )
    assert (await _see(founder, business, res.json()["id"]))["customer"]["name"] == "Noor"


async def test_the_drafted_answer_and_the_person_never_both_answer(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    contact = await _customer(founder, business)
    await founder.post(b(business, "/ops/articles"), json=ARTICLE)
    ask = {"subject": "Move my ad dates", "body": "Can I change the dates of my ad slot?"}
    t = await _asks(founder, business, contact, **ask)
    await Worker(services).run_until_idle()
    seen = await _see(founder, business, t)
    assert seen["draft_waits"] and seen["reply_draft"] and seen["article"]["title"] == ARTICLE["title"]
    card = seen["decision_id"]
    seen = await _do(founder, business, t, "reply", text="Of course, which dates?")
    assert not seen["draft_waits"] and seen["reply_draft"] is None
    async with services.db.tenant(bid) as s:
        assert (await s.get_one(Decision, uuid.UUID(card))).status == "cancelled"

    # The AI's words sent by a person as they are: a yes to the draft's own card, and still said to be the AI's.
    other = await _asks(founder, business, contact, **ask)
    await Worker(services).run_until_idle()
    draft = (await _see(founder, business, other))["reply_draft"]
    before = len(services.sent_emails)
    seen = await _do(founder, business, other, "reply", text=draft)
    assert seen["messages"][-1]["author"] == "ai"
    await Worker(services).run_until_idle()
    mine = [m for m in services.sent_emails[before:] if m["to"] == contact["email"]]
    assert len(mine) == 1 and "AI" in mine[0]["html"]
    async with services.db.tenant(bid) as s:
        cards = list(await s.scalars(select(Decision).where(Decision.subject_id == uuid.UUID(other))))
        assert [c.status for c in cards] == ["executed"] and not cards[0].requested_by.startswith("user:")
    assert len((await _see(founder, business, other))["messages"]) == 2

    # Asked for a draft when none waits: words to start from, and no card.
    third = await _asks(founder, business, contact, **ask)
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        ticket = await s.get_one(Ticket, uuid.UUID(third))
        await support.ops.withdraw_draft(s, ticket, "test")
        ticket.reply_draft = None
    res = await founder.post(b(business, f"/ops/tickets/{third}/draft"))
    assert res.status_code == 200 and "48 hours" in res.json()["text"]
    assert not (await _see(founder, business, third))["draft_waits"]
    odd = await _asks(founder, business, contact, subject="Zebra", body="Quixotic xylophones?")
    res = await founder.post(b(business, f"/ops/tickets/{odd}/draft"))
    assert res.status_code == 404 and "help articles" in res.json()["detail"]


async def test_a_customer_asks_on_the_help_page_and_writes_back(
    services: Services, settings: Settings, founder: Any, client: Any, app: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    slug = business["slug"]
    page = f"/api/v1/public/help/{slug}"
    await founder.post(b(business, "/ops/articles"), json=ARTICLE)
    await founder.post(b(business, "/ops/articles"), json={"title": "Not ready", "body": "Draft", "published": False})
    assert (await client.get(page)).status_code == 404  # closed until the business opens it
    res = await founder.patch(
        b(business, "/ops/support/setup"), json={"help_page": True, "welcome": "Hello there", "sign_off": "The team"}
    )
    assert res.status_code == 200 and res.json()["help_page_url"].endswith(f"/help/{slug}")
    seen = (await client.get(page)).json()
    assert seen["welcome"] == "Hello there" and [a["title"] for a in seen["articles"]] == [ARTICLE["title"]]

    ts = int(time.time()) - 5
    form = {"ts": ts, "token": _form_token(keys.signing(settings, "form"), bid, ts)}
    who = f"ida-{uuid.uuid4().hex[:8]}@example.com"
    ask = {"name": "Ida Moss", "email": who, "subject": "Where are you?", "text": "I can't find the door", **form}
    # A program that fills in every field, or never opened the page, is thanked and nothing is kept.
    for bad in ({"website": "x"}, {"token": "no"}, {"ts": int(time.time())}):
        res = await client.post(f"{page}/ask", json={**ask, **bad})
        assert res.status_code == 201 and res.json() == {"number": None}
    assert (await founder.get(b(business, "/ops/tickets"))).json()["items"] == []
    res = await client.post(f"{page}/ask", json=ask)
    assert res.status_code == 201 and res.json() == {"number": 1}  # its address is only in the mail
    await Worker(services).run_until_idle()
    said = [m for m in services.sent_emails if m["to"] == who]
    assert len(said) == 1 and "/ticket/" in said[0]["text"]
    theirs = f"/api/v1/public/ticket/{_token(said[0]['text'].split()[-1])}"

    items = (await founder.get(b(business, "/ops/tickets"))).json()
    ticket = items["items"][0]
    assert ticket["channel"] == "help_page" and ticket["customer_name"] == "Ida Moss" and items["counts"]["open"] == 1
    await _do(founder, business, ticket["id"], "note", text="A bit lost, poor thing")
    await _do(founder, business, ticket["id"], "reply", text="The blue one.")
    assert len((await client.get(theirs)).json()["messages"]) == 1  # not gone out yet: not theirs to read
    await Worker(services).run_until_idle()
    seen = (await client.get(theirs)).json()
    assert [(m["from"], m["text"]) for m in seen["messages"]] == [
        ("you", "I can't find the door"),
        ("them", "The blue one."),
    ]
    assert "poor thing" not in str(seen) and "author" not in str(seen) and seen["status"] == "waiting"
    assert "The team" in [m for m in services.sent_emails if m["to"] == who][-1]["text"]

    res = await client.post(f"{theirs}/reply", json={"text": "Found it, but it is locked"})
    assert res.json()["status"] == "open" and len(res.json()["messages"]) == 3
    t = await _see(founder, business, ticket["id"])
    assert t["status"] == "open" and t["waiting_since"] and t["messages"][-1]["channel"] == "help_page"
    res = await client.post(f"{theirs}/solved", json={"rating": 4})
    assert res.json()["status"] == "solved" and res.json()["rating"] == 4
    assert (await _see(founder, business, ticket["id"]))["csat"] == 4
    assert (await client.get(theirs[:-4] + "AAAA")).status_code == 404
    # The page of a question stops working some months after it was solved.
    async with services.db.tenant(bid) as s:
        await s.execute(update(Ticket).values(solved_at=utcnow() - timedelta(days=91)))
    assert (await client.get(theirs)).status_code == 404


async def test_promises_lists_and_quiet_questions(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    contact = await _customer(founder, business, "Otto Lind")
    a = await _asks(founder, business, contact)
    other = await _asks(founder, business, subject="A bill", body="Refund the invoice")
    await Worker(services).run_until_idle()
    hours = {"urgent": 1, "high": 4, "normal": 10, "low": 40}
    res = await founder.patch(b(business, "/ops/support/setup"), json={"reply_hours": hours})
    assert res.json()["reply_hours"] == hours
    t = await _see(founder, business, a)
    assert t["sla_due_at"][:13] == (utcnow() + timedelta(hours=10)).isoformat()[:13]
    t = (await founder.patch(b(business, f"/ops/tickets/{a}"), json={"priority": "urgent"})).json()
    assert t["sla_due_at"] < (utcnow() + timedelta(hours=1, minutes=1)).isoformat()

    async def found(query: str) -> list[str]:
        return [x["id"] for x in (await founder.get(b(business, f"/ops/tickets?{query}"))).json()["items"]]

    assert await found("status=open") == [a, other]  # soonest promise first
    assert await found("q=otto") == [a] and await found("q=%232") == [other] and await found("q=refund") == [other]
    assert await found("kind=billing") == [other]
    me = (await founder.get("/api/v1/auth/me")).json()["user"]["id"]
    t = (await founder.patch(b(business, f"/ops/tickets/{a}"), json={"assignee_id": me})).json()
    assert t["assignee_id"] == me and await found("who=me") == [a] and await found("who=nobody") == [other]
    t = (await founder.patch(b(business, f"/ops/tickets/{a}"), json={"assignee_id": None})).json()
    assert t["assignee_id"] is None

    # Late counts again when the customer wrote back and waits, not only for the first answer.
    await _do(founder, business, a, "reply", text="Yes")
    async with services.db.tenant(bid) as s:
        ticket = await s.get_one(Ticket, uuid.UUID(a))
        from projectx.modules.ops.service import customer_wrote
        from projectx.spine.tenancy.models import Business

        await customer_wrote(s, await s.get_one(Business, bid), ticket, "Which side?", channel="email")
        ticket.sla_due_at = utcnow() - timedelta(minutes=5)
    await watch_sla(services, utcnow())
    async with services.db.tenant(bid) as s:
        links = list(await s.scalars(select(Notification.link).where(Notification.kind == "ops.sla")))
    assert f"/support/{a}" in links
    n = (await founder.get(b(business, "/ops/support"))).json()
    assert n["late"] == 1 and n["came_in"] == 2 and sum(w["came_in"] for w in n["weeks"]) == 2
    assert n["first_reply_minutes"] == 0 and n["happiness"] is None

    # We answered and heard nothing for a week.
    await _do(founder, business, a, "reply", text="The left one")
    async with services.db.tenant(bid) as s:
        await s.execute(
            update(Ticket).where(Ticket.id == uuid.UUID(a)).values(last_message_at=utcnow() - timedelta(days=8))
        )
    assert await support.close_quiet(services, bid) == 1
    assert (await _see(founder, business, a))["status"] == "solved"


@pytest.mark.usefixtures("pays_per_check")
async def test_handing_a_question_to_our_people(
    services: Services, settings: Settings, founder: Any, app: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    contact = await _customer(founder, business, "Mira Client")
    t = await _asks(founder, business, contact)
    await _do(founder, business, t, "note", text="Between us: she pays late")
    await Worker(services).run_until_idle()
    res = await founder.post(b(business, f"/ops/tickets/{t}/hand"), json={})
    assert res.status_code == 409 and res.json()["code"] == "wallet_empty"
    assert (await _see(founder, business, t))["with_us"] is None
    # They add money from the same press, and it goes over when the money is in.
    assert (await _do(founder, business, t, "hand", when_paid=True))["with_us"] is None
    await _top_up(services, settings, bid, 1500)
    seen = await _see(founder, business, t)
    assert seen["with_us"] and not seen["with_us"]["in_hand"]
    listed = (await founder.get(b(business, "/ops/tickets?who=projectx"))).json()["items"]
    assert [x["id"] for x in listed] == [t] and listed[0]["with_projectx"]

    staff = await _staff(app, services)
    op = await _operator(app, services, staff, "Asha")
    await _assign(staff, business, op)
    queue = (await op.get("/api/v1/bench/queue")).json()["items"]
    mine = next(q for q in queue if q["business_id"] == str(bid))
    assert mine["kind"] == "answer" and mine["due_minutes"] is not None and "parking" not in str(queue)
    at = f"/api/v1/bench/items/{bid}/{mine['item_id']}"
    assert (await op.post(f"{at}/claim")).status_code == 200
    packet = (await op.get(at)).json()
    assert packet["ticket"]["messages"][0]["body"].startswith("We come by car")
    assert packet["ticket"]["customer"] == "Mira" and contact["email"] not in str(packet)
    assert "pays late" not in str(packet)  # a note is for the business's own people
    res = await op.post(f"{at}/answer", json={"text": "Yes, two places in the yard.", "solved": False})
    assert res.status_code == 200, res.text
    await Worker(services).run_until_idle()
    seen = await _see(founder, business, t)
    last = seen["messages"][-1]
    assert (last["author"], last["author_name"], last["state"]) == ("projectx", "Asha", "sent")
    assert seen["with_us"] is None and seen["status"] == "waiting"
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["balance_minor"] == 1475 and w["held_minor"] == 0
    sent = [m for m in services.sent_emails if m["to"] == contact["email"]]
    assert "Asha" not in sent[-1]["text"]  # the customer deals with the business

    # Always: the next question no article answers goes to them by itself; one they keep can be taken back.
    went = await _do(founder, business, await _asks(founder, business, contact), "hand", always=True)
    assert went["rule_scope"] == "ops.reply_ticket" and went["before"] == []  # what taking the press back needs
    third = await _asks(founder, business, contact, subject="And dogs?", body="May we bring a dog?")
    await Worker(services).run_until_idle()
    seen = await _see(founder, business, third)
    assert seen["with_us"] == {**seen["with_us"], "always": True} and seen["always_ours"]
    seen = await _do(founder, business, third, "take-back")
    assert seen["with_us"] is None
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["balance_minor"] == 1475 and w["held_minor"] == 25  # only the one still with them


async def test_a_draft_our_people_rewrote_is_no_longer_the_ais_words(
    services: Services, settings: Settings, founder: Any, app: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    contact = await _customer(founder, business)
    await founder.post(b(business, "/ops/articles"), json=ARTICLE)
    ask = {"subject": "Move my ad dates", "body": "Can I change the dates of my ad slot?"}
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    op = await _operator(app, services, staff, "Asha")
    await _assign(staff, business, op)
    for patch, author in (({"text": "Yes. Which dates suit you?"}, "projectx"), (None, "ai")):
        t = await _asks(founder, business, contact, **ask)
        await Worker(services).run_until_idle()
        assert (await _see(founder, business, t))["draft_waits"]
        await _do(founder, business, t, "hand")
        item = (await op.get("/api/v1/bench/queue")).json()["items"][0]
        assert item["kind"] == "approve"
        at = f"/api/v1/bench/items/{bid}/{item['item_id']}"
        assert (await op.post(f"{at}/claim")).status_code == 200
        packet = (await op.get(at)).json()
        assert packet["ticket"]["subject"] == ask["subject"] and packet["decision"]["payload"]["text"]
        before = len(services.sent_emails)
        res = await op.post(f"{at}/approve", json={"payload_patch": patch})
        assert res.status_code == 200, res.text
        await Worker(services).run_until_idle()
        said = (await _see(founder, business, t))["messages"][-1]
        assert (said["direction"], said["author"]) == ("out", author)
        mail = next(m for m in services.sent_emails[before:] if m["to"] == contact["email"])
        assert ("AI" in mail["html"]) == (author == "ai")


async def test_a_forgotten_customer_is_gone_from_the_conversation(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    contact = await _customer(founder, business, "Vera Quillon")
    t = await _asks(founder, business, contact, subject="Vera's order", body="It is Vera Quillon")
    await _do(founder, business, t, "note", text="Vera sounds upset")
    await _do(founder, business, t, "reply", text="Dear Vera")
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        person = await s.get_one(Contact, uuid.UUID(contact["id"]))
        await erase_contact(s, person, actor=Actor.system("test"))
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        for model in (Ticket, TicketMessage, Decision, HelpItem, Notification):
            for row in await s.scalars(select(model)):
                assert "vera" not in str({c.key: getattr(row, c.key) for c in model.__table__.columns}).lower(), model
        assert len(list(await s.scalars(select(TicketMessage)))) == 3  # that they talked, and when, stays


async def test_our_clients_ask_us(services: Services, founder: Any, app: Any, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    res = await founder.post(
        b(business, "/ask-us"),
        json={"subject": "The report is empty", "text": "Nothing shows", "kind": "problem", "page": "/money"},
    )
    assert res.status_code == 201, res.text
    q = res.json()
    assert q["number"] == 1 and q["status"] == "open" and not q["unread"]
    # A viewer let into one part may ask too, and sees only their own.
    helper = await other_user(app)
    async with services.db.session() as s:
        s.add(Membership(user_id=uuid.UUID(helper.user["id"]), business_id=bid, role="viewer", areas=["finance"]))
    assert (await helper.get(b(business, "/ask-us"))).json()["items"] == []
    assert (await helper.get(b(business, f"/ask-us/{q['id']}"))).status_code == 404
    assert (await helper.post(b(business, "/ask-us"), json={"subject": "Hi", "text": "How?"})).status_code == 201
    assert len((await founder.get(b(business, "/ask-us"))).json()["items"]) == 2

    # Nobody outside the people who look after them.
    staff = await _staff(app, services)
    outsider = await _operator(app, services, staff, "Bo")
    desk = "/api/v1/bench/support"
    assert (await outsider.get(f"{desk}/{bid}/{q['id']}")).status_code == 404
    assert (await helper.get(desk)).status_code == 403
    seen = (await staff.get(f"{desk}?search={business['name']}")).json()
    mine = [a for a in seen["asks"] if a["business_id"] == str(bid)]
    assert {a["subject"] for a in mine} == {"The report is empty", "Hi"} and seen["totals"]["to_answer"] >= 2
    one = f"{desk}/{bid}/{q['id']}"
    assert (await staff.post(f"{one}/note", json={"text": "Known bug"})).json()["messages"][-1]["side"] == "note"
    assert (await staff.post(f"{one}/take", json={})).json()["mine"]
    before = len(services.sent_emails)
    res = await staff.post(f"{one}/answer", json={"text": "Fixed. Look again?"})
    assert res.status_code == 200 and res.json()["status"] == "waiting"
    await Worker(services).run_until_idle()
    mail = [m for m in services.sent_emails[before:] if m["subject"].startswith("Project X answered")]
    assert len(mail) == 1 and "Fixed. Look again?" in mail[0]["text"] and f"/ask-us/{q['id']}" in mail[0]["text"]
    listed = next(x for x in (await founder.get(b(business, "/ask-us"))).json()["items"] if x["id"] == q["id"])
    assert listed["unread"]
    theirs = (await founder.get(b(business, f"/ask-us/{q['id']}"))).json()
    assert [m["side"] for m in theirs["messages"]] == ["client", "projectx"] and "Known bug" not in str(theirs)
    assert not (await founder.get(b(business, f"/ask-us/{q['id']}"))).json()["unread"]
    res = await founder.post(b(business, f"/ask-us/{q['id']}/reply"), json={"text": "Still empty"})
    assert res.json()["status"] == "open"
    res = await founder.post(b(business, f"/ask-us/{q['id']}/solved"), json={"rating": 5})
    assert res.json()["status"] == "solved" and res.json()["rating"] == 5
    done = (await staff.get(f"{desk}?show=solved&search={business['name']}")).json()["asks"]
    assert q["id"] in [a["id"] for a in done]


async def test_the_desk_counts_customers_who_wait_and_shows_no_words(
    services: Services, founder: Any, app: Any, business: dict[str, Any]
) -> None:
    t = await _asks(founder, business, subject="Secret matter", body="Very private")
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        (await s.get_one(Ticket, uuid.UUID(t))).sla_due_at = utcnow() - timedelta(hours=1)
    staff = await _staff(app, services)
    seen = (await staff.get(f"/api/v1/bench/support?search={business['name']}")).json()
    row = next(r for r in seen["customers"] if r["business_id"] == business["id"])
    assert (row["open"], row["late"]) == (1, 1) and "Secret" not in str(seen) and "private" not in str(seen)


async def test_the_practice_questions_fill_every_part_of_the_section_once(
    services: Services, app: Any, practice_village: dict[str, str]
) -> None:
    import httpx

    from projectx import seed_support, seed_village

    assert await seed_support.seed(services) is True
    assert await seed_support.seed(services) is False

    async def enter(email: str) -> tuple[httpx.AsyncClient, dict[str, Any]]:
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        res = await c.post("/api/v1/auth/login", json={"email": email, "password": practice_village[email]})
        assert res.status_code == 200, res.text
        return c, res.json()

    mira, me = await enter(seed_village.FOUNDER)
    bid = me["businesses"][0]["id"]
    home = f"/api/v1/b/{bid}"
    listed = (await mira.get(f"{home}/ops/tickets?status=open")).json()["items"]
    assert len(listed) == 5 and listed[0]["priority"] == "urgent" and sum(x["with_projectx"] for x in listed) == 1
    numbers = (await mira.get(f"{home}/ops/support")).json()
    assert numbers["late"] == 1 and numbers["rated"] >= 5 and len(numbers["answered_by"]) == 3
    assert {a["status"] for a in (await mira.get(f"{home}/ask-us")).json()["items"]} == {"open", "waiting"}
    staff, _ = await enter(seed_village.STAFF)
    names = ("Hillside Coffee Roasters", "Tidy Ledger", "Blue Door Web")
    desk = {n: (await staff.get(f"/api/v1/bench/support?search={n}")).json() for n in names}
    waiting = [a["late"] for d in desk.values() for a in d["asks"] if a["status"] == "open"]
    assert sorted(waiting) == [False, True]
    served = {n: next(r for r in d["customers"] if r["name"] == n) for n, d in desk.items()}
    assert [served[n]["open"] for n in names] == [5, 2, 1] and served[names[0]]["with_us"] == 1
