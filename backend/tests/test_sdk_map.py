"""The business's own part of the map, for programs: its own things are types like any other, for this business and
this person only."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.ontology import schema
from projectx.spine.twin.models import Contact
from tests.conftest import new_business
from tests.test_map import _join, _publish, m
from tests.test_sdk import Program, another, eq, every, follow, only  # noqa: F401


async def _shape(founder: Any, business: dict[str, Any]) -> None:
    edit = m(business, "/edit")
    now = (await founder.post(f"{edit}/pieces/cases")).json()
    s = now["shape"]
    case = s["kinds"][0]
    case["details"] += [
        {"title": "Fee", "type": "money", "private": True},
        {"title": "Hours", "type": "number"},
        {"title": "Urgent", "type": "yes_no"},
    ]
    s["links"][0]["required"] = False
    s["links"].append({"title": "Others on it", "back": "Also on", "of": "own_case", "to": "client", "many": True})
    s["extras"] = [{"kind": "client", "details": [{"title": "File number"}, {"title": "Hours left", "type": "number"}]}]
    res = await founder.put(edit, json={"shape": s, "rev": now["rev"]})
    assert res.status_code == 200, res.text
    await _publish(founder, edit)


@pytest.fixture
async def firm(founder: Any, business: dict[str, Any]) -> dict[str, Any]:
    await _shape(founder, business)
    return business


async def _clients(services: Services, business: dict[str, Any], *names: str) -> list[str]:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        made = [
            Contact(business_id=bid, name=n, email=f"{uuid.uuid4().hex[:8]}@example.com", stage="customer")
            for n in names
        ]
        s.add_all(made)
        await s.flush()
        return [str(c.id) for c in made]


async def _do(who: Program, action: str, **parameters: Any) -> dict[str, Any]:
    out = await who.post(f"/actions/{action}/apply", {"parameters": parameters, "options": {"returnEdits": "ALL"}})
    assert out.status_code == 200, out.text
    found: dict[str, Any] = out.json()
    return found


async def test_the_types_of_one_business_are_not_in_anothers(founder: Any, firm: dict[str, Any]) -> None:
    here, there = Program(founder, firm), Program(founder, await new_business(founder))
    assert {"Case", "Hearing"} <= await here.types()
    assert not {"Case", "Hearing"} & await there.types()
    assert await there.refused("/objectSets/loadObjects", {"objectSet": every("Case")}) == (404, "ObjectTypeNotFound")
    assert "Case" not in schema.all_types()
    client = (await here.get("/objectTypes/Client/fullMetadata")).json()
    assert client["objectType"]["properties"]["fileNumber"]["dataType"] == {"type": "string"}
    assert {"cases", "alsoOn"} <= {x["apiName"] for x in client["linkTypes"]}
    client = (await there.get("/objectTypes/Client/fullMetadata")).json()
    assert "fileNumber" not in client["objectType"]["properties"]


async def test_a_program_adds_changes_finds_and_follows(services: Services, founder: Any, firm: dict[str, Any]) -> None:
    who = Program(founder, firm)
    anita, bo = await _clients(services, firm, "Anita", "Bo")
    first = await _do(
        who, "createCase", name="Rao v. Harbour", state="open", caseNumber="C-1", client=anita, hours=12.5,
        urgent=True, openedOn="2026-12-01", feeMinor=250000, feeCurrency="INR", othersOnIt=[bo],
    )  # fmt: skip
    assert first["returnValue"]["status"] == "done"
    key = first["returnValue"]["objectId"]
    assert first["edits"]["edits"] == [{"type": "addObject", "objectType": "Case", "primaryKey": key}]
    for n in range(2, 6):
        await _do(who, "createCase", name=f"Case {n}", state="waiting", caseNumber=f"C-{n}", client=bo, hours=n)

    one = (await who.get(f"/objects/Case/{key}")).json()
    assert one["__title"] == "Rao v. Harbour" and one["feeMinor"] == "250000" and one["hours"] == 12.5
    assert one["openedOn"] == "2026-12-01" and one["urgent"] is True

    async def names(tree: Any, **more: Any) -> list[str]:
        return [o["name"] for o in (await who.load(tree, **more))["data"]]

    assert await names(only("Case", eq("state", "open"))) == ["Rao v. Harbour"]
    assert await names(only("Case", {"type": "gte", "field": "hours", "value": 5})) == ["Case 5", "Rao v. Harbour"]
    assert await names(only("Case", {"type": "lt", "field": "openedOn", "value": "2027-01-01"})) == ["Rao v. Harbour"]
    assert len(await names(only("Case", {"type": "isNull", "field": "openedOn", "value": True}))) == 4
    down = {"fields": [{"field": "hours", "direction": "desc"}]}
    assert (await names(every("Case"), orderBy=down))[0] == "Rao v. Harbour"
    page = await who.load(every("Case"), orderBy=down, pageSize=2)
    rest = await who.load(every("Case"), orderBy=down, pageSize=9, pageToken=page["nextPageToken"])
    assert [o["hours"] for o in [*page["data"], *rest["data"]]] == [12.5, 5, 4, 3, 2]

    # Both ways along an own link, and on from there to what is built in
    assert await names(follow(only("Client", eq("id", anita)), "cases")) == ["Rao v. Harbour"]
    assert await names(follow(only("Case", eq("state", "open")), "client")) == ["Anita"]
    assert await names(follow(only("Case", eq("state", "open")), "othersOnIt")) == ["Bo"]
    assert await names(follow(only("Client", eq("name", "Bo")), "alsoOn")) == ["Rao v. Harbour"]
    linked = await who.get(f"/objects/Client/{bo}/links/cases")
    assert linked.json()["totalCount"] == "4"

    sums = await who.post(
        "/objectSets/aggregate",
        {
            "objectSet": every("Case"),
            "aggregation": [{"type": "count"}, {"type": "sum", "field": "hours"}],
            "groupBy": [{"type": "exact", "field": "state"}],
        },
    )
    told = {g["group"]["state"]: [x["value"] for x in g["metrics"]] for g in sums.json()["data"]}
    assert told == {"open": [1, 12.5], "waiting": [4, 14]}

    changed = await _do(who, "changeCase", **{"case": key, "hours": 13, "urgent": None})
    assert changed["returnValue"]["status"] == "done"
    one = (await who.get(f"/objects/Case/{key}")).json()
    assert one["hours"] == 13 and "urgent" not in one and one["caseNumber"] == "C-1"
    again = await _do(who, "createCase", name="Twice", caseNumber="C-1", client=anita)
    assert again["validation"]["result"] == "INVALID" and "different for each" in str(again)
    await _do(who, "removeCase", **{"case": key})
    assert (await who.get(f"/objects/Case/{key}")).status_code == 404


async def test_an_own_action_waits_for_a_yes_for_a_program_too(
    services: Services, founder: Any, firm: dict[str, Any]
) -> None:
    who = Program(founder, firm)
    (anita,) = await _clients(services, firm, "Anita")
    key = (await _do(who, "createCase", name="Rao", state="open", client=anita))["returnValue"]["objectId"]
    could = await who.post(
        "/actions/caseCloseTheCase/apply",
        {"parameters": {"case": key, "howItEnded": "Settled"}, "options": {"mode": "VALIDATE_ONLY"}},
    )
    assert could.json()["validation"]["result"] == "VALID"
    asked = await _do(who, "caseCloseTheCase", **{"case": key, "howItEnded": "Settled"})
    assert asked["returnValue"]["status"] == "waiting"
    assert (await who.get(f"/objects/Case/{key}")).json()["state"] == "open"
    cards = await who.load(follow(only("Case", eq("id", key)), "decisions"))
    assert [c["id"] for c in cards["data"]] == [asked["returnValue"]["decisionId"]]
    await founder.post(f"/api/v1/b/{firm['id']}/decisions/{cards['data'][0]['id']}/approve", json={})
    await Worker(services).run_until_idle()
    assert (await who.get(f"/objects/Case/{key}")).json()["state"] == "closed"
    # One that adds something linked
    other = (await _do(who, "createCase", name="Two", state="open", client=anita))["returnValue"]["objectId"]
    done = await _do(
        who, "caseAddAHearing", **{"case": other, "newName": "First hearing", "newWhen": "2027-02-01T10:00:00Z"}
    )
    assert done["returnValue"]["status"] == "done", done
    hearing = (await who.load(follow(only("Case", eq("id", other)), "hearings")))["data"][0]
    assert hearing["when"] == "2027-02-01T10:00:00Z"


async def test_own_details_of_a_built_in_thing_can_be_read_filtered_and_sorted(
    services: Services, founder: Any, firm: dict[str, Any]
) -> None:
    who = Program(founder, firm)
    ids = await _clients(services, firm, "Anita", "Bo", "Cy")
    for n, i in enumerate(ids[:2]):
        res = await founder.put(m(firm, f"/on/client/{i}"), json={"values": {"fileNumber": f"F-{n}", "hoursLeft": n}})
        assert res.status_code == 200
    assert (await who.get(f"/objects/Client/{ids[1]}")).json()["fileNumber"] == "F-1"
    found = await who.load(only("Client", eq("fileNumber", "F-0")))
    assert [o["name"] for o in found["data"]] == ["Anita"] and found["data"][0]["hoursLeft"] == 0
    by = {"fields": [{"field": "hoursLeft", "direction": "desc"}]}
    page = await who.load(every("Client"), orderBy=by, pageSize=1)
    rest = await who.load(every("Client"), orderBy=by, pageToken=page["nextPageToken"])
    assert [o["name"] for o in [*page["data"], *rest["data"]]][:2] == ["Bo", "Anita"]
    total = await who.post(
        "/objectSets/aggregate",
        {"objectSet": every("Client"), "aggregation": [{"type": "sum", "field": "hoursLeft"}]},
    )
    assert total.json()["data"][0]["metrics"][0]["value"] == 1


async def test_a_program_sees_no_more_than_the_person_who_made_its_key(
    services: Services,
    founder: Any,
    firm: dict[str, Any],
    another: Any,  # noqa: F811
) -> None:
    who = Program(founder, firm)
    (anita,) = await _clients(services, firm, "Anita")
    key = (await _do(who, "createCase", name="Rao", client=anita, feeMinor=1, feeCurrency="INR"))["returnValue"][
        "objectId"
    ]
    made = (await founder.post(f"/api/v1/b/{firm['id']}/sdk-keys", json={"name": "k", "can": "read", "days": 7})).json()
    program = Program(founder.client, firm, made["key"])  # an admin's key still isn't an admin
    one = (await program.get(f"/objects/Case/{key}")).json()
    assert one["name"] == "Rao" and "feeMinor" not in one
    where = {"objectSet": only("Case", {"type": "gt", "field": "feeMinor", "value": 0})}
    assert (await program.refused("/objectSets/loadObjects", where))[1] == "PropertiesNotFound"
    assert (await program.refused("/actions/createCase/apply", {"parameters": {"name": "x"}}))[0] == 403

    money = Program(await _join(services, another, firm, "editor", ["finance"]), firm)
    assert not {"Case", "Hearing"} & await money.types()
    assert (await money.refused("/actions/createCase/apply", {"parameters": {"name": "x"}}))[1] == "ActionTypeNotFound"
