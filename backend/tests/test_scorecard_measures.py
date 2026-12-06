"""The rest of the scorecard: outcome under steady and shifted conditions, adaptation speed after a shift, recovery
time after an incident, and forgetting (this season against the same weeks a year ago). All from records."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import update

import tests.test_blueprint_gaps  # noqa: F401  (registers the test.forecasted action)
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.brain import adaptation
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.incidents import Incident
from projectx.spine.ledger.service import Actor, append

WEEK = timedelta(weeks=1)


async def _week(services: Services, bid: uuid.UUID, end: datetime, ok: int, failed: int) -> None:
    """Actions created inside the week that ends at ``end``."""
    async with services.db.tenant(bid) as s:
        for i in range(ok + failed):
            out = await propose(s, bid, Proposal(action_type="test.forecasted", title=f"w{end:%m%d}-{i}"))
            await s.execute(
                update(Decision)
                .where(Decision.id == out.decision_id)
                .values(status="executed" if i < ok else "failed", created_at=end - timedelta(days=3))
            )


async def test_conditions_adaptation_recovery_and_forgetting(services: Services, business: dict[str, Any]) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow().replace(microsecond=0)
    shift = now - 5 * WEEK
    for back in (7, 6, 5):  # steady weeks before the shift
        await _week(services, bid, now - back * WEEK, ok=4, failed=0)
    for back in (4, 3):  # the shift hurts: half the actions fail
        await _week(services, bid, now - back * WEEK, ok=2, failed=2)
    await _week(services, bid, now - 2 * WEEK, ok=4, failed=0)  # back to normal
    await _week(services, bid, now - 52 * WEEK, ok=2, failed=2)  # the same season a year ago
    async with services.db.tenant(bid) as s:
        for at, active in ((shift, True), (now - 1 * WEEK, False)):
            await append(
                s,
                business_id=bid,
                type="spine.conditions.changed",
                actor=Actor.agent("test"),
                subject=("business", bid),
                data={"module": "gtm", "signals": ["x"] if active else [], "active": active},
                occurred_at=at,
            )
        s.add(
            Incident(
                business_id=bid,
                kind="failed_action",
                module="gtm",
                severity=0.5,
                title="A send failed",
                source_type="decision",
                source_id="x",
                occurred_at=shift,
            )
        )
    async with services.db.tenant(bid) as s:
        got = (await adaptation.measures(s, bid, 100.0, now))["gtm"]
    cond = got["outcome_by_condition"]
    assert cond["steady"] == 1.0 and cond["shifts"] == 1
    assert cond["shifted"] == round((0.625 + 0.625 + 1.0) / 3, 3)  # the two bad weeks and the good one after
    assert got["adaptation_days"] == 21 and got["still_adapting"] is False  # first back to normal three weeks on
    assert got["recovery_days"] == 21 and got["still_recovering"] is False
    forgetting = got["forgetting"]
    assert forgetting["score_year_ago"] == 0.625 and forgetting["change_vs_year_ago"] > 0  # better than a year ago
    assert forgetting["adaptation_days_change"] is None  # only one shift so far


async def test_a_shift_that_has_not_been_recovered_from_is_still_adapting(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow().replace(microsecond=0)
    for back in (6, 5, 4):
        await _week(services, bid, now - back * WEEK, ok=4, failed=0)
    await _week(services, bid, now - 3 * WEEK, ok=1, failed=3)
    async with services.db.tenant(bid) as s:
        await append(
            s,
            business_id=bid,
            type="spine.conditions.changed",
            actor=Actor.agent("test"),
            subject=("business", bid),
            data={"module": "gtm", "signals": ["x"], "active": True},
            occurred_at=now - 4 * WEEK,
        )
    async with services.db.tenant(bid) as s:
        got = (await adaptation.measures(s, bid, 100.0, now))["gtm"]
    assert got["adaptation_days"] is None and got["still_adapting"] is True
    assert got["outcome_by_condition"]["shifted"] is not None
