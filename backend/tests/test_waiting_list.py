"""The list of what waits for a person: whole however long it is, counted exactly, and a task asks what it needs."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

import pytest

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.decisions.models import Decision
from projectx.spine.policy.actions import asks_for, check_answers


def test_answers_are_checked_while_the_person_can_still_fix_them() -> None:
    licence, filing = {"item_id": "x", "renews": True}, {"item_id": "x", "renews": False}
    assert [a.key for a in asks_for("compliance.file", licence)] == ["reference", "new_expiry"]
    assert [a.key for a in asks_for("compliance.file", filing)] == ["reference"]
    assert check_answers("compliance.file", licence, {"reference": "R1", "new_expiry": ""}) == {"reference": "R1"}
    with pytest.raises(ValidationFailed, match="not a date"):
        check_answers("compliance.file", licence, {"new_expiry": "next year"})
    with pytest.raises(ValidationFailed, match="whole number"):
        check_answers("admin.cut_seats", {}, {"new_seats": "-2"})
    assert check_answers("not.known", {}, None) == {}


async def test_the_waiting_list_is_whole_and_most_urgent_first(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow()
    async with services.db.tenant(bid) as s:
        for n in range(23):
            s.add(
                Decision(
                    business_id=bid, action_type="compliance.file", kind="manual_task", level=1, title=f"Task {n}",
                    summary="", payload={"item_id": str(uuid.uuid4()), "renews": True}, requested_by="test",
                    priority=[10, 50, 90][n % 3], created_at=now - timedelta(minutes=n // 2),
                )
            )  # fmt: skip
    root = f"/api/v1/b/{bid}/decisions"
    total = (await founder.get(f"{root}/count")).json()["pending"]
    assert total >= 23

    seen: list[dict[str, Any]] = []
    cursor = ""
    while True:
        page = (await founder.get(f"{root}?status=pending&limit=5{cursor}")).json()
        seen += page["items"]
        if not page["next_cursor"]:
            break
        cursor = f"&cursor={page['next_cursor']}"
    assert len(seen) == len({d["id"] for d in seen}) == total
    assert [d["priority"] for d in seen] == sorted(d["priority"] for d in seen)

    task = next(d for d in seen if d["title"] == "Task 0")
    assert [a["label"] for a in task["asks"]] == ["Reference or receipt number", "New expiry date"]
    bad = await founder.post(f"{root}/{task['id']}/approve", {"result": {"new_expiry": "soon"}})
    assert bad.status_code == 422
    good = {"reference": "ACK-1", "new_expiry": (date.today() + timedelta(days=365)).isoformat()}
    done = await founder.post(f"{root}/{task['id']}/approve", {"result": good})
    assert done.json()["result"] == good
    assert (await founder.get(f"{root}/count")).json()["pending"] == total - 1
    closed = (await founder.get(f"{root}?status=closed")).json()["items"]
    assert task["id"] in {d["id"] for d in closed} and all(d["status"] != "pending" for d in closed)
