"""Large payments need two different people: one approves, another confirms (blueprint §15, moving money)."""

from __future__ import annotations

import uuid
from typing import Any

from projectx.services import Services
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.jobs.worker import Worker
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Membership
from tests.test_blueprint_gaps import b, other_user

register_action(
    ActionType(
        key="test.wire_money",
        module="finance",
        title="Wire money to a vendor",
        description="t",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        moves_money=True,
    )
)


@executor("test.wire_money")
async def _wire(ctx: ExecutionContext) -> ExecutionResult:
    return ExecutionResult(data={"wired": ctx.payload.get("to")})


async def _card(services: Services, bid: uuid.UUID, amount: int) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        out = await propose(
            s,
            bid,
            Proposal(
                action_type="test.wire_money",
                title=f"Wire {amount}",
                amount_minor=amount,
                currency="INR",
                payload={"to": "printer"},
            ),
        )
    assert out.decision_id is not None
    return out.decision_id


async def test_a_large_payment_waits_for_a_second_different_person(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    alone = await founder.patch(b(business, "/policy"), json={"second_approval_over_minor": 100_000})
    assert alone.status_code == 422 and alone.json()["code"] == "needs_second_member"

    partner = await other_user(app, "Co-founder")
    async with services.db.session() as s:
        s.add(Membership(user_id=uuid.UUID(partner.user["id"]), business_id=bid, role="admin"))
    ok = await founder.patch(b(business, "/policy"), json={"second_approval_over_minor": 100_000})
    assert ok.status_code == 200 and ok.json()["second_approval_over_minor"] == 100_000

    small = await _card(services, bid, 50_000)  # under the line: one person is enough
    assert (await founder.post(b(business, f"/decisions/{small}/approve"), json={})).json()["status"] == "approved"

    big = await _card(services, bid, 500_000)
    first = await founder.post(b(business, f"/decisions/{big}/approve"), json={})
    assert first.status_code == 200 and first.json()["status"] == "pending", first.text
    assert first.json()["first_approved_by"] == founder.user["id"]
    twice = await founder.post(b(business, f"/decisions/{big}/approve"), json={})
    assert twice.status_code == 409 and twice.json()["code"] == "needs_second_person"
    changed = await partner.post(
        b(business, f"/decisions/{big}/approve"), json={"payload_patch": {"to": "someone else"}}
    )
    assert changed.status_code == 409  # the second person confirms the exact terms or rejects them
    second = await partner.post(b(business, f"/decisions/{big}/approve"), json={})
    assert second.status_code == 200 and second.json()["status"] == "approved", second.text

    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, big)
        assert d is not None and d.status == "executed" and d.decided_by == uuid.UUID(partner.user["id"])
        assert d.result == {"wired": "printer"}

    off = await founder.patch(b(business, "/policy"), json={"second_approval_over_minor": None})
    assert off.json()["second_approval_over_minor"] is None
