"""What the People screen needs from the People department: every list a form fills can be read back with the
person's name beside the id, a card answered no does not leave a request waiting for ever, one offer waits at a
time, people whose details were erased are not counted, numbers a person could mistype answer plainly instead of
failing, and a member who may not see pay can still read the team's names and rules."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Membership
from tests.test_blueprint_gaps import b, other_user

NOBODY = "00000000-0000-0000-0000-000000000009"


async def _hire(
    founder: Any, business: dict[str, Any], name: str = "Noor Vale", team: str = "studio", pay: int = 160_000
) -> str:
    made = await founder.post(
        b(business, "/people/employees"),
        json={
            "name": name,
            "email": f"{uuid.uuid4().hex[:6]}@example.com",
            "role": "Producer",
            "team": team,
            "start_date": "2026-01-05",
            "monthly_salary_minor": pay,
        },
    )
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def _monday(weeks: int) -> date:
    today = date.today()
    return today + timedelta(days=(7 - today.weekday()) % 7 + 7 * weeks)


async def test_leave_says_who_and_which_card_and_a_no_turns_it_down(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    noor = await _hire(founder, business)
    other = await _hire(founder, business, "Sam Reed", team="shop")
    start = _monday(3)
    asked = await founder.post(
        b(business, f"/people/employees/{noor}/leave"),
        json={"start_date": start.isoformat(), "end_date": (start + timedelta(days=1)).isoformat()},
    )
    assert asked.status_code == 201, asked.text
    listed = (await founder.get(b(business, "/people/leave"))).json()
    row = listed["items"][0]
    assert row["employee_name"] == "Noor Vale" and row["decision_id"] == asked.json()["decision_id"]
    assert row["status"] == "pending" and listed["next_cursor"] is None
    assert listed["allowance"]["used"] == [] and listed["allowance"]["days_per_year"] == 20

    no = await founder.post(
        b(business, f"/decisions/{row['decision_id']}/reject"), json={"reason_code": "bad_timing", "note": None}
    )
    assert no.status_code == 200, no.text
    await Worker(services).run_until_idle()
    assert (await founder.get(b(business, "/people/leave"))).json()["items"][0]["status"] == "declined"

    # a yes counts against the year's paid days, and the list can be read for one person
    second = await founder.post(
        b(business, f"/people/employees/{other}/leave"),
        json={"start_date": start.isoformat(), "end_date": (start + timedelta(days=2)).isoformat()},
    )
    await founder.post(b(business, f"/decisions/{second.json()['decision_id']}/approve"), json={})
    await Worker(services).run_until_idle()
    mine = (await founder.get(b(business, f"/people/leave?employee_id={other}"))).json()
    assert [(r["employee_name"], r["status"], r["days"]) for r in mine["items"]] == [("Sam Reed", "approved", 3)]
    assert mine["allowance"]["used"] == [{"employee_id": other, "year": start.year, "days": 3}]

    # the list is cut with a cursor, never silently
    first = (await founder.get(b(business, "/people/leave?limit=1"))).json()
    assert len(first["items"]) == 1 and first["next_cursor"]
    rest = (await founder.get(b(business, f"/people/leave?limit=1&cursor={first['next_cursor']}"))).json()
    assert len(rest["items"]) == 1 and rest["items"][0]["id"] != first["items"][0]["id"]


async def test_hiring_one_offer_at_a_time_erased_people_not_counted_and_plain_answers(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    base = b(business, "/people")
    too_big = await founder.post(
        f"{base}/openings", json={"title": "Range", "salary_min_minor": 0, "salary_max_minor": 3_000_000_000}
    )
    assert too_big.status_code == 422 and "month" in too_big.json()["detail"]
    opening = (
        await founder.post(
            f"{base}/openings", json={"title": "Barista", "must_haves": ["latte art"], "salary_max_minor": 400_000}
        )
    ).json()
    bad = await founder.post(f"{base}/openings/{opening['id']}/candidates", json={"name": "No Mail", "email": "nope"})
    assert bad.status_code == 422  # the offer would be emailed nowhere
    assert (await founder.get(f"{base}/openings/{NOBODY}/candidates")).status_code == 404

    ada = (
        await founder.post(
            f"{base}/openings/{opening['id']}/candidates", json={"name": "Ada Finch", "email": "ada@example.com"}
        )
    ).json()
    gone = (
        await founder.post(
            f"{base}/openings/{opening['id']}/candidates", json={"name": "Bo Marsh", "email": "bo@example.com"}
        )
    ).json()
    assert ada["decision_id"] is None and ada["offer_waiting"] is False and ada["created_at"]

    paused = await founder.post(f"{base}/openings/{opening['id']}/status", json={"status": "paused"})
    assert paused.json()["candidates"] == {"applied": 2}  # the answer carries the counts, not an empty set
    await founder.post(f"{base}/openings/{opening['id']}/status", json={"status": "open"})

    assert (await founder.delete(f"{base}/candidates/{gone['id']}")).status_code == 204
    after = (await founder.get(f"{base}/openings")).json()
    assert after["items"][0]["candidates"] == {"applied": 1}
    assert after["numbers"]["candidates_in_pipeline"] == 1 and after["numbers"]["pipeline"]["applied"] == 1

    for stage in ("screen", "interview"):
        assert (await founder.post(f"{base}/candidates/{ada['id']}/move", json={"stage": stage})).status_code == 200
    start = (date.today() + timedelta(days=30)).isoformat()
    absurd = await founder.post(
        f"{base}/candidates/{ada['id']}/offer", json={"salary_minor": 10**18, "start_date": start}
    )
    assert absurd.status_code == 422
    first = await founder.post(
        f"{base}/candidates/{ada['id']}/offer", json={"salary_minor": 350_000, "start_date": start}
    )
    assert first.status_code == 202 and first.json()["candidate"]["offer_waiting"] is True
    again = await founder.post(
        f"{base}/candidates/{ada['id']}/offer", json={"salary_minor": 360_000, "start_date": start}
    )
    assert again.status_code == 409 and "already waiting" in again.json()["detail"]
    row = (await founder.get(f"{base}/openings/{opening['id']}/candidates")).json()["items"][0]
    assert row["offer_waiting"] is True and row["decision_id"] == first.json()["decision_id"]

    # a no on the card frees the candidate for another offer
    await founder.post(
        b(business, f"/decisions/{row['decision_id']}/reject"), json={"reason_code": "bad_timing", "note": None}
    )
    await Worker(services).run_until_idle()
    row = (await founder.get(f"{base}/openings/{opening['id']}/candidates")).json()["items"][0]
    assert row["offer_waiting"] is False and row["stage"] == "interview"
    retry = await founder.post(
        f"{base}/candidates/{ada['id']}/offer", json={"salary_minor": 360_000, "start_date": start}
    )
    assert retry.status_code == 202

    found = (await founder.get(f"{base}/records/{ada['id']}")).json()
    assert found == {"kind": "candidate", "id": ada["id"], "opening_id": opening["id"]}
    assert (await founder.get(f"{base}/records/{opening['id']}")).json()["kind"] == "opening"
    assert (await founder.get(f"{base}/records/{gone['id']}")).status_code == 404  # erased
    assert (await founder.get(f"{base}/records/{NOBODY}")).status_code == 404


async def test_lists_carry_names_and_dates_and_can_be_read_for_one_person(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    base = b(business, "/people")
    absurd = await founder.post(
        f"{base}/employees",
        json={
            "name": "Too Much",
            "email": "much@example.com",
            "role": "x",
            "start_date": "2026-01-05",
            "monthly_salary_minor": 99999999999999999999,
        },
    )
    assert absurd.status_code == 422
    noor = await _hire(founder, business)
    sam = await _hire(founder, business, "Sam Reed", team="shop")
    await Worker(services).run_until_idle()  # the joining steps and the first review are made in the background

    lists = (await founder.get(f"{base}/checklists?employee_id={noor}")).json()["items"]
    assert [(c["employee_name"], c["kind"], c["completed_at"]) for c in lists] == [("Noor Vale", "onboarding", None)]
    for step in lists[0]["steps"]:
        ticked = await founder.post(f"{base}/checklists/{lists[0]['id']}/steps/{step['key']}")
    assert ticked.json()["status"] == "done" and ticked.json()["completed_at"]
    assert ticked.json()["employee_name"] == "Noor Vale"

    reviews = (await founder.get(f"{base}/reviews?employee_id={sam}")).json()["items"]
    assert [(r["employee_name"], r["cycle"], r["completed_at"]) for r in reviews] == [("Sam Reed", "probation", None)]
    done = await founder.post(f"{base}/reviews/{reviews[0]['id']}", json={"manager_notes": "Steady", "rating": 4})
    assert done.json()["completed_at"] and done.json()["employee_name"] == "Sam Reed"

    course = await founder.post(
        f"{base}/courses", json={"title": "Fire safety", "url": "https://learn.example/fire", "required_for": ["shop"]}
    )
    assert course.status_code == 201
    await founder.post(f"{base}/courses", json={"title": "Nobody yet", "required_for": ["warehouse"]})
    rows = (await founder.get(f"{base}/learning")).json()["items"]
    assert [(r["employee_name"], r["course"], r["course_id"], r["url"]) for r in rows] == [
        ("Sam Reed", "Fire safety", course.json()["id"], "https://learn.example/fire")
    ]
    assert (await founder.get(f"{base}/learning?employee_id={noor}")).json()["items"] == []
    await founder.post(f"{base}/learning/{rows[0]['id']}/done")
    assert (await founder.get(f"{base}/learning")).json()["items"][0]["completed_at"]
    listed = {c["title"]: c for c in (await founder.get(f"{base}/courses")).json()["items"]}
    assert (listed["Fire safety"]["enrolled"], listed["Fire safety"]["done"]) == (1, 1)
    assert listed["Fire safety"]["required_for"] == ["shop"] and listed["Nobody yet"]["enrolled"] == 0

    # a claim names a real person, and says when, who and which card pays it back
    stray = await founder.post(
        f"{base}/claims",
        json={"employee_id": NOBODY, "spent_on": "2026-11-20", "amount_minor": 900, "description": "Ghost taxi"},
    )
    assert stray.status_code == 404
    claim = await founder.post(
        f"{base}/claims",
        json={"employee_id": noor, "spent_on": "2026-11-20", "amount_minor": 4_500, "description": "Train fare"},
    )
    assert claim.status_code == 201, claim.text
    assert claim.json()["employee_name"] == "Noor Vale" and claim.json()["spent_on"] == "2026-11-20"
    assert claim.json()["created_at"] and claim.json()["payment_decision_id"] is None
    ok = await founder.post(f"{base}/claims/{claim.json()['id']}/decide", json={"approve": True})
    assert ok.json()["status"] == "approved" and ok.json()["payment_decision_id"]
    card = await founder.get(b(business, f"/decisions/{ok.json()['payment_decision_id']}"))
    assert card.status_code == 200 and card.json()["status"] == "pending"
    one = (await founder.get(f"{base}/claims?employee_id={noor}&status=approved,paid")).json()
    assert [c["id"] for c in one["items"]] == [claim.json()["id"]] and one["next_cursor"] is None
    assert one["items"][0]["payment_decision_id"] == ok.json()["payment_decision_id"]
    assert (await founder.get(f"{base}/claims?employee_id={sam}")).json()["items"] == []

    for kind, rid in (
        ("employee", noor),
        ("checklist", lists[0]["id"]),
        ("performance_review", reviews[0]["id"]),
        ("expense_claim", claim.json()["id"]),
        ("course", course.json()["id"]),
    ):
        assert (await founder.get(f"{base}/records/{rid}")).json()["kind"] == kind


async def test_freelancers_can_be_listed_corrected_and_ended(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    base = b(business, "/people")
    assert (await founder.post(f"{base}/contractors", json={"name": "Bad Mail", "email": "nope"})).status_code == 422
    a = await founder.post(f"{base}/contractors", json={"name": "Lantern Design", "rate_minor": 2_000})
    c = await founder.post(f"{base}/contractors", json={"name": "Quill Copy", "email": "Hi@Quill.Example"})
    assert a.status_code == 201 and c.status_code == 201
    listed = (await founder.get(f"{base}/contractors")).json()
    assert [(x["name"], x["email"], x["rate_minor"], x["status"]) for x in listed["items"]] == [
        ("Quill Copy", "hi@quill.example", None, "active"),
        ("Lantern Design", "", 2_000, "active"),
    ]
    assert listed["items"][0]["currency"] == business["currency"] and listed["next_cursor"] is None
    page = (await founder.get(f"{base}/contractors?limit=1")).json()
    assert page["next_cursor"]
    rest = (await founder.get(f"{base}/contractors?limit=1&cursor={page['next_cursor']}")).json()
    assert [x["name"] for x in rest["items"]] == ["Lantern Design"] and rest["next_cursor"] is None

    fixed = await founder.put(
        f"{base}/contractors/{c.json()['id']}",
        json={"name": "Quill Copywriting", "email": "hello@quill.example", "rate_minor": 1_500, "active": True},
    )
    assert fixed.status_code == 200 and fixed.json()["rate_minor"] == 1_500
    inv = await founder.post(
        f"{base}/contractors/{c.json()['id']}/invoices",
        json={"reference": "Q-1", "hours": 2, "due_date": "2027-01-31"},
    )
    assert inv.status_code == 201 and inv.json()["amount_minor"] == 3_000
    bills = (await founder.get(f"{base}/contractors/invoices")).json()
    assert [(x["contractor_name"], x["reference"], x["amount_minor"], x["status"]) for x in bills["items"]] == [
        ("Quill Copywriting", "Q-1", 3_000, "open")
    ]
    assert bills["items"][0]["contractor_id"] == c.json()["id"] and bills["items"][0]["decision_id"]
    assert bills["items"][0]["bill_id"] == inv.json()["bill_id"] and bills["next_cursor"] is None
    assert (await founder.get(f"{base}/contractors/invoices?contractor_id={a.json()['id']}")).json()["items"] == []
    ended = await founder.put(
        f"{base}/contractors/{c.json()['id']}", json={"name": "Quill Copywriting", "rate_minor": 1_500, "active": False}
    )
    assert ended.json()["status"] == "ended"
    refused = await founder.post(
        f"{base}/contractors/{c.json()['id']}/invoices",
        json={"reference": "Q-2", "amount_minor": 100, "due_date": "2027-01-31"},
    )
    assert refused.status_code == 404  # no more invoices for someone we stopped working with
    assert [x["name"] for x in (await founder.get(f"{base}/contractors?status=active")).json()["items"]] == [
        "Lantern Design"
    ]
    assert (await founder.put(f"{base}/contractors/{NOBODY}", json={"name": "x"})).status_code == 404
    assert (await founder.get(f"{base}/records/{a.json()['id']}")).json()["kind"] == "contractor"


async def test_a_member_without_admin_rights_reads_names_and_rules_but_no_pay(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    base = b(business, "/people")
    bid = uuid.UUID(business["id"])
    noor = await _hire(founder, business)
    rule = await founder.post(
        f"{base}/policies", json={"title": "Time off", "body": "Ask two weeks ahead for more than three days."}
    )
    await founder.post(f"{base}/policies/{rule.json()['id']}/acknowledge", json={"employee_id": noor})
    whole = (await founder.get(f"{base}/policies/{rule.json()['id']}")).json()
    assert whole["body"].startswith("Ask two weeks") and whole["version"] == 1
    assert [a["employee_id"] for a in whole["acknowledged"]] == [noor] and whole["acknowledged"][0]["at"]
    assert (await founder.get(f"{base}/policies")).json()["items"][0]["updated_at"]

    viewer = await other_user(app, "Vik Viewer")
    async with services.db.session() as s:
        s.add(Membership(user_id=uuid.UUID(viewer.user["id"]), business_id=bid, role="viewer"))
    names = (await viewer.get(f"{base}/directory")).json()["items"]
    assert names == [{"id": noor, "name": "Noor Vale", "role": "Producer", "team": "studio", "status": "active"}]
    assert (await viewer.get(f"{base}/policies/{rule.json()['id']}")).json()["body"] == whole["body"]
    assert (await viewer.get(f"{base}/records/{rule.json()['id']}")).json()["kind"] == "hr_policy"
    for path in ("employees", "leave", "payroll", "contractors", "courses", "claims", "checklists"):
        assert (await viewer.get(f"{base}/{path}")).status_code == 403, path
    claim = await viewer.post(
        f"{base}/claims",
        json={"employee_id": noor, "spent_on": "2026-11-20", "amount_minor": 700, "description": "Parking"},
    )
    assert claim.status_code == 201  # anyone on the team hands in an expense; an admin decides it
    stranger = await other_user(app)
    assert (await stranger.get(f"{base}/directory")).status_code in (403, 404)
    assert (await stranger.get(f"{base}/policies/{rule.json()['id']}")).status_code in (403, 404)
