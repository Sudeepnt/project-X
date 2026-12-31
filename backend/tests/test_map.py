"""The business's own map: written by its admins or by our people, used the next minute, and never a way to lose
something or to see what one shouldn't."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text, update

from projectx.kernel.errors import ValidationFailed
from projectx.modules.gtm.compliance.service import erase_contact, export_contact
from projectx.services import Services
from projectx.spine import retention
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.ledger.service import Actor
from projectx.spine.map import shape, starters
from projectx.spine.map.models import MapExtra, MapLink, MapRecord
from projectx.spine.map.shape import Detail, Shape
from projectx.spine.map.values import Wrong, clean, turned
from projectx.spine.notifications.models import Notification
from projectx.spine.tenancy.models import Membership
from projectx.spine.twin.models import Contact
from tests.conftest import sign_up
from tests.test_human_help import _operator, _staff
from tests.test_screen_staff import _assign


def m(business: dict[str, Any], path: str = "") -> str:
    return f"/api/v1/b/{business['id']}/map{path}"


def desk(business: dict[str, Any], path: str = "") -> str:
    return f"/api/v1/bench/map/{business['id']}/edit{path}"


CASES: dict[str, Any] = {
    "kinds": [
        {
            "key": "own_case",
            "title": "Case",
            "many": "Cases",
            "department": "ops",
            "name_label": "Case name",
            "details": [
                {
                    "key": "state",
                    "title": "State",
                    "type": "choice",
                    "stands": True,
                    "choices": [
                        {"key": "open", "title": "Open"},
                        {"key": "waiting", "title": "Waiting"},
                        {"key": "closed", "title": "Closed"},
                    ],
                },
                {"key": "caseNumber", "title": "Case number", "unique": True},
                {"key": "court", "title": "Court"},
                {"key": "worth", "title": "Worth", "type": "money", "private": True},
                {"key": "phone", "title": "Phone", "type": "phone"},
                {"key": "openedOn", "title": "Opened on", "type": "date"},
            ],
            "actions": [
                {
                    "key": "close",
                    "title": "Close the case",
                    "yes": True,
                    "when": ["open", "waiting"],
                    "sets": [
                        {"detail": "state", "how": "value", "value": "closed"},
                        {"detail": "court", "how": "ask"},
                    ],
                },
                {
                    "key": "wait",
                    "title": "Put on hold",
                    "sets": [{"detail": "state", "how": "value", "value": "waiting"}],
                },
            ],
        }
    ],
    "links": [{"key": "case_client", "title": "Client", "back": "Cases", "of": "own_case", "to": "client"}],
    "extras": [{"kind": "client", "details": [{"key": "fileNumber", "title": "File number"}]}],
}


async def _edit(who: Any, address: str, change: Any) -> dict[str, Any]:
    now = (await who.get(address)).json()
    res = await who.put(address, json={"shape": change(now["shape"]), "rev": now["rev"]})
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


async def _publish(who: Any, address: str) -> dict[str, Any]:
    res = await who.post(f"{address}/publish", json={})
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


@pytest.fixture
async def cases(founder: Any, business: dict[str, Any]) -> dict[str, Any]:
    await _edit(founder, m(business, "/edit"), lambda _: CASES)
    assert (await _publish(founder, m(business, "/edit")))["published"] == 1
    return business


async def _client(services: Services, business: dict[str, Any], name: str = "Anita Rao") -> uuid.UUID:
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        c = Contact(
            business_id=uuid.UUID(business["id"]),
            name=name,
            email=f"{uuid.uuid4().hex[:8]}@client.example",
            stage="customer",
        )
        s.add(c)
        await s.flush()
        return c.id


async def _add(who: Any, business: dict[str, Any], name: str = "Rao v. Harbour", **more: Any) -> dict[str, Any]:
    res = await who.post(m(business, "/things/own_case"), json={"name": name, **more})
    assert res.status_code == 201, res.text
    out: dict[str, Any] = res.json()
    return out


@pytest.fixture
async def another_client(app: Any) -> Any:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _join(services: Services, client: Any, business: dict[str, Any], role: str, areas: list[str] | None) -> Any:
    person = await sign_up(client)
    async with services.db.session() as s:
        s.add(
            Membership(
                user_id=uuid.UUID(person.user["id"]), business_id=uuid.UUID(business["id"]), role=role, areas=areas
            )
        )
    return person


# ---------------------------------------------------------------- the document


def test_names_for_programs_follow_the_words_until_published_and_then_stay() -> None:
    first = shape.settle(shape.read({"kinds": [{"title": "Court case", "details": [{"title": "Case number"}]}]}), None)
    k = first.kinds[0]
    assert (k.key, k.many, k.details[0].key) == ("own_court_case", "Court cases", "caseNumber")
    assert shape.type_name(k.key) == "CourtCase"
    k.title, k.details[0].title = "Matter", "Reference"
    again = shape.settle(first, None)
    assert (again.kinds[0].key, again.kinds[0].details[0].key) == ("own_matter", "reference")
    live = again
    again.kinds[0].title = "File"
    assert shape.settle(again, live).kinds[0].key == "own_matter"
    # A name a built-in thing has already is told apart for programs
    assert shape.type_name("own_client") == "OwnClient" and shape.type_name("own_map") == "OwnMap"


def test_what_is_left_out_is_hidden_and_never_dropped() -> None:
    live = shape.settle(shape.read(CASES), None)
    after = shape.settle(Shape(), live)
    assert [k.hidden for k in after.kinds] == [True] and after.links[0].hidden
    assert after.extras[0].details[0].hidden
    fewer = live.model_copy(deep=True)
    state = fewer.kinds[0].details[0]
    state.choices = [c for c in state.choices if c.key != "waiting"]
    fewer.kinds[0].actions = []
    kept = shape.settle(fewer, live)
    assert [(c.key, c.hidden) for c in kept.kinds[0].details[0].choices][-1] == ("waiting", True)
    assert all(a.hidden for a in kept.kinds[0].actions)


@pytest.mark.parametrize(
    ("raw", "said"),
    [
        ({"kinds": [{"title": "Case"}, {"title": "case"}]}, "two kinds called"),
        ({"kinds": [{"title": ""}]}, "needs a name"),
        ({"kinds": [{"title": "Case", "details": [{"title": "State", "type": "choice"}]}]}, "at least two"),
        ({"kinds": [{"title": "Case", "details": [{"title": "A"}, {"title": "a"}]}]}, "two details called"),
        ({"kinds": [{"title": "Case", "actions": [{"title": "Do"}]}]}, "do anything"),
        ({"kinds": [{"title": "Case", "department": "kitchen"}]}, "department"),
        ({"extras": [{"kind": "payslip_of_nobody", "details": [{"title": "A"}]}]}, "can't be added"),
        ({"kinds": [{"title": "Case", "run": "code"}]}, "could not be read"),
    ],
)
def test_a_map_that_is_not_whole_is_refused_in_words(raw: dict[str, Any], said: str) -> None:
    with pytest.raises(ValidationFailed) as e:
        shape.settle(shape.read(raw), None)
    assert said in e.value.detail


def test_an_action_on_something_private_has_to_be_as_private() -> None:
    raw = shape.read(CASES)
    raw.kinds[0].actions[1].sets[0] = shape.Set_(detail="worth", how="ask")
    with pytest.raises(ValidationFailed, match="owner and admins only"):
        shape.settle(raw, None)


def test_an_own_action_can_only_set_details_and_add_a_linked_thing() -> None:
    """Nothing in the document can name an action of the product, so none can move money, publish or write to people."""
    assert set(shape.Action.model_fields) - set(shape.Part.model_fields) == {
        "what",
        "who",
        "yes",
        "when",
        "sets",
        "adds",
    }
    assert set(shape.Set_.model_fields) == {"detail", "how", "value"}


@pytest.mark.parametrize("piece", starters.PIECES)
def test_every_ready_made_piece_is_whole(piece: str) -> None:
    made = shape.settle(starters.add(Shape(), piece), None)
    assert made.kinds and all(k.details for k in made.kinds)
    assert [k.key for k in made.kinds] == [k["key"] for k in starters.PIECES[piece]["kinds"]]
    with pytest.raises(ValidationFailed, match="on the map already"):
        starters.add(made, piece)
    both = made
    for other in starters.PIECES:
        if other != piece:
            both = shape.settle(starters.add(both, other), None)
    assert len({k.key for k in both.kinds}) == sum(len(p["kinds"]) for p in starters.PIECES.values())


def test_values_are_checked_and_kept_in_one_spelling() -> None:
    d = lambda t, **k: Detail(title="It", type=t, **k)  # noqa: E731
    assert clean(d("date"), "2027-01-31") == "2027-01-31"
    assert clean(d("datetime"), "2027-01-31T09:00:00+05:30") == "2027-01-31T03:30:00Z"
    assert clean(d("number"), "1,250.50") == 1250.5 and clean(d("number"), 3.0) == 3
    assert clean(d("money"), {"minor": 25000, "currency": "inr"}) == {"minor": 25000, "currency": "INR"}
    assert clean(d("email"), " Me@Firm.example ") == "me@firm.example"
    assert clean(d("yes_no"), False) is False and clean(d("text"), "  ") is None
    for kind, bad in (
        ("date", "2027-02-31"), ("number", "many"), ("number", "NaN"), ("money", 250), ("email", "me"),
        ("link", "javascript:x"), ("yes_no", "yes"), ("text", 5), ("phone", "call me"), ("member", "Ada"),
        ("datetime", "soon"),
    ):  # fmt: skip
        with pytest.raises(ValidationFailed, match="It"):
            clean(d(kind), bad)


def test_a_type_changes_only_where_nothing_is_lost() -> None:
    d = lambda t, **k: Detail(title="It", type=t, **k)  # noqa: E731
    assert turned(d("text"), d("number"), "12") == 12
    assert turned(d("number"), d("text"), 12) == "12"
    assert turned(d("date"), d("datetime"), "2027-01-31") == "2027-01-31T00:00:00Z"
    said = d("choice", choices=[{"key": "yes", "title": "Yes"}, {"key": "no", "title": "No"}])
    assert turned(d("text"), said, "yes") == "yes" and turned(said, d("text"), "no") == "No"
    for old, new, value in ((d("text"), d("number"), "a dozen"), (d("datetime"), d("date"), "2027-01-31T03:30:00Z")):
        with pytest.raises(Wrong):
            turned(old, new, value)


# ---------------------------------------------------------------- using it


async def test_a_new_kind_is_there_the_next_minute(services: Services, founder: Any, cases: dict[str, Any]) -> None:
    anita = await _client(services, cases)
    seen = (await founder.get(m(cases))).json()
    assert [k["title"] for k in seen["kinds"]] == ["Case"] and seen["kinds"][0]["stands"] == "state"
    assert seen["on"] == ["client"] and seen["may_edit_map"]

    found = (await founder.get(m(cases, "/find?kind=client&q=anita"))).json()["items"]
    assert found == [{"id": str(anita), "name": "Anita Rao"}]
    made = await _add(
        founder,
        cases,
        values={"state": "open", "caseNumber": "C-1", "worth": {"minor": 500000, "currency": "INR"}},
        links={"case_client": str(anita)},
    )
    assert made["links"]["out"][0]["items"] == [{"id": str(anita), "name": "Anita Rao"}]
    assert {a["key"] for a in made["actions"]} == {"closeTheCase", "putOnHold"}

    on = (await founder.get(m(cases, f"/on/client/{anita}"))).json()
    assert [i["name"] for i in on["linked"][0]["items"]] == ["Rao v. Harbour"] and on["linked"][0]["title"] == "Cases"
    # The same person, opened as a person and not as a client
    assert (await founder.get(m(cases, f"/on/person/{anita}"))).json()["linked"][0]["items"]

    board = (await founder.get(m(cases, "/things/own_case/board"))).json()
    assert [(c["title"], c["count"]) for c in board["columns"]] == [("Open", 1), ("Waiting", 0), ("Closed", 0)]
    res = await founder.patch(m(cases, f"/thing/{made['id']}"), json={"values": {"state": "waiting"}})
    assert res.json()["values"]["state"] == "waiting" and res.json()["values"]["caseNumber"] == "C-1"
    listed = (await founder.get(m(cases, "/things/own_case?q=c-1&stands=waiting"))).json()
    assert listed["total"] == 1
    assert (await founder.get(m(cases, "/search?q=harbour"))).json()["items"][0]["one"] == "Case"


async def test_what_does_not_fit_is_refused_and_says_which(founder: Any, cases: dict[str, Any]) -> None:
    await _add(founder, cases, values={"caseNumber": "C-1"})
    for body, said in (
        ({"name": "Two", "values": {"caseNumber": "C-1"}}, "different for each"),
        ({"name": "Two", "values": {"state": "lost"}}, "one of: Open, Waiting, Closed"),
        ({"name": "Two", "values": {"nothing": 1}}, "no detail called"),
        ({"name": " "}, "Case name"),
        ({"name": "Two", "links": {"case_client": str(uuid.uuid4())}}, "isn't there"),
    ):
        res = await founder.post(m(cases, "/things/own_case"), json=body)
        assert res.status_code == 422 and said in res.text, res.text
    assert (await founder.get(m(cases, "/things/own_case"))).json()["total"] == 1


async def test_own_details_on_a_built_in_thing(services: Services, founder: Any, cases: dict[str, Any]) -> None:
    anita = await _client(services, cases)
    res = await founder.put(m(cases, f"/on/client/{anita}"), json={"values": {"fileNumber": "F-7"}})
    assert res.status_code == 200 and res.json()["details"][0]["values"] == {"fileNumber": "F-7"}
    res = await founder.put(m(cases, f"/on/client/{uuid.uuid4()}"), json={"values": {"fileNumber": "F-7"}})
    assert res.status_code == 404
    res = await founder.put(m(cases, f"/on/deal/{anita}"), json={"values": {"fileNumber": "F-7"}})
    assert res.status_code == 404


async def test_taken_away_can_be_put_back_for_thirty_days(
    services: Services, founder: Any, cases: dict[str, Any]
) -> None:
    made = await _add(founder, cases, values={"caseNumber": "C-1"})
    assert (await founder.delete(m(cases, f"/thing/{made['id']}"))).status_code == 204
    assert (await founder.get(m(cases, f"/thing/{made['id']}"))).status_code == 404
    assert [g["name"] for g in (await founder.get(m(cases, "/things/own_case/gone"))).json()["items"]] == [made["name"]]
    assert (await founder.post(m(cases, f"/thing/{made['id']}/restore"))).json()["values"] == {"caseNumber": "C-1"}
    await founder.delete(m(cases, f"/thing/{made['id']}"))
    async with services.db.tenant(uuid.UUID(cases["id"])) as s:
        rule = next(r for r in retention.RULES if r.table == "map_records")
        await s.execute(text(rule.sql()))
        assert await s.scalar(select(func.count()).select_from(MapRecord)) == 1
        await s.execute(update(MapRecord).values(removed_at=func.now() - text("interval '31 days'")))
        await s.execute(text(rule.sql()))
        assert await s.scalar(select(func.count()).select_from(MapRecord)) == 0


# ---------------------------------------------------------------- own actions


async def test_an_action_that_needs_no_yes_is_done_at_once(founder: Any, cases: dict[str, Any]) -> None:
    made = await _add(founder, cases, values={"state": "open"})
    done = await founder.post(m(cases, f"/thing/{made['id']}/actions/putOnHold"), json={})
    assert done.json()["status"] == "done"
    assert (await founder.get(m(cases, f"/thing/{made['id']}"))).json()["values"]["state"] == "waiting"


async def test_an_action_that_needs_a_yes_waits_for_one(
    services: Services, founder: Any, cases: dict[str, Any]
) -> None:
    made = await _add(founder, cases, values={"state": "open", "court": "Mumbai"})
    at = m(cases, f"/thing/{made['id']}/actions/closeTheCase")
    assert (await founder.post(at, json={})).status_code == 422  # it asks for the court
    asked = (await founder.post(at, json={"values": {"court": "Pune"}})).json()
    assert asked["status"] == "waiting"
    now = (await founder.get(m(cases, f"/thing/{made['id']}"))).json()
    assert now["values"]["state"] == "open" and now["waiting"] == [asked["decision_id"]]
    assert "closeTheCase" not in [a["key"] for a in now["actions"]]  # asked once is enough
    assert (await founder.post(at, json={"values": {"court": "Pune"}})).status_code == 409
    card = (await founder.get(f"/api/v1/b/{cases['id']}/decisions/{asked['decision_id']}")).json()
    assert card["title"] == "Close the case: Rao v. Harbour" and "Court: Pune (now Mumbai)" in card["summary"]

    async def press(what: str) -> None:
        res = await founder.post(f"/api/v1/b/{cases['id']}/decisions/{asked['decision_id']}/{what}", json={})
        assert res.status_code in (200, 202), res.text
        await Worker(services).run_until_idle()

    await press("approve")
    after = (await founder.get(m(cases, f"/thing/{made['id']}"))).json()
    assert after["values"] == {"state": "closed", "court": "Pune"}
    assert [a["key"] for a in after["actions"]] == ["putOnHold"]  # it only starts from open or waiting
    await press("undo")
    assert (await founder.get(m(cases, f"/thing/{made['id']}"))).json()["values"] == {
        "state": "open",
        "court": "Mumbai",
    }


async def test_an_action_can_add_a_linked_thing(services: Services, founder: Any, business: dict[str, Any]) -> None:
    edit = m(business, "/edit")
    assert (await founder.post(f"{edit}/pieces/cases")).status_code == 200
    await _publish(founder, edit)
    anita = await _client(services, business)
    res = await founder.post(m(business, "/things/own_case"), json={"name": "Rao"})
    assert res.status_code == 422 and "“Client” has to be filled in" in res.text
    assert (await founder.get(m(business, "/things/own_case"))).json()["total"] == 0  # nothing half made
    case = (
        await founder.post(
            m(business, "/things/own_case"),
            json={"name": "Rao", "values": {"state": "open"}, "links": {"case_client": str(anita)}},
        )
    ).json()
    done = await founder.post(
        m(business, f"/thing/{case['id']}/actions/addAHearing"),
        json={"new": {"name": "First hearing", "values": {"when": "2027-02-01T10:00:00Z"}}},
    )
    assert done.status_code == 200, done.text
    after = (await founder.get(m(business, f"/thing/{case['id']}"))).json()
    assert [i["name"] for i in after["links"]["in"][0]["items"]] == ["First hearing"]


# ---------------------------------------------------------------- changing the map


async def test_before_publishing_it_says_what_will_change_and_for_how_many(founder: Any, cases: dict[str, Any]) -> None:
    edit = m(cases, "/edit")
    for n in range(3):
        await _add(founder, cases, f"Case {n}", values={"state": "waiting", "court": f"Court {n}"})

    def change(s: dict[str, Any]) -> dict[str, Any]:
        case = s["kinds"][0]
        case["details"] = [d for d in case["details"] if d["key"] != "court"]
        state = next(d for d in case["details"] if d["key"] == "state")
        state["choices"] = [c for c in state["choices"] if c["key"] != "waiting"]
        case["actions"] = []
        case["title"] = "Matter"
        s["links"] = []
        return s

    await _edit(founder, edit, change)
    said = (await founder.get(f"{edit}/changes")).json()
    told = " ".join(c["text"] for c in said["changes"])
    assert "“Case” is now called “Matter”" in told
    assert "3 records stay at it" in told and "3 records have it filled in; that is kept" in told
    assert "The link between “Matter” and “Customer” is taken out." in told
    assert said["can_publish"] and not said["asks_owner"]
    await _publish(founder, edit)
    now = (await founder.get(m(cases))).json()["kinds"][0]
    assert now["key"] == "own_case" and "court" not in [d["key"] for d in now["details"]]
    # Nothing was lost: one version back and it is all there again
    assert (await founder.post(f"{edit}/versions/1/back")).status_code == 200
    rows = (await founder.get(m(cases, "/things/own_case"))).json()["items"]
    assert sorted(r["values"]["court"] for r in rows) == ["Court 0", "Court 1", "Court 2"]
    past = (await founder.get(f"{edit}/versions")).json()["items"]
    assert [(v["number"], v["back_to"]) for v in past] == [(3, 1), (2, None), (1, None)]


async def test_a_type_that_does_not_fit_every_record_is_refused_with_how_many(
    founder: Any, cases: dict[str, Any]
) -> None:
    edit = m(cases, "/edit")
    await _add(founder, cases, "One", values={"court": "12"})
    odd = await _add(founder, cases, "Two", values={"court": "Mumbai"})

    def change(s: dict[str, Any]) -> dict[str, Any]:
        next(d for d in s["kinds"][0]["details"] if d["key"] == "court")["type"] = "number"
        return s

    await _edit(founder, edit, change)
    res = await founder.post(f"{edit}/publish", json={})
    assert res.status_code == 422 and "1 of 2 values don't fit" in res.text
    await founder.patch(m(cases, f"/thing/{odd['id']}"), json={"values": {"court": "14"}})
    await _publish(founder, edit)
    rows = (await founder.get(m(cases, "/things/own_case"))).json()["items"]
    assert sorted(r["values"]["court"] for r in rows) == [12, 14]


async def test_two_people_at_once_do_not_write_over_each_other(founder: Any, cases: dict[str, Any]) -> None:
    edit = m(cases, "/edit")
    now = (await founder.get(edit)).json()
    first = await founder.put(edit, json={"shape": now["shape"], "rev": now["rev"]})
    assert first.status_code == 200
    second = await founder.put(edit, json={"shape": now["shape"], "rev": now["rev"]})
    assert second.status_code == 409 and "Somebody else" in second.text
    assert (await founder.delete(edit)).json()["draft"] is None


# ---------------------------------------------------------------- our people


async def test_our_people_change_the_map_and_the_owner_is_told_and_can_go_back(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    stranger = await _operator(app, services, staff, "Dev")
    await _assign(staff, business, asha)
    assert (await stranger.get(desk(business))).status_code == 404
    assert (await founder.get(desk(business))).status_code == 404

    assert (await asha.post(desk(business, "/pieces/cases"))).status_code == 200
    assert (await _publish(asha, desk(business)))["published"] == 1
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        note = await s.scalar(select(Notification).where(Notification.kind == "spine.map.published"))
        assert note is not None and note.title == "Asha from Project X changed your map"
        assert "“Case” is added" in note.body and note.user_id == uuid.UUID(founder.user["id"])
    past = (await founder.get(m(business, "/edit/versions"))).json()["items"]
    assert past[0]["side"] == "projectx" and past[0]["by"] == "Asha"

    # They see how many there are, never what they are
    anita = await _client(services, business)
    await founder.post(
        m(business, "/things/own_case"), json={"name": "Rao v. Harbour", "links": {"case_client": str(anita)}}
    )
    editing = await asha.get(desk(business))
    assert editing.json()["records"]["own_case"] == 1 and "Harbour" not in editing.text
    for address in ("/things/own_case", "", f"/on/client/{anita}", "/search?q=rao"):
        assert (await asha.get(m(business, address))).status_code == 404

    # One press, and it is as it was before
    back = await founder.post(m(business, "/edit/versions/0/back"))
    assert back.json()["published"] == 2
    assert (await founder.get(m(business))).json()["kinds"] == []


async def test_taking_away_what_holds_records_asks_the_owner_when_ours_do_it(
    services: Services, app: Any, founder: Any, cases: dict[str, Any]
) -> None:
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    await _assign(staff, cases, asha)
    await _add(founder, cases)
    empty = lambda s: {**s, "kinds": [], "links": []}  # noqa: E731
    await _edit(asha, desk(cases), empty)
    said = (await asha.get(desk(cases, "/changes"))).json()
    assert said["asks_owner"] and "Its one record is kept out of sight" in " ".join(c["text"] for c in said["changes"])
    asked = await _publish(asha, desk(cases))
    assert asked["published"] is None and asked["asked"]
    assert [k["title"] for k in (await founder.get(m(cases))).json()["kinds"]] == ["Case"]

    # None of ours can answer it: not from the queue, and not because a rule sends everything to us
    card = f"/api/v1/b/{cases['id']}/decisions/{asked['asked']}"
    items = (await founder.get(f"/api/v1/b/{cases['id']}/help")).json()["items"]
    item = next(i for i in items if i["decision_id"] == asked["asked"])
    sent = await founder.post(f"/api/v1/b/{cases['id']}/help/{item['id']}/send", json={"to": "projectx"})
    assert sent.status_code == 409, sent.text

    # Changing the draft takes the question back
    await _edit(asha, desk(cases), empty)
    assert (await founder.get(card)).json()["status"] in ("cancelled", "canceled", "expired")
    asked = await _publish(asha, desk(cases))
    assert (await asha.get(desk(cases))).json()["draft"]["asked"]["state"] == "waiting"
    res = await founder.post(f"/api/v1/b/{cases['id']}/decisions/{asked['asked']}/approve", json={})
    assert res.status_code == 200, res.text
    await Worker(services).run_until_idle()
    assert (await founder.get(m(cases))).json()["kinds"] == []
    undone = await founder.post(f"/api/v1/b/{cases['id']}/decisions/{asked['asked']}/undo", json={})
    assert undone.status_code in (200, 202), undone.text
    await Worker(services).run_until_idle()
    assert (await founder.get(m(cases))).json()["kinds"][0]["count"] == 1


async def test_ours_cannot_open_something_by_bringing_it_back(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    """Taken out while private, and back for the whole team: in one step that would be two changes said as one."""
    secret = shape.read(CASES)
    secret.kinds[0].private = True
    await _edit(founder, m(business, "/edit"), lambda _: secret.model_dump(mode="json"))
    await _publish(founder, m(business, "/edit"))
    await _add(founder, business)
    await _edit(founder, m(business, "/edit"), lambda s: {**s, "kinds": [], "links": []})
    await _publish(founder, m(business, "/edit"))
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    await _assign(staff, business, asha)

    def back(s: dict[str, Any]) -> dict[str, Any]:
        s["kinds"][0] |= {"hidden": False, "private": False}
        return s

    await _edit(asha, desk(business), back)
    said = (await asha.get(desk(business, "/changes"))).json()
    told = [c["text"] for c in said["changes"] if c["needs_owner"]]
    assert said["asks_owner"] and len(told) == 2 and "can be seen by the whole team" in " ".join(told)
    assert (await _publish(asha, desk(business)))["published"] is None


# ---------------------------------------------------------------- who sees what


async def test_a_limited_member_sees_only_their_departments_things(
    services: Services, founder: Any, cases: dict[str, Any], another_client: Any
) -> None:
    anita = await _client(services, cases)
    made = await _add(
        founder, cases, values={"worth": {"minor": 1, "currency": "INR"}}, links={"case_client": str(anita)}
    )
    person = await _join(services, another_client, cases, "editor", ["finance"])
    member = {"user": uuid.UUID(person.user["id"]), "business": uuid.UUID(cases["id"])}
    seen = (await person.get(m(cases))).json()
    assert seen["kinds"] == [] and seen["on"] == [] and not seen["may_edit_map"]
    for address in ("/things/own_case", f"/thing/{made['id']}", "/things/own_case/board", "/find?kind=own_case"):
        assert (await person.get(m(cases, address))).status_code == 404, address
    assert (await person.get(m(cases, "/search?q=harbour"))).json()["items"] == []
    assert (await person.patch(m(cases, f"/thing/{made['id']}"), json={"name": "x"})).status_code == 404

    async def become(**fields: Any) -> None:
        async with services.db.session() as s:
            await s.execute(
                update(Membership)
                .where(Membership.user_id == member["user"], Membership.business_id == member["business"])
                .values(**fields)
            )

    # Let into work: the case is there, its link to a client (marketing and sales) isn't, nor what is for admins only
    await become(areas=["ops"])
    seen = (await person.get(m(cases, f"/thing/{made['id']}"))).json()
    assert seen["name"] == "Rao v. Harbour" and seen["links"]["out"] == [] and "worth" not in seen["values"]
    assert "worth" not in [d["key"] for d in (await person.get(m(cases))).json()["kinds"][0]["details"]]
    res = await person.patch(m(cases, f"/thing/{made['id']}"), json={"values": {"worth": None}})
    assert res.status_code == 422 and "no detail called" in res.text
    # An ordinary member of the whole business: everything but the private detail, and not the editor
    await become(areas=None)
    seen = (await person.get(m(cases, f"/thing/{made['id']}"))).json()
    assert seen["links"]["out"][0]["items"] and "worth" not in seen["values"]
    assert (await person.get(m(cases, "/edit"))).status_code == 403
    # An admin of one department doesn't draw everybody's map
    await become(role="admin", areas=["ops"])
    assert (await person.get(m(cases, "/edit"))).status_code == 403
    await become(role="viewer", areas=None)
    assert (await person.post(m(cases, "/things/own_case"), json={"name": "x"})).status_code == 403


async def test_a_card_about_something_private_is_for_admins_and_does_not_name_it(
    services: Services, founder: Any, business: dict[str, Any], another_client: Any
) -> None:
    secret = shape.read(CASES)
    secret.kinds[0].private = True
    await _edit(founder, m(business, "/edit"), lambda _: secret.model_dump(mode="json"))
    await _publish(founder, m(business, "/edit"))
    made = await _add(founder, business, values={"state": "open"})
    at = m(business, f"/thing/{made['id']}/actions/closeTheCase")
    asked = (await founder.post(at, json={"values": {"court": "Pune"}})).json()
    person = await _join(services, another_client, business, "editor", None)
    assert (await person.get(f"/api/v1/b/{business['id']}/decisions/{asked['decision_id']}")).status_code == 404
    listed = await person.get(f"/api/v1/b/{business['id']}/help")
    assert listed.status_code == 200 and asked["decision_id"] not in listed.text
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        for title, body in (await s.execute(select(Notification.title, Notification.body))).tuples():
            assert "Harbour" not in title + body and "Pune" not in title + body


async def test_one_business_never_sees_anothers(founder: Any, cases: dict[str, Any], app: Any) -> None:
    from tests.test_blueprint_gaps import other_user

    made = await _add(founder, cases)
    other = await other_user(app)
    theirs = (await other.post("/api/v1/businesses", json={"name": "Else", "business_model": "media"})).json()
    assert (await other.get(m(theirs))).json()["kinds"] == []
    assert (await other.get(m(theirs, f"/thing/{made['id']}"))).status_code == 404
    assert (await other.get(m(cases))).status_code == 404


async def test_the_record_of_everything_holds_no_names_or_values(
    services: Services, founder: Any, cases: dict[str, Any]
) -> None:
    made = await _add(founder, cases, values={"court": "Mumbai"})
    await founder.delete(m(cases, f"/thing/{made['id']}"))
    async with services.db.tenant(uuid.UUID(cases["id"])) as s:
        rows = (
            await s.scalars(
                select(LedgerEvent).where(LedgerEvent.type.startswith("spine.map.")).order_by(LedgerEvent.seq)
            )
        ).all()
        assert [r.data for r in rows if r.type == "spine.map.record"] == [
            {"kind": "own_case", "act": "added"},
            {"kind": "own_case", "act": "removed"},
        ]
        assert "Harbour" not in str([r.data for r in rows]) and "Mumbai" not in str([r.data for r in rows])


async def test_a_person_who_asks_gets_their_own_records_and_is_forgotten_in_them(
    services: Services, founder: Any, cases: dict[str, Any]
) -> None:
    bid, anita = uuid.UUID(cases["id"]), await _client(services, cases)
    made = await _add(
        founder,
        cases,
        values={"state": "open", "phone": "+91 98765 43210", "court": "Mumbai"},
        links={"case_client": str(anita)},
    )
    await founder.put(m(cases, f"/on/client/{anita}"), json={"values": {"fileNumber": "F-7"}})
    async with services.db.tenant(bid) as s:
        person = await s.get(Contact, anita)
        assert person is not None
        given = str((await export_contact(s, person))["own_records"])
        assert "Rao v. Harbour" in given and "+91 98765 43210" in given and "F-7" in given
        await erase_contact(s, person, actor=Actor.system("test"))
    async with services.db.tenant(bid) as s:
        r = await s.get(MapRecord, uuid.UUID(made["id"]))
        assert r is not None and r.values == {"state": "open", "court": "Mumbai"}  # the work stays, the person goes
        assert await s.scalar(select(func.count()).select_from(MapExtra)) == 0
        assert await s.scalar(select(func.count()).select_from(MapLink)) == 1


async def test_a_business_that_keeps_very_much_is_told_plainly(
    monkeypatch: pytest.MonkeyPatch, founder: Any, cases: dict[str, Any]
) -> None:
    monkeypatch.setattr("projectx.spine.map.records.MOST_RECORDS", 1)
    await _add(founder, cases)
    res = await founder.post(m(cases, "/things/own_case"), json={"name": "Two"})
    assert res.status_code >= 400 and "which is the most" in res.text


async def test_the_assistant_and_the_kinds_page_know_the_own_things(founder: Any, cases: dict[str, Any]) -> None:
    made = await _add(founder, cases)
    said = await founder.post(f"/api/v1/b/{cases['id']}/assistant/messages", json={"text": "find harbour"})
    assert said.status_code == 200, said.text
    found = said.json()["results"][0]["items"]
    assert found[0]["own_id"] == made["id"] and found[0]["app"] == "Case"
    kinds = (await founder.get(f"/api/v1/b/{cases['id']}/twin/kinds")).json()["items"]
    assert [(k["many"], k["count"]) for k in kinds if k.get("own")] == [("Cases", 1)]
    assert (await founder.get(f"/api/v1/b/{cases['id']}/twin/words")).json()["kinds"]["own_case"] == "Case"


async def test_what_is_only_for_admins_never_reaches_the_assistant(founder: Any, business: dict[str, Any]) -> None:
    secret = shape.read(CASES)
    secret.kinds[0].private = True
    await _edit(founder, m(business, "/edit"), lambda _: secret.model_dump(mode="json"))
    await _publish(founder, m(business, "/edit"))
    await _add(founder, business)
    assert (await founder.get(m(business, "/search?q=harbour"))).json()["items"]
    said = await founder.post(f"/api/v1/b/{business['id']}/assistant/messages", json={"text": "find harbour"})
    assert "Rao v. Harbour" not in said.text
