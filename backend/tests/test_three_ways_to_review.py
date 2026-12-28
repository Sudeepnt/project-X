"""The client's three choices on every waiting card: review it myself, send it to the Project X team, always send it.

A card our people have isn't counted or nagged about as waiting for the client; it can be taken back; an empty help
balance says so instead of quietly keeping the work; and our person sees the words and pictures the client would."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.bench.models import BenchQueueItem, HelpItem, HelpRule
from projectx.spine.decisions.jobs import expire_decisions
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Membership
from tests.test_blueprint_gaps import b, other_user
from tests.test_gtm_publishing import gtm
from tests.test_human_help import _card, _item_for, _operator, _staff, _top_up
from tests.test_screen_staff import _assign
from tests.test_social_posts import _accounts, _item, _write


async def _choose(who: Any, business: dict[str, Any], card: Any, **body: Any) -> Any:
    return await who.post(b(business, f"/decisions/{card}/review"), json=body)


async def _read(who: Any, business: dict[str, Any], card: Any) -> dict[str, Any]:
    res = await who.get(b(business, f"/decisions/{card}"))
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


async def _count(who: Any, business: dict[str, Any]) -> tuple[int, int]:
    got = (await who.get(b(business, "/decisions/count"))).json()
    return got["pending"], got["with_projectx"]


async def _told(services: Services, business: dict[str, Any], kind: str) -> list[Notification]:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        return list(
            await s.scalars(select(Notification).where(Notification.business_id == bid, Notification.kind == kind))
        )


async def test_send_one_card_and_take_it_back(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    card = await _card(services, bid)
    other = await _card(services, bid)
    before, none = await _count(founder, business)
    assert none == 0

    # What the three choices say: the price, that nothing is in the balance, and how many like it wait.
    seen = await _read(founder, business, card)
    assert seen["review"]["with"] == "you"
    choices = seen["choices"]
    assert choices["may_send"] and choices["may_always"] and choices["price_minor"] == 25
    assert choices["enough_for"] == 0 and choices["waiting_like_it"] == 1 and choices["rule"] is None
    assert choices["kind"] == "Send a drafted email"

    # An empty balance says so, and changes nothing (no rule either).
    res = await _choose(founder, business, card, to="projectx", always=True)
    assert res.status_code == 409 and res.json()["code"] == "wallet_empty"
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(HelpRule.id).where(HelpRule.business_id == bid)) is None

    await _top_up(services, settings, bid, 1500)
    res = await _choose(founder, business, card, to="projectx")
    assert res.status_code == 200, res.text
    assert res.json()["sent"] == 1 and res.json()["scope"] is None
    assert res.json()["decision"]["review"]["with"] == "projectx"
    assert await _count(founder, business) == (before - 1, 1)
    home = (await founder.get(b(business, "/cockpit"))).json()["decisions"]
    assert home["with_projectx"] == 1 and str(card) not in [d["id"] for d in home["items"]]
    ours = (await founder.get(b(business, "/decisions?status=pending&who=projectx"))).json()["items"]
    mine = (await founder.get(b(business, "/decisions?status=pending&who=you"))).json()["items"]
    assert [d["id"] for d in ours] == [str(card)] and str(other) in [d["id"] for d in mine]
    assert str(card) not in [d["id"] for d in mine]

    # Only this one: the next of its kind waits for the client as before.
    later = await _card(services, bid)
    assert (await _item_for(services, bid, later)).handler == "founder"

    # Taken back: it waits for them again and nothing is charged.
    res = await _choose(founder, business, card, to="me")
    assert res.status_code == 200 and res.json()["decision"]["review"]["with"] == "you"
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["balance_minor"] == 1500 and w["held_minor"] == 0
    assert (await _count(founder, business))[1] == 0

    # A card they sent can still be answered by them.
    await _choose(founder, business, card, to="projectx")
    ok = await founder.post(b(business, f"/decisions/{card}/approve"), json={})
    assert ok.status_code == 200, ok.text
    late = await _choose(founder, business, card, to="projectx")
    assert late.status_code == 409


async def test_always_send_this_kind_and_the_ones_that_wait_now(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:  # whatever a new business starts with stays out of the count
        await s.execute(update(Decision).where(Decision.business_id == bid).values(status="cancelled"))
    cards = [await _card(services, bid) for _ in range(3)]
    another = await _card(services, bid, action="test.help_breaks")
    await _top_up(services, settings, bid, 1500)
    pending_notes = len(await _told(services, business, "decision.pending"))

    res = await _choose(founder, business, cards[0], to="projectx", always=True, waiting_too=True)
    assert res.status_code == 200, res.text
    assert res.json()["sent"] == 3 and res.json()["left"] == 0 and res.json()["scope"] == "test.help_send_email"
    assert await _count(founder, business) == (1, 3)

    # The next one goes over by itself, and nobody is told that it needs them.
    fourth = await _card(services, bid)
    seen = await _read(founder, business, fourth)
    assert seen["review"]["with"] == "projectx" and seen["review"]["always"] is True
    assert seen["choices"]["rule"] == {
        "scope": "test.help_send_email",
        "kind": "Send a drafted email",
        "to": "projectx",
    }
    assert len(await _told(services, business, "decision.pending")) == pending_notes
    assert (await _item_for(services, bid, another)).handler == "founder"

    # The list of kinds says who reviews each, and "everything" sums what waits.
    kinds = {k["scope"]: k for k in (await founder.get(b(business, "/help/kinds"))).json()["kinds"]}
    assert kinds["test.help_send_email"]["to"] == "projectx" and kinds["test.help_send_email"]["own_rule"]
    assert kinds["test.help_breaks"]["to"] == "founder" and kinds["test.help_breaks"]["waiting"] == 1
    assert kinds["*"]["to"] == "founder"

    # Everything: the other kind goes too, and an older choice about it no longer wins.
    mine = await _choose(founder, business, another, to="me", always=True)
    assert mine.status_code == 200
    res = await _choose(founder, business, another, to="projectx", always=True, everything=True)
    assert res.json()["scope"] == "*" and res.json()["sent"] == 1
    fifth = await _card(services, bid, action="test.help_breaks")
    assert (await _item_for(services, bid, fifth)).handler == "projectx"

    # Back to reviewing this kind themselves: the next one waits for them again, though "everything" still stands.
    res = await _choose(founder, business, fourth, to="me", always=True)
    assert res.status_code == 200
    sixth = await _card(services, bid)
    assert (await _item_for(services, bid, sixth)).handler == "founder"


async def test_when_the_balance_runs_out_the_rest_stays_and_says_so_once(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any], app: Any
) -> None:
    bid = uuid.UUID(business["id"])
    cards = [await _card(services, bid) for _ in range(4)]
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    res = await staff.post(
        f"/api/v1/bench/wallets/{business['id']}/adjust", json={"amount_minor": -1450, "note": "Two reviews left"}
    )
    assert res.status_code == 200, res.text
    res = await _choose(founder, business, cards[0], to="projectx", always=True, waiting_too=True)
    assert res.json()["sent"] == 2 and res.json()["left"] == 2
    for _ in range(3):  # work that arrives by the standing choice stays with them, and they hear it once a day
        late = await _card(services, bid)
        assert (await _item_for(services, bid, late)).handler == "founder"
    (note,) = await _told(services, business, "help.wallet_empty")
    assert note.link == "/help"


async def test_who_may_choose(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any], app: Any
) -> None:
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    card = await _card(services, bid)
    helper, limited = await other_user(app, "Editor"), await other_user(app, "One department")
    async with services.db.session() as s:
        s.add(Membership(user_id=uuid.UUID(helper.user["id"]), business_id=bid, role="editor"))
        s.add(Membership(user_id=uuid.UUID(limited.user["id"]), business_id=bid, role="editor", areas=["gtm"]))
    seen = (await _read(helper, business, card))["choices"]
    assert seen["may_send"] is True and seen["may_always"] is False
    assert (await _choose(helper, business, card, to="projectx", always=True)).status_code == 403
    assert (await _choose(helper, business, card, to="projectx")).status_code == 200
    assert (await _choose(helper, business, card, to="me")).status_code == 200

    # Someone who runs one department answers its cards, but doesn't spend the business's money.
    seen = (await _read(limited, business, card))["choices"]
    assert seen["may_send"] is False and seen["may_always"] is False
    assert (await _choose(limited, business, card, to="projectx")).status_code == 403


async def test_our_person_sees_the_post_changes_it_and_the_client_hears_the_answer(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any], app: Any
) -> None:
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff, "Asha")
    await _assign(staff, business, asha)
    await _accounts(founder, business, "x")
    item = await _write(services, founder, business)
    card = item["decision_id"]
    res = await _choose(founder, business, card, to="projectx")
    assert res.status_code == 200, res.text

    # The post says who has it, and nobody is asked to answer it.
    item = await _item(founder, business, item["id"])
    assert item["state"] == "with_us" and item["card_id"] == card
    review = (await founder.get(gtm(business, "/content?needs_you=true"))).json()["items"]
    assert item["id"] not in [i["id"] for i in review]
    clients = (await asha.get("/api/v1/bench/posts")).json()
    row = next(c for c in clients["items"] if c["business_id"] == business["id"])
    assert row["to_approve"] == 0

    # The queue says when it is wanted, and moving the post moves that.
    q = next(i for i in (await asha.get("/api/v1/bench/queue")).json()["items"] if i["business_id"] == business["id"])
    assert 47 * 60 < q["due_minutes"] <= 48 * 60
    soon = utcnow() + timedelta(minutes=50)
    res = await founder.patch(gtm(business, f"/content/{item['id']}"), json={"planned_for": soon.isoformat()})
    assert res.status_code == 200, res.text
    q = (await asha.get("/api/v1/bench/queue")).json()["items"]
    assert q[0]["business_id"] == business["id"] and q[0]["due_minutes"] <= 50  # and it is on top now

    path = f"/api/v1/bench/items/{bid}/{q[0]['item_id']}"
    assert (await asha.post(f"{path}/claim")).status_code == 200
    shown = await _read(founder, business, card)
    assert shown["review"] | {"since": ""} == {
        "with": "projectx",
        "person": "Asha",
        "in_hand": True,
        "since": "",
        "always": False,
        "handed_back": None,
        "answered_by_us": False,
    }
    packet = (await asha.get(path)).json()
    (version,) = packet["decision"]["preview"]["variants"]
    assert version["platform"] == "x" and version["text"] and packet["always"] is False
    assert packet["decision"]["wanted_by"] and packet["business"]["timezone"]

    edits = {version["id"]: {"text": "We roast on Tuesdays, and the door is open."}}
    res = await asha.post(f"{path}/approve", json={"payload_patch": {"edits": edits}, "note": "Shorter"})
    assert res.status_code == 200, res.text
    (note,) = await _told(services, business, "help.reviewed")
    assert note.title.startswith("Approved for you") and "Asha" in note.body and "changed it" in note.body
    await Worker(services).run_until_idle()
    item = await _item(founder, business, item["id"])
    assert item["state"] == "scheduled" and item["variants"][0]["text"].startswith("We roast on Tuesdays")
    after = await _read(founder, business, card)
    assert after["review"]["answered_by_us"] is True and after["review"]["person"] == "Asha"


async def test_handed_back_and_not_reviewed_in_time(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any], app: Any
) -> None:
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff, "Asha")
    await _assign(staff, business, asha)
    card = await _card(services, bid)
    await _choose(founder, business, card, to="projectx")
    item = await _item_for(services, bid, card)
    path = f"/api/v1/bench/items/{bid}/{item.id}"
    await asha.post(f"{path}/claim")
    res = await asha.post(f"{path}/return", json={"reason": "Only you know if this price is right"})
    assert res.status_code == 200, res.text
    back = (await _read(founder, business, card))["review"]
    assert back["with"] == "you" and back["handed_back"] == "Only you know if this price is right"

    # Nobody got to it before its time: it stops, costs nothing, and the client is told.
    late = await _card(services, bid, expires_at=utcnow() + timedelta(minutes=30))
    await _choose(founder, business, late, to="projectx")
    async with services.db.tenant(bid) as s:
        await s.execute(update(Decision).where(Decision.id == late).values(expires_at=utcnow() - timedelta(minutes=1)))
    await expire_decisions(services, utcnow())
    (note,) = await _told(services, business, "help.missed")
    assert "weren't charged" in note.body
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["balance_minor"] == 1500 and w["held_minor"] == 0
    async with services.db.session() as s:
        rows = (await s.scalars(select(BenchQueueItem).where(BenchQueueItem.business_id == bid))).all()
        assert all(r.status == "closed" for r in rows)


async def test_a_post_only_they_can_put_up_is_never_sent(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any]
) -> None:
    """Posting by hand needs the business's own login, so no choice sends it, not even "everything"."""
    from projectx.spine.decisions.service import Proposal, propose

    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    card = await _card(services, bid)
    res = await _choose(founder, business, card, to="projectx", always=True, everything=True)
    assert res.status_code == 200
    async with services.db.tenant(bid) as s:
        out = await propose(
            s, bid, Proposal(action_type="gtm.publish_manual", title="Post this on Reddit yourself", payload={})
        )
    assert out.decision_id is not None
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(HelpItem.handler).where(HelpItem.decision_id == out.decision_id)) == "founder"
    assert (await _read(founder, business, out.decision_id))["choices"] is None
    assert (await _choose(founder, business, out.decision_id, to="projectx")).json()["code"] == "yours_only"
