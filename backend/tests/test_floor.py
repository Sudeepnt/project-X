"""The live view: what every department, every agent and our own people are on, read only from records."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import httpx

from projectx.kernel.time import utcnow
from projectx.modules.ops.models import Ticket
from projectx.modules.people.hiring import Candidate, Opening
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.brain.words import listed
from projectx.spine.floor import agents, board
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.worker import Worker
from projectx.spine.packs.registry import PACKS
from tests.test_blueprint_gaps import b
from tests.test_human_help import _operator, _staff, _top_up
from tests.test_members_terms_and_health import _join
from tests.test_screen_staff import _assign
from tests.test_support import ARTICLE, _asks, _customer

DESK = "/api/v1/bench/floor"


async def _room(who: Any, business: dict[str, Any], module: str) -> dict[str, Any]:
    res = await who.get(b(business, f"/floor/{module}"))
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


def _browser(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _where(room: dict[str, Any], key: str) -> str | None:
    return next((c for c, cards in room["columns"].items() if any(x["key"] == key for x in cards)), None)


def _agent(floor: dict[str, Any], key: str) -> dict[str, Any]:
    out: dict[str, Any] = next(a for d in floor["departments"] for a in d["agents"] if a["key"] == key)
    return out


# ---------------------------------------------------------------- the maps


def test_every_agent_named_in_the_maps_exists_and_every_event_and_job_has_a_place(app: Any) -> None:
    from projectx.spine.jobs.registry import all_jobs
    from projectx.spine.ledger.events import all_event_types

    named = {*agents.EVENTS.values(), *(d.agent for d in agents.JOBS.values())}
    known = {*PACKS, *board.departments(), agents.ASSISTANT}
    assert named <= known, named - known
    kinds = {j.kind for j in all_jobs()}
    ours = {k for k in kinds if not k.startswith("test.")}
    assert set(agents.JOBS) | agents.PLUMBING == ours, (set(agents.JOBS) | agents.PLUMBING) ^ ours
    assert not set(agents.JOBS) & agents.PLUMBING
    events = {e.key for e in all_event_types()}
    # A department's event nobody mapped shows under its head. Say so here when that is meant; else add it to the map.
    heads = {e for e in events if agents.of_event(e) in board.departments()}
    assert heads == HEADS, heads ^ HEADS
    stale = [p for p in (*agents.EVENTS, *agents.NOT_WORK) if not any(e == p or e.startswith(f"{p}.") for e in events)]
    assert not stale, stale
    assert set(agents.SAID) <= events


HEADS = {
    *("gtm.account.changed", "gtm.consent.changed", "gtm.data_request.done", "gtm.payment.recorded"),
    *("gtm.contact.created", "gtm.contact.erased", "gtm.contact.stage_changed", "gtm.power.changed"),
    *("product.feedback.linked", "product.item.shipped", "product.release.published"),
}


def test_every_department_says_what_it_is_for_and_every_agent_has_a_name(app: Any) -> None:
    rooms = [*board.departments(), agents.OWN]
    assert set(rooms) <= set(board.HERE_FOR)
    seen = [a for r in rooms for a in agents.in_department(r)]
    assert len(seen) == len(set(seen)) and set(PACKS) <= set(seen)  # each agent sits in exactly one department
    assert all(agents.title(a) and not agents.title(a).islower() for a in seen)


def test_a_clients_words_are_turned_around_for_our_own_people() -> None:
    said = {"line": "Looked at your day", "key": "your", "agents": [{"step": "Handed back to you"}]}
    assert agents.theirs(said) == {
        "line": "Looked at their day",
        "key": "your",
        "agents": [{"step": "Handed back to them"}],
    }


def test_names_in_a_sentence() -> None:
    assert listed(["X"]) == "X" and listed(["X", "LinkedIn", "X"]) == "X and LinkedIn"
    assert listed(["a", "b", "c", "d"]) == "a, b and 2 more" and listed([]) == ""


def test_a_short_name_is_made_of_words_from_the_full_one(app: Any) -> None:
    for agent, short in agents.SHORT.items():
        full = PACKS[agent].title.lower()
        assert len(short) < len(full), agent
        assert all(w[:5] in full for w in short.lower().split() if w not in ("and", "in")), (short, full)


# ---------------------------------------------------------------- the client's side


async def test_a_question_moves_across_the_board_as_one_card(
    services: Services, settings: Settings, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    await _top_up(services, settings, uuid.UUID(business["id"]))
    ask = await _customer(founder, business)
    empty = await _room(founder, business, "ops")
    assert empty["totals"] == {"next": 0, "working": 0, "with_us": 0, "needs_you": 0, "done": 0, "outside": 0}
    assert empty["goal"] == {"text": board.HERE_FOR["ops"], "set": False}
    before = (await founder.get(b(business, "/floor/pulse"))).json()

    t = await _asks(founder, business, ask)
    after = (await founder.get(b(business, "/floor/pulse"))).json()
    assert after["mark"] != before["mark"]  # what tells an open screen to look again
    # The question has not been read yet: the job is due, and that is what the help desk is on.
    floor = (await founder.get(b(business, "/floor"))).json()
    assert _agent(floor, "ops.support")["state"] == "working" and floor["mark"] == after["mark"]

    res = await founder.post(b(business, f"/ops/tickets/{t}/hand"), json={})
    assert res.status_code == 200, res.text
    room = await _room(founder, business, "ops")
    assert _where(room, t) == "with_us"
    desk = _agent((await founder.get(b(business, "/floor"))).json(), "ops.support")
    # With us, so it doesn't wait for them as well, and nobody of theirs is at it: the chart and the board say the same.
    assert (desk["needs_you"], desk["with_us"], desk["in_hand"]) == (0, 1, 0)
    assert (room["totals"]["needs_you"], room["totals"]["with_us"]) == (0, 1)

    staff = await _staff(app, services)
    asha = await _operator(app, services, staff, "Asha")
    await _assign(staff, business, asha)
    assert "Asha" in [p["name"] for p in (await founder.get(b(business, "/floor"))).json()["projectx"]["people"]]
    queue = (await asha.get("/api/v1/bench/queue")).json()["items"]
    item = next(i for i in queue if i["business_id"] == business["id"])
    at = f"/api/v1/bench/items/{business['id']}/{item['item_id']}"
    assert (await asha.post(f"{at}/claim")).status_code == 200
    whole = (await founder.get(b(business, "/floor"))).json()
    her = next(p for p in whole["projectx"]["people"] if p["name"] == "Asha")
    assert her["here"] and her["in_hand"] == 1 and her["part"] == "looks_after"
    assert "parking" in her["doing"][0]["title"] and her["doing"][0]["department"] == "ops"
    card = next(c for c in (await _room(founder, business, "ops"))["columns"]["with_us"] if c["key"] == t)
    assert card["person"] == {"name": "Asha", "side": "projectx"} and card["step"] == "Being worked on now"
    ours = (await founder.get(b(business, "/floor/projectx"))).json()
    assert ours["totals"]["working"] == 1 and ours["columns"]["working"][0]["person"]["name"] == "Asha"

    sent = await asha.post(f"{at}/answer", json={"text": "Yes, right behind the building.", "solved": False})
    assert sent.status_code == 200, sent.text
    whole = (await founder.get(b(business, "/floor"))).json()
    her = next(p for p in whole["projectx"]["people"] if p["name"] == "Asha")
    assert (her["in_hand"], her["done_today"]) == (0, 1)
    room = await _room(founder, business, "ops")
    assert _where(room, t) == "working"  # on its way out
    await Worker(services).run_until_idle()
    room = await _room(founder, business, "ops")
    assert _where(room, t) == "working"  # answered: it waits for the customer now, and says so
    card = next(c for c in room["columns"]["working"] if c["key"] == t)
    assert card["waits"] and card["step"] == "Answered, waiting for the customer"
    assert room["totals"]["working"] == 0 and room["totals"]["outside"] == 1  # nobody here is at it


async def test_an_agent_that_waits_for_others_is_not_called_working(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        s.add(Ticket(business_id=bid, number=1, subject="Bag size", body="Which one?", status="waiting"))
    a_while = utcnow() + timedelta(hours=3)
    async with services.db.tenant(bid) as s:
        from projectx.spine.tenancy.models import Business

        found = await board.overview(s, await s.get_one(Business, bid), board.Reader(), a_while)
    desk = _agent(found, "ops.support")
    assert desk["state"] == "waiting" and "Bag size" in desk["line"] and found["counts"]["working"] == 0


async def test_a_job_that_runs_this_moment_shows_and_plumbing_does_not(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow()
    async with services.db.session() as s:
        for kind in ("strategy.whatif.answer", "spine.bus.deliver"):
            s.add(Job(kind=kind, business_id=bid, payload={}, status="running", run_at=now, locked_by="t"))
    floor = (await founder.get(b(business, "/floor"))).json()
    sim = _agent(floor, "strategy.scenarios")
    assert (sim["state"], sim["now"], sim["line"]) == ("working", True, "Running a simulation")
    assert (await founder.get(b(business, "/floor/pulse"))).json()["running"] == 1
    room = await _room(founder, business, "strategy")
    assert [c["title"] for c in room["columns"]["working"]] == ["Running a simulation"]


async def test_a_card_waiting_for_a_yes_counts_once_and_a_yes_moves_it_to_done(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    await founder.post(b(business, "/ops/articles"), json={**ARTICLE, "publish": True})
    ask = await _customer(founder, business)
    t = await _asks(founder, business, ask, subject="Can I move my ad dates?", body="Can I move my ad dates?")
    await Worker(services).run_until_idle()
    room = await _room(founder, business, "ops")
    assert _where(room, t) == "needs_you" and room["totals"]["needs_you"] == 1
    card = room["columns"]["needs_you"][0]
    assert card["can_yes"] and card["decision_id"]
    whole = (await founder.get(b(business, "/floor"))).json()
    ops = next(d for d in whole["departments"] if d["key"] == "ops")
    assert ops["needs_you"] == 1 and whole["counts"]["needs_you"] >= 1
    assert whole["first"] is not None
    screens = (await founder.get(b(business, "/floor/ops/screens"))).json()["items"]
    chat = next(x for x in screens if x["agent"] == "ops.support")
    assert chat["shape"] == "chat" and chat["messages"][0]["text"] == "Can I move my ad dates?"

    assert (await founder.post(b(business, f"/decisions/{card['decision_id']}/approve"), json={})).status_code == 200
    await Worker(services).run_until_idle()
    room = await _room(founder, business, "ops")
    assert room["totals"]["needs_you"] == 0
    assert any(c["decision_id"] == card["decision_id"] and c["step"] == "Done" for c in room["columns"]["done"])
    assert room["done_today"] >= 1


async def test_a_member_let_into_some_departments_sees_those(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    some = await _join(services, _browser(app), business, role="editor", areas=["finance"])
    floor = (await some.get(b(business, "/floor"))).json()
    assert [d["key"] for d in floor["departments"]] == ["finance"]
    assert floor["assistant"] is None and floor["team"] == []
    assert (await some.get(b(business, "/floor/finance"))).status_code == 200
    for shut in ("ops", "people", "spine", "nothing"):
        assert (await some.get(b(business, f"/floor/{shut}"))).status_code == 404
        assert (await some.get(b(business, f"/floor/{shut}/screens"))).status_code == 404
    whole = (await founder.get(b(business, "/floor"))).json()
    assert {d["key"] for d in whole["departments"]} == set(board.departments())
    assert {p["role"] for p in whole["team"]} == {"owner", "editor"}


async def test_pay_and_candidates_stay_with_the_owner_and_admins(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        job = Opening(business_id=bid, title="Night baker", currency="INR", opened_on=utcnow().date())
        s.add(job)
        await s.flush()
        s.add(
            Candidate(
                business_id=bid,
                opening_id=job.id,
                name="Rosa Applicant",
                email="rosa@example.com",
                stage="interview",
                interview_at=utcnow() + timedelta(days=2),
            )
        )
    editor = await _join(services, _browser(app), business, role="editor")
    mine, theirs = await _room(founder, business, "people"), await _room(editor, business, "people")
    assert "Rosa Applicant" in str(mine["columns"]) and "Rosa Applicant" not in str(theirs["columns"])


# ---------------------------------------------------------------- our own people's side


async def test_the_desk_sees_our_people_and_clients_and_no_customer_words(
    services: Services, settings: Settings, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    await _top_up(services, settings, uuid.UUID(business["id"]))
    ask = await _customer(founder, business, "Zelda Quiet")
    t = await _asks(founder, business, ask, subject="Private parking matter", body="Zelda wants to know")
    assert (await founder.post(b(business, f"/ops/tickets/{t}/hand"), json={})).status_code == 200
    staff = await _staff(app, services)
    asha, stranger = [await _operator(app, services, staff, n) for n in ("Asha", "Noor")]
    await _assign(staff, business, asha)

    mine = (await asha.get(DESK)).json()
    assert [p["name"] for p in mine["people"]] == ["Asha"] and mine["people"][0]["me"] and not mine["staff"]
    assert mine["people"][0]["waiting"] == 1 and mine["people"][0]["here"]
    row = next(c for c in mine["clients"] if c["business_id"] == business["id"])
    assert row["waiting"] == 1 and row["person"] == "Asha"
    every = (await staff.get(f"{DESK}?search={business['name']}")).json()
    assert {"Asha", "Noor"} <= {p["name"] for p in every["people"]} and every["staff"]
    seen = [mine, every]
    for path in (business["id"], f"{business['id']}/ops"):
        for who in (asha, staff):
            res = await who.get(f"{DESK}/{path}")
            assert res.status_code == 200, res.text
            seen.append(res.json())
        assert (await stranger.get(f"{DESK}/{path}")).status_code == 404
    assert all("Zelda" not in str(x) and "parking matter" not in str(x) for x in seen)
    room = seen[-1]
    assert room["totals"]["with_us"] == 1 and room["goal"]
    assert (await founder.get(DESK)).status_code in (403, 404)  # a client is no part of the desk


async def test_the_practice_village_never_shows_our_people_a_customer_s_name(
    services: Services, app: Any, practice_village: dict[str, str]
) -> None:
    """Every department of a full business, read by our side: no name of any contact, and by its owner: all there."""
    from sqlalchemy import select

    from projectx.seed_village import FOUNDER, STAFF
    from projectx.spine.twin.models import Contact

    async def enter(email: str) -> tuple[httpx.AsyncClient, dict[str, Any]]:
        c = _browser(app)
        res = await c.post("/api/v1/auth/login", json={"email": email, "password": practice_village[email]})
        assert res.status_code == 200, res.text
        return c, res.json()

    mira, me = await enter(FOUNDER)
    staff, _ = await enter(STAFF)
    bid = me["businesses"][0]["id"]
    async with services.db.tenant(uuid.UUID(bid)) as s:
        names = {n for n in await s.scalars(select(Contact.name)) if n and len(n) > 4}
    assert names
    whole = (await staff.get(f"{DESK}/{bid}")).json()
    read = [str(whole)]
    for d in whole["departments"]:
        res = await staff.get(f"{DESK}/{bid}/{d['key']}")
        assert res.status_code == 200, res.text
        read.append(str(res.json()))
        own = await mira.get(f"/api/v1/b/{bid}/floor/{d['key']}")
        assert own.status_code == 200, own.text
        full = own.json()
        assert full["needs_you"] == full["totals"]["needs_you"], d["key"]  # the overview and the board agree
        assert full["with_us"] == full["totals"]["with_us"], d["key"]
        keys = [c["key"] for column in full["columns"].values() for c in column]
        assert len(keys) == len(set(keys)), d["key"]  # one piece of work, one card
        assert (await mira.get(f"/api/v1/b/{bid}/floor/{d['key']}/screens")).status_code == 200
    leaked = [n for n in names if any(n in text for text in read)]
    assert not leaked, leaked[:3]
