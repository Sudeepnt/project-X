"""Mistakes go into the incident register from the records, drop their action a level, can become an honest
draft post, and the weekly review gathers the numbers, scorecard, costliest work and every incident."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from projectx.kernel.time import utcnow
from projectx.modules.gtm.models import ContentItem
from projectx.services import Services
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.incidents import Incident, sweep
from projectx.spine.jobs.registry import PermanentFailure
from projectx.spine.jobs.worker import Worker
from projectx.spine.policy import autonomy
from projectx.spine.policy.actions import ActionType, get_action, register_action
from projectx.spine.policy.levels import Level
from tests.test_blueprint_gaps import b

register_action(
    ActionType(
        key="test.flaky_reminder",
        module="finance",
        title="Send a reminder that fails",
        description="t",
        default_level=Level.RUN_AND_TELL,
        max_level=Level.RUN,
        reversible=True,
        undo="Nothing to undo.",
    )
)


@executor("test.flaky_reminder")
async def _flaky(ctx: ExecutionContext) -> ExecutionResult:
    raise PermanentFailure("the mail server said no")


async def test_a_failed_action_becomes_an_incident_once_and_drops_a_level(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        await propose(s, bid, Proposal(action_type="test.flaky_reminder", title="Remind Acme"))
    await Worker(services).run_until_idle()

    async with services.db.tenant(bid) as s:
        assert await sweep(s, bid, utcnow()) == 1
        assert await sweep(s, bid, utcnow()) == 0  # once per source
        action = get_action("test.flaky_reminder")
        assert action is not None
        state = await autonomy.get_state(s, bid, action)
        assert state.level == Level.ASK_FIRST and state.last_incident_at is not None

    items = (await founder.get(b(business, "/incidents"))).json()["items"]
    assert len(items) == 1
    assert items[0]["kind"] == "action_failed" and items[0]["module"] == "finance" and items[0]["severity"] == 0.5


async def test_a_rescue_closes_into_a_draft_post_and_the_weekly_review_counts_it(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    assert (
        await founder.put(b(business, "/incidents-settings"), json={"mistakes_become_posts": True})
    ).status_code == 200
    made = await founder.post(
        b(business, "/incidents"),
        json={"title": "Invoice sent with the wrong name", "module": "finance", "severity": 0.2, "rescued": True},
    )
    assert made.status_code == 201, made.text
    iid = made.json()["id"]
    bad = await founder.post(b(business, f"/incidents/{iid}/close"), json={"cause": "", "fix": "x"})
    assert bad.status_code == 422
    closed = await founder.post(
        b(business, f"/incidents/{iid}/close"),
        json={"cause": "The contact had two names on file.", "fix": "Invoices now use the billing name."},
    )
    assert closed.status_code == 200 and closed.json()["status"] == "closed" and closed.json()["post_id"], closed.text
    again = await founder.post(b(business, f"/incidents/{iid}/close"), json={"cause": "abc", "fix": "abc"})
    assert again.status_code == 409

    async with services.db.tenant(bid) as s:
        post = await s.get(ContentItem, uuid.UUID(closed.json()["post_id"]))
        assert post is not None and post.status == "draft" and "billing name" in post.body
        assert post.source_type == "incident"

    review = await founder.post(b(business, "/brain/reviews"))
    assert review.status_code == 201, review.text
    body = review.json()
    assert set(body) >= {
        "three_numbers",
        "scorecard",
        "costliest_tasks",
        "incidents",
        "forecast_against_actual",
    }
    assert body["incidents"]["count"] == 1 and body["incidents"]["rescues"] == 1
    stored = await founder.get(b(business, f"/brain/reviews/{body['week']}"))
    assert stored.status_code == 200 and stored.json()["incidents"]["count"] == 1
    listed = (await founder.get(b(business, "/brain/reviews"))).json()["items"]
    assert [r["week"] for r in listed] == [body["week"]]
    async with services.db.tenant(bid) as s:
        assert len(list((await s.execute(select(Incident))).scalars())) == 1
