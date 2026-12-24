"""The village as a place: the founder's map (people look, deals still start from a shortlist) and the operations
desk (operators see their round, staff see everything, neither sees the work before claiming it)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from projectx.services import Services
from tests.conftest import new_business
from tests.test_blueprint_gaps import other_user
from tests.test_human_help import _operator
from tests.test_village import _member, _staff, v

TAG = uuid.uuid4().hex[:6]


async def test_a_founder_sees_listed_members_on_fixed_plots_and_never_what_is_private(
    services: Services, app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    staff = await _staff(app, services)
    logo = f"logo {TAG}"
    me, mine = await _member(app, services, staff, f"Me {TAG}", needs=[logo])
    _, one = await _member(app, services, staff, f"One {TAG}", sells=[logo])
    _, hidden = await _member(app, services, staff, f"Hidden {TAG}", sells=[logo], verify=False)
    shut_owner, shut = await _member(app, services, staff, f"Shut {TAG}", sells=[logo], hours=("03:00", "03:01"))
    await _member(app, services, staff, f"Third {TAG}", sells=[logo])

    seen = (await me.get(v(mine, "/map"))).json()
    by = {m["id"]: m for m in seen["members"]}
    assert by[mine["card_id"]]["you"] and not by[one["card_id"]]["you"]
    assert hidden["card_id"] not in by  # not checked yet: nobody sees it
    assert by[one["card_id"]]["open_now"] and not by[shut["card_id"]]["open_now"]
    assert all("registration_ref" not in m and "business_id" not in m for m in seen["members"])
    assert seen["you"]["registration_ref"]  # your own card, whole
    assert len({m["plot"] for m in seen["members"]}) == len(seen["members"])

    # A house leaving doesn't move anyone else's.
    assert (await shut_owner.post(v(shut, "/card/listing"), json={"status": "paused"})).status_code == 200
    after = {m["id"]: m for m in (await me.get(v(mine, "/map"))).json()["members"]}
    assert shut["card_id"] not in after and after[one["card_id"]]["plot"] == by[one["card_id"]]["plot"]

    # Seeing a house is not the same as being able to approach it: that takes a shortlist.
    s = (await me.post(v(mine, "/searches"), json={"mode": "buy", "need": "A logo", "tags": [logo]})).json()
    assert {o["member_id"] for o in s["options"]} >= {one["card_id"]}
    d = await me.post(v(mine, "/deals"), json={"search_id": s["id"], "member_id": one["card_id"], "title": "Our logo"})
    assert d.status_code == 201, d.text
    road = next(r for r in (await me.get(v(mine, "/map"))).json()["deals"] if r["id"] == d.json()["id"])
    assert road["member_id"] == one["card_id"] and road["status"] == "talking"

    monkeypatch.setattr(services.settings, "village_open_min_members", 10_000)
    shut_village = (await me.get(v(mine, "/map"))).json()
    assert shut_village["open"] is False and shut_village["opens_at"] == 10_000

    # Another business's map can't be read through mine.
    assert (await me.get(v(one, "/map"))).status_code in (403, 404)


async def test_the_desk_shows_an_operator_their_round_and_staff_the_whole_village(services: Services, app: Any) -> None:
    staff = await _staff(app, services)
    asha, ben = (
        await _operator(app, services, staff, f"Asha {TAG}"),
        await _operator(app, services, staff, f"Ben {TAG}"),
    )
    founder, client = await _member(app, services, staff, f"Client {TAG}", sells=["tea"])
    other = await new_business(await other_user(app, "Other"), name=f"Elsewhere {TAG}")
    for business, op in ((client, asha), (other, ben)):
        r = await staff.put(
            "/api/v1/bench/assignments", json={"business_id": business["id"], "operator_id": op.operator_id}
        )
        assert r.status_code == 200, r.text
    credit = await staff.post(
        f"/api/v1/bench/wallets/{client['id']}/adjust", json={"amount_minor": 500, "note": "test"}
    )
    assert credit.status_code == 200, credit.text
    secret = "Call Mr Private about his invoice"
    asked = await founder.post(f"/api/v1/b/{client['id']}/help", json={"title": secret, "to": "projectx"})
    assert asked.status_code == 201, asked.text

    # A founder has no desk; an operator does, and signing in says so.
    assert (await founder.get("/api/v1/village/desk")).status_code == 403
    assert (await founder.get("/api/v1/auth/me")).json()["user"]["desk"] is False
    assert (await asha.get("/api/v1/auth/me")).json()["user"]["desk"] is True

    res = await asha.get("/api/v1/village/desk")
    assert res.status_code == 200, res.text
    hers = res.json()
    houses = {h["business_id"]: h for h in hers["houses"]}
    assert houses[client["id"]]["waiting"] == 1 and houses[client["id"]]["role"] == "primary"
    assert other["id"] not in houses  # Ben's round, not hers
    assert secret not in res.text  # what the work is stays shut until she claims it
    assert "checks" not in hers and "team" not in hers and "disputes" not in hers

    item = next(q for q in hers["queue"] if q["business_id"] == client["id"])
    assert (await asha.post(f"/api/v1/bench/items/{client['id']}/{item['item_id']}/claim")).status_code == 200
    now = {h["business_id"]: h for h in (await asha.get("/api/v1/village/desk")).json()["houses"]}[client["id"]]
    assert now["waiting"] == 0 and now["in_hand"] == 1

    # Staff add someone to the desk by the email they signed up with, and choose what they specialise in.
    carla = await other_user(app, "Carla")
    nobody = await staff.put("/api/v1/bench/operators", json={"email": "nobody@nowhere.example", "display_name": "X"})
    assert nobody.status_code == 404 and "signed up" in nobody.json()["detail"]
    assert (await staff.put("/api/v1/bench/operators", json={"display_name": "X"})).status_code == 422
    added = await staff.put(
        "/api/v1/bench/operators",
        json={"email": carla.user["email"].upper(), "display_name": "Carla", "capacity": 4, "modules": ["gtm"]},
    )
    assert added.status_code == 200 and added.json()["specialist_for"] == ["gtm"], added.text
    listed = (await staff.get("/api/v1/bench/operators")).json()
    row = next(o for o in listed["operators"] if o["display_name"] == "Carla")
    assert row["email"] == carla.user["email"] and row["user_id"] == carla.user["id"] and row["capacity"] == 4
    assert {"gtm", "finance"} <= {d["key"] for d in listed["departments"]}
    assert (await carla.get("/api/v1/bench/operators")).status_code == 403  # the team list is for staff
    assert (await carla.get("/api/v1/bench/sops")).json()["departments"] == ["gtm"]

    _, waiting = await _member(app, services, staff, f"New {TAG}", sells=["tea"], verify=False)
    whole = await staff.get("/api/v1/village/desk")
    every = whole.json()
    assert {client["id"], other["id"]} <= {h["business_id"] for h in every["houses"]} and secret not in whole.text
    assert next(h for h in every["houses"] if h["business_id"] == client["id"])["operator"] == f"Asha {TAG}"
    assert waiting["card_id"] in {c["id"] for c in every["checks"]}
    assert {f"Asha {TAG}", f"Ben {TAG}"} <= {p["display_name"] for p in every["team"]}
    assert every["disputes"] == [] or all("buyer" in d for d in every["disputes"])


async def test_the_practice_village_has_a_deal_in_every_state_and_work_waiting_and_is_made_once(
    services: Services, app: Any
) -> None:
    import httpx

    from projectx.seed_village import FOUNDER, OPERATOR, STAFF, seed

    passwords = await seed(services)
    assert passwords is not None and await seed(services) is None  # a second run changes nothing

    async def enter(email: str) -> tuple[httpx.AsyncClient, dict[str, Any]]:
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        res = await c.post("/api/v1/auth/login", json={"email": email, "password": passwords[email]})
        assert res.status_code == 200, res.text
        return c, res.json()

    founder, me = await enter(FOUNDER)
    bid = me["businesses"][0]["id"]
    village = (await founder.get(f"/api/v1/b/{bid}/network/village/map")).json()
    assert village["you"]["status"] == "listed" and village["joined"] >= 21
    assert {d["status"] for d in village["deals"]} == {"talking", "offered", "paid", "disputed"}
    campaigns = (await founder.get(f"/api/v1/b/{bid}/strategy/engine/campaigns")).json()["items"]
    assert {"Office tastings", "Monday brew letter"} <= {c["name"] for c in campaigns}

    operator, who = await enter(OPERATOR)
    assert who["businesses"] == [] and who["user"]["desk"]  # an employee, with no business of their own
    assert (await operator.get("/api/v1/village/desk")).json()["queue"]
    staff, _ = await enter(STAFF)
    desk = (await staff.get("/api/v1/village/desk")).json()
    assert len(desk["checks"]) >= 2 and desk["disputes"] and sum(h["urgent"] for h in desk["houses"]) >= 2
