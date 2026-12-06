"""Hiring: openings, a pipeline whose fit score is a count of must-haves (never a rejection), an offer that always
waits for the founder and goes out labelled, a hire made by a person that starts onboarding, days-to-hire numbers,
and erasure of old rejected candidates."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.kernel.time import today_in, utcnow
from projectx.modules.people import hiring
from projectx.modules.people.hr import Checklist
from projectx.services import Services
from projectx.spine import ai_label
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business


async def test_a_search_from_opening_to_a_hire(services: Services, founder: Any, business: dict[str, Any]) -> None:
    bid = business["id"]
    base = f"/api/v1/b/{bid}/people"
    role = await founder.post(
        f"{base}/openings",
        json={
            "title": "Video editor",
            "team": "Content",
            "must_haves": ["Premiere", "After Effects", "captions"],
            "salary_min_minor": 300000,
            "salary_max_minor": 500000,
        },
    )
    assert role.status_code == 201, role.text
    opening = role.json()
    assert (
        await founder.post(f"{base}/openings", json={"title": "x", "salary_min_minor": 5, "salary_max_minor": 1})
    ).status_code == 422

    strong = await founder.post(
        f"{base}/openings/{opening['id']}/candidates",
        json={"name": "Asha", "email": "Asha@Example.com", "skills": ["premiere", "after effects", "Captions"]},
    )
    weak = await founder.post(
        f"{base}/openings/{opening['id']}/candidates",
        json={"name": "Ben", "email": "ben@example.com", "skills": ["captions"], "source": "referral"},
    )
    assert strong.json()["fit"] == 1.0 and strong.json()["below_bar"] is False
    assert weak.json()["fit"] == 0.333 and weak.json()["below_bar"] is True and weak.json()["stage"] == "applied"
    dup = await founder.post(
        f"{base}/openings/{opening['id']}/candidates", json={"name": "Asha", "email": "asha@example.com"}
    )
    assert dup.status_code == 409
    ranked = (await founder.get(f"{base}/openings/{opening['id']}/candidates")).json()["items"]
    assert [c["name"] for c in ranked] == ["Asha", "Ben"]  # best fit first, nobody dropped by the score

    cid = strong.json()["id"]
    assert (
        await founder.post(f"{base}/candidates/{cid}/move", json={"stage": "interview"})
    ).status_code == 409  # one step
    assert (await founder.post(f"{base}/candidates/{cid}/move", json={"stage": "screen"})).json()["stage"] == "screen"
    assert (await founder.post(f"{base}/candidates/{cid}/move", json={"stage": "interview"})).json()[
        "stage"
    ] == "interview"
    no_reason = await founder.post(f"{base}/candidates/{weak.json()['id']}/move", json={"stage": "rejected"})
    assert no_reason.status_code == 422
    gone = await founder.post(
        f"{base}/candidates/{weak.json()['id']}/move", json={"stage": "rejected", "reason": "missing two must-haves"}
    )
    assert gone.json()["stage"] == "rejected"

    start = (today_in("UTC") + timedelta(days=30)).isoformat()
    assert (
        await founder.post(
            f"{base}/candidates/{weak.json()['id']}/offer", json={"salary_minor": 400000, "start_date": start}
        )
    ).status_code == 409
    services.sent_emails.clear()  # type: ignore[attr-defined]
    offer = await founder.post(f"{base}/candidates/{cid}/offer", json={"salary_minor": 450000, "start_date": start})
    assert offer.status_code == 202, offer.text
    decision_id = offer.json()["decision_id"]
    assert decision_id and offer.json()["candidate"]["stage"] == "interview"  # nothing sent: it waits for the founder
    await Worker(services).run_until_idle()
    assert not [m for m in services.sent_emails if m["to"] == "asha@example.com"]  # type: ignore[attr-defined]
    assert (await founder.post(f"/api/v1/b/{bid}/decisions/{decision_id}/approve", json={})).status_code == 200
    await Worker(services).run_until_idle()
    mail = next(m for m in services.sent_emails if m["to"] == "asha@example.com")  # type: ignore[attr-defined]
    assert "4,500" in mail["text"] and ai_label.MARK in mail["text"]
    after = (await founder.get(f"{base}/openings/{opening['id']}/candidates")).json()["items"]
    assert next(c for c in after if c["id"] == cid)["stage"] == "offer"

    hired = await founder.post(f"{base}/candidates/{cid}/accept", json={})
    assert hired.status_code == 200, hired.text
    employee = hired.json()["employee"]
    assert (
        employee["role"] == "Video editor"
        and employee["team"] == "content"
        and employee["monthly_salary_minor"] == 450000
    )
    assert hired.json()["candidate"]["stage"] == "hired"
    await Worker(services).run_until_idle()
    async with services.db.tenant(uuid.UUID(bid)) as s:
        lists = (
            (await s.execute(select(Checklist).where(Checklist.employee_id == uuid.UUID(employee["id"]))))
            .scalars()
            .all()
        )
        assert [c.kind for c in lists] == ["onboarding"]  # onboarding started by the hire
    listing = (await founder.get(f"{base}/openings")).json()
    assert listing["items"][0]["status"] == "filled" and listing["items"][0]["hired_employee_id"] == employee["id"]
    assert listing["numbers"]["hires"] == 1 and listing["numbers"]["avg_days_to_hire"] == 0.0
    assert (await founder.post(f"{base}/openings/{opening['id']}/status", json={"status": "open"})).status_code == 409
    assert (
        await founder.post(
            f"{base}/openings/{opening['id']}/candidates", json={"name": "Late", "email": "l@example.com"}
        )
    ).status_code == 409


async def test_old_rejections_are_erased_and_waiting_candidates_nudged(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    base = f"/api/v1/b/{bid}/people"
    opening = (await founder.post(f"{base}/openings", json={"title": "Bookkeeper"})).json()
    old = (
        await founder.post(
            f"{base}/openings/{opening['id']}/candidates", json={"name": "Old", "email": "old@example.com"}
        )
    ).json()
    waiting = (
        await founder.post(
            f"{base}/openings/{opening['id']}/candidates", json={"name": "Wait", "email": "wait@example.com"}
        )
    ).json()
    await founder.post(f"{base}/candidates/{old['id']}/move", json={"stage": "withdrawn", "reason": "took another job"})
    async with services.db.tenant(bid) as s:
        await s.execute(
            update(hiring.Candidate)
            .where(hiring.Candidate.id == uuid.UUID(old["id"]))
            .values(stage_changed_at=utcnow() - timedelta(days=181))
        )
        await s.execute(
            update(hiring.Candidate)
            .where(hiring.Candidate.id == uuid.UUID(waiting["id"]))
            .values(stage_changed_at=utcnow() - timedelta(days=8))
        )
    await hiring.daily(services, bid)
    async with services.db.tenant(bid) as s:
        erased = await s.get(hiring.Candidate, uuid.UUID(old["id"]))
        kept = await s.get(hiring.Candidate, uuid.UUID(waiting["id"]))
        assert erased is not None and erased.erased_at is not None and erased.email == "" and erased.name == ""
        assert kept is not None and kept.nudged_at is not None and kept.name == "Wait"
    await hiring.daily(services, bid)  # the nudge happens once
    # a candidate can ask to be erased at once
    assert (await founder.delete(f"{base}/candidates/{waiting['id']}")).status_code == 204
    assert (await founder.get(f"{base}/openings/{opening['id']}/candidates")).json()["items"] == []
    assert (await founder.post(f"{base}/candidates/{waiting['id']}/move", json={"stage": "screen"})).status_code == 404


async def test_a_member_without_admin_rights_cannot_see_candidates(
    app: Any, services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from tests.test_blueprint_gaps import other_user

    stranger = await other_user(app)
    res = await stranger.get(f"/api/v1/b/{business['id']}/people/openings")
    assert res.status_code in (403, 404)
    async with services.db.tenant(uuid.UUID(business["id"])) as s:
        assert await s.get(Business, uuid.UUID(business["id"])) is not None
