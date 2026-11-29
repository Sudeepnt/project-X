"""The nine design laws, where software can hold them, checked on every run (blueprint section 2)."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import update

from projectx.services import Services
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.policy.actions import all_actions, get_action
from projectx.spine.policy.engine import PolicyInput, evaluate
from projectx.spine.policy.levels import Level
from projectx.spine.policy.models import AutonomyState, PolicySettings

ROOT = Path(__file__).resolve().parents[2]
ONE_WAY_WORDS = re.compile(r"pay_|payroll|sign|file_tax|contract|terminate|fire|demand_letter|apps\.write")


def test_one_way_doors_always_stop_for_a_human(app: Any) -> None:  # the app loads every department's actions
    """Money out, contracts, filings, firing and public statements never run without a person's yes."""
    actions = all_actions()
    assert len(actions) > 20
    for a in actions:
        if a.moves_money or not a.reversible or ONE_WAY_WORDS.search(a.key):
            assert a.max_level <= Level.ASK_FIRST, f"{a.key} could run without a person"
        for mode in ("approve_all", "approve_new", "auto"):
            verdict = evaluate(PolicyInput(action=a, earned_level=a.max_level, approval_mode=mode))  # type: ignore[arg-type]
            if a.public or a.moves_money or not a.reversible:
                assert verdict.level <= Level.ASK_FIRST, (a.key, mode, verdict)


def test_public_words_run_alone_only_when_a_person_approved_them(
    app: Any,
) -> None:  # the app loads every department's actions
    post = get_action("gtm.publish_post")
    assert post is not None and post.public
    held = evaluate(PolicyInput(action=post, earned_level=Level.RUN, approval_mode="auto"))
    assert held.level == Level.ASK_FIRST and held.reasons[0].code == "public_statement"
    approved = evaluate(PolicyInput(action=post, earned_level=Level.RUN, approval_mode="auto", content_approved=True))
    assert approved.level == Level.RUN


async def test_earned_autonomy_never_lets_a_public_reply_go_out_alone(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        await s.execute(update(PolicySettings).where(PolicySettings.business_id == bid).values(approval_mode="auto"))
        action = get_action("gtm.reply_public")
        assert action is not None
        from projectx.spine.policy import autonomy

        state = await autonomy.get_state(s, bid, action)
        state.level = int(Level.RUN)
        await s.flush()
        assert isinstance(state, AutonomyState)
        out = await propose(s, bid, Proposal(action_type="gtm.reply_public", title="Thanks for the kind words!"))
    assert out.status == "waiting_for_approval"


async def test_the_cockpit_leads_with_three_numbers_and_the_inputs_behind_them(
    founder: Any, business: dict[str, Any]
) -> None:
    cockpit = (await founder.get(f"/api/v1/b/{business['id']}/cockpit")).json()
    assert set(cockpit["three_numbers"]) >= {"revenue_minor", "profit_minor", "churn_rate"}
    inputs = cockpit["inputs"]
    assert set(inputs) >= {
        "loops_closed_7d",
        "cost_per_closed_loop_usd",
        "founder_override_rate_30d",
        "compute_share_of_price",
        "compute_within_rule",
    }
    assert inputs["compute_within_rule"] is True  # a new business has spent nothing
    assert "decisions" in cockpit and "briefing" in cockpit  # one queue, one briefing


def test_the_launch_page_exists_and_keeps_its_promises_honest() -> None:
    page = (ROOT / "docs" / "LAUNCH.md").read_text()
    questions = re.findall(r"^\*\*\d+\. ", page, flags=re.MULTILINE)
    assert len(questions) == 10
    assert "## Not promised yet" in page  # what isn't built says so
    assert "always waits for your yes" in page and "free way" in page
