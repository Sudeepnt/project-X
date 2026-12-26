"""What the "experts and partners" screens lean on: a handed-back case the founder can answer, a professional's list
with names on it and what they may put forward, a queue that says which money a quote is in, the staff's list of
licences to check, countries no lawyer has answered for, meetings that say who they are with and stop waiting when
turned down, and conversations with other businesses' assistants that say how far each one got."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.modules.network import a2a
from projectx.services import Services
from projectx.spine import safe_fetch
from projectx.spine.desk.models import Professional
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from tests.conftest import new_business
from tests.test_a2a_and_mandates import _rpc, n
from tests.test_blueprint_gaps import b, other_user
from tests.test_desk_handshake import _professional, _setup
from tests.test_village import _member, _staff


async def _ask(founder: Any, business: dict[str, Any], **more: Any) -> dict[str, Any]:
    body = {"kind": "tax", "title": "Check the quarterly return", **more}
    res = await founder.post(b(business, "/desk/requests"), json=body)
    assert res.status_code == 201, res.text
    return dict(res.json())


async def test_a_case_handed_back_is_answered_and_returns_to_the_same_person(
    services: Services, app: Any, founder: Any
) -> None:
    business, _ = await _setup(services, founder)
    r = await _ask(founder, business)
    case = f"/api/v1/desk/cases/{business['id']}/{r['id']}"
    early = await founder.post(b(business, f"/desk/requests/{r['id']}/answer"), json={"text": "Here"})
    assert early.status_code == 409  # nothing was handed back yet
    pro = await _professional(app, services, "tax")
    assert (await pro.post(f"{case}/accept")).status_code == 200
    assert (await pro.post(f"{case}/return", json={"reason": "Send the November bank statement"})).status_code == 200
    over = (await pro.get("/api/v1/desk/cases?state=finished")).json()["items"]
    assert [(i["request_id"], i["status"]) for i in over] == [(r["id"], "returned")]

    waiting = (await founder.get(b(business, "/desk/requests?status=quoted,returned"))).json()["items"]
    assert [i["id"] for i in waiting] == [r["id"]] and waiting[0]["created_at"]
    back = await founder.post(
        b(business, f"/desk/requests/{r['id']}/answer"),
        json={
            "text": "It is in the shared folder.",
            "documents": [{"name": "Statement", "url": "https://x.example/s"}],
        },
    )
    assert back.status_code == 200, back.text
    assert back.json()["status"] == "accepted" and back.json()["respond_by"]
    assert back.json()["professional"] == pro.profile["name"] and back.json()["returned_reason"] is None

    seen = (await pro.get(case)).json()
    assert seen["packet"]["answers"][0]["asked"] == "Send the November bank statement"
    assert seen["packet"]["answers"][0]["text"] == "It is in the shared folder."
    assert seen["packet"]["documents"][0]["name"] == "Statement"
    assert [i["request_id"] for i in (await pro.get("/api/v1/desk/cases")).json()["items"]] == [r["id"]]

    # If that person has left the desk since, the case goes to the open queue and they can't read it any more.
    await pro.post(f"{case}/return", json={"reason": "One more thing"})
    async with services.db.session() as s:
        await s.execute(
            update(Professional).where(Professional.id == uuid.UUID(pro.profile["id"])).values(status="suspended")
        )
    again = await founder.post(b(business, f"/desk/requests/{r['id']}/answer"), json={"text": "Done"})
    assert again.json()["status"] == "open" and again.json()["professional"] is None
    async with services.db.session() as s:
        await s.execute(
            update(Professional).where(Professional.id == uuid.UUID(pro.profile["id"])).values(status="verified")
        )
    assert (await pro.get(case)).status_code == 404
    assert any(i["request_id"] == r["id"] for i in (await pro.get("/api/v1/desk/queue")).json()["items"])


async def test_a_professional_sees_the_money_a_quote_is_in_and_only_the_names_of_cases_they_hold(
    services: Services, app: Any, founder: Any
) -> None:
    business, _ = await _setup(services, founder)
    r = await _ask(founder, business, tier=3, title="Take over our tax letters")
    pro, other = await _professional(app, services, "tax"), await _professional(app, services, "tax")
    line = next(i for i in (await pro.get("/api/v1/desk/queue")).json()["items"] if i["request_id"] == r["id"])
    assert line["currency"] == business["currency"]
    assert "title" not in line  # what it is about stays hidden until someone takes it

    case = f"/api/v1/desk/cases/{business['id']}/{r['id']}"
    quoted = await pro.post(f"{case}/accept", json={"quote_minor": 150_000, "quote_note": "Fixed fee"})
    assert quoted.json()["status"] == "quoted"
    mine = (await pro.get("/api/v1/desk/cases")).json()["items"]
    assert [(i["title"], i["status"]) for i in mine] == [("Take over our tax letters", "quoted")]
    assert (await other.get("/api/v1/desk/cases")).json()["items"] == []
    assert (await other.get(case)).status_code == 404
    assert (await pro.get(case)).json()["may_propose"] == []  # nothing until the quote is accepted

    await founder.post(b(business, f"/desk/requests/{r['id']}/quote"), json={"accept": True})
    whole = (await pro.get(case)).json()
    assert whole["currency"] == business["currency"] and "rating" not in whole and "rating_comment" not in whole
    offered = [a["action_type"] for a in whole["may_propose"]]
    assert "finance.file_tax" in offered and "finance.pay_bill" not in offered
    put = await pro.post(f"{case}/propose", json={"action_type": "finance.file_tax", "title": "File the return"})
    assert put.status_code == 200 and put.json()["decision_id"], put.text


async def test_requests_come_in_pages(founder: Any, business: dict[str, Any]) -> None:
    ids = [(await _ask(founder, business, title=f"Question {i}"))["id"] for i in range(3)]
    first = (await founder.get(b(business, "/desk/requests?limit=2"))).json()
    assert [i["id"] for i in first["items"]] == [ids[2], ids[1]] and first["next_cursor"]
    rest = (await founder.get(b(business, f"/desk/requests?limit=2&cursor={first['next_cursor']}"))).json()
    assert [i["id"] for i in rest["items"]] == [ids[0]] and rest["next_cursor"] is None
    settings = (await founder.get(b(business, "/desk/settings"))).json()
    assert settings["kind_modules"]["legal"] == ["legal"]
    assert (await founder.get(b(business, "/desk/charges"))).json() == {"items": [], "next_cursor": None}


async def test_staff_find_the_licences_to_check_and_the_countries_nobody_has_confirmed(
    services: Services, app: Any, founder: Any
) -> None:
    pro = await other_user(app, "Applicant")
    profile = {"name": "Nila Example", "kind": "legal", "licence_no": "BAR-1", "country": "np"}
    pid = (await pro.put("/api/v1/desk/profile", json=profile)).json()["id"]
    staff = await _staff(app, services)
    assert (await founder.get("/api/v1/desk/professionals")).status_code == 403
    assert (await pro.get("/api/v1/desk/professionals")).status_code == 403

    waiting = (await staff.get("/api/v1/desk/professionals?status=pending")).json()["items"]
    line = next(i for i in waiting if i["id"] == pid)
    assert line["licence_no"] == "BAR-1" and line["applied_at"]
    assert (await staff.post(f"/api/v1/desk/professionals/{pid}/verify")).json()["status"] == "verified"
    waiting = (await staff.get("/api/v1/desk/professionals?status=pending")).json()["items"]
    assert pid not in [i["id"] for i in waiting]

    countries = (await staff.get("/api/v1/desk/country-structures")).json()["countries"]
    nepal = next(c for c in countries if c["country"] == "NP")
    assert nepal["verified_professionals"] == 1 and nepal["serving_without_confirmation"] is True


async def test_a_meeting_says_who_it_is_with_and_stops_waiting_when_turned_down(
    services: Services, app: Any, founder: Any
) -> None:
    business = await new_business(founder, name="Alder Bakery")
    peer = await other_user(app, "Peer")
    other = await new_business(peer, name="Birch Mill")
    code = (await founder.post(n(business, "/handshake/invites"), json={})).json()["code"]
    assert (await peer.post(n(other, "/handshake/accept"), json={"code": code})).status_code == 201
    link = (await founder.get(n(business, "/handshake/links"))).json()["items"][0]
    met = await founder.post(n(business, f"/handshake/links/{link['id']}/meet"), json={"title": "Flour for spring"})
    assert met.json()["status"] == "proposed", met.text

    mine = (await founder.get(n(business, "/handshake/meetings"))).json()["items"][0]
    theirs = (await peer.get(n(other, "/handshake/meetings"))).json()["items"][0]
    assert (mine["with"], mine["role"], mine["decision_id"]) == ("Birch Mill", "asked", None)
    assert theirs["with"] == "Alder Bakery" and theirs["decision_id"]

    no = await peer.post(b(other, f"/decisions/{theirs['decision_id']}/reject"), json={"reason_code": "bad_timing"})
    assert no.status_code == 200, no.text
    await Worker(services).run_until_idle()
    assert (await founder.get(n(business, "/handshake/meetings"))).json()["items"][0]["status"] == "declined"
    assert (await peer.get(n(other, "/handshake/meetings"))).json()["items"][0]["status"] == "declined"
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        told = set((await s.execute(select(Notification.kind))).scalars())
    assert "network.meeting" in told


async def test_conversations_with_outside_assistants_say_how_far_they_got(
    services: Services, app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    staff = await _staff(app, services)
    owner, biz = await _member(app, services, staff, "Cedar Prints", sells=["printing"])

    async def fake_card(url: str) -> tuple[dict[str, Any], str]:
        return {"name": "Willow Paper", "url": "https://willow.example/a2a"}, f"{url}/card.json"

    async def down(url: str, payload: dict[str, Any], **_: Any) -> tuple[int, Any]:
        raise OSError("connection refused")

    monkeypatch.setattr(a2a, "fetch_card", fake_card)
    wrote = await owner.post(n(biz, "/a2a/outbound"), json={"agent_url": "https://willow.example", "text": "Hello"})
    assert wrote.status_code == 202, wrote.text
    line = (await owner.get(n(biz, "/a2a/outbound"))).json()["items"][0]
    assert line["last_decision"] == {"id": wrote.json()["decision_id"], "status": "pending"} and line["updated_at"]
    said_no = b(biz, f"/decisions/{wrote.json()['decision_id']}/reject")
    assert (await owner.post(said_no, json={"reason_code": "other"})).status_code == 200
    line = (await owner.get(n(biz, "/a2a/outbound"))).json()["items"][0]
    assert line["last_decision"]["status"] == "rejected" and line["history"] == []

    async with services.db.tenant(uuid.UUID(biz["id"])) as s:
        await s.execute(update(a2a.A2AOutbound).values(remote_task_id="t-1", status="submitted"))
    monkeypatch.setattr(safe_fetch, "post_json_public", down)
    unreachable = await owner.post(n(biz, f"/a2a/outbound/{line['id']}/refresh"))
    assert unreachable.status_code == 422 and "can't be reached" in unreachable.json()["detail"]
    assert (await owner.get(n(biz, "/a2a/inbox"))).json()["items"] == []


async def test_signed_permissions_come_by_kind_and_in_pages(founder: Any, business: dict[str, Any]) -> None:
    for _ in range(3):
        assert (await founder.post(n(business, "/mandates/intent"), json={"days": 7})).status_code == 201
    first = (await founder.get(n(business, "/mandates?kind=intent&limit=2"))).json()
    assert len(first["items"]) == 2 and first["next_cursor"] and first["items"][0]["created_at"]
    rest = (await founder.get(n(business, f"/mandates?kind=intent&limit=2&cursor={first['next_cursor']}"))).json()
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None
    assert (await founder.get(n(business, "/mandates?kind=cart"))).json()["items"] == []


async def test_a_message_from_outside_is_announced_with_a_link_to_the_conversation(
    services: Services, app: Any, client: Any
) -> None:
    staff = await _staff(app, services)
    owner, biz = await _member(app, services, staff, "Aspen Prints", sells=["printing"])
    said = {"role": "user", "messageId": "m-1", "parts": [{"kind": "text", "text": "Do you print menus?"}]}
    agent = {"agent": {"name": "Willow Cafe", "url": "https://willow.example"}}
    await _rpc(client, biz["card_id"], "message/send", {"message": said, "metadata": agent})
    talk = (await owner.get(n(biz, "/a2a/inbox"))).json()["items"][0]
    async with services.db.tenant(uuid.UUID(biz["id"])) as s:
        notes = (await s.execute(select(Notification).where(Notification.kind == "network.a2a.message"))).scalars()
        told = [(x.title, x.link, x.subject_kind, str(x.subject_id)) for x in notes]
    assert told == [("Willow Cafe sent a message", f"/experts/{talk['id']}?of=in", "a2a_task", talk["id"])]


async def test_someone_from_outside_is_known_as_a_professional_and_not_as_our_own_person(
    services: Services, app: Any
) -> None:
    pro = await _professional(app, services, "tax")
    me = (await pro.get("/api/v1/auth/me")).json()["user"]
    assert me["professional"] is True and me["desk"] is False
    someone = await other_user(app)
    assert (await someone.get("/api/v1/auth/me")).json()["user"]["professional"] is False
