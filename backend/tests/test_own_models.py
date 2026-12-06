"""Our own small models: approved work from consenting businesses becomes a stripped training set, a candidate is
checked against held-back examples, and a live one answers its task type first while its verifier still guards."""

from __future__ import annotations

import uuid
from typing import Any

import orjson
import pytest

from projectx.kernel.tasks import current_task
from projectx.services import Services
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.gateway import own_models
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest, ProviderResponse
from projectx.spine.gateway.offline import generate_offline
from projectx.spine.jobs.worker import Worker
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from tests.test_blueprint_gaps import b
from tests.test_village import _staff

TASK = "test.own_task"

register_action(
    ActionType(
        key="test.send_note",
        module="ops",
        title="Send a note",
        description="t",
        default_level=Level.RUN,
        max_level=Level.RUN,
        reversible=True,
        undo="Nothing to undo.",
    )
)


@executor("test.send_note")
async def _send(ctx: ExecutionContext) -> ExecutionResult:
    return ExecutionResult(data={})


class Ours:
    """A model host for our own models: "good" gives the approved answer, "junk" doesn't."""

    async def complete(self, *, model: str, req: ModelRequest) -> ProviderResponse:
        text = generate_offline(req) if model == "good" else "something else entirely"
        return ProviderResponse(text=text, model=model)


async def _approved_example(services: Services, bid: uuid.UUID, i: int) -> None:
    token = current_task.set(uuid.uuid4())  # as inside one task: the model call and the decision share its id
    try:
        await services.gateway.run(
            bid,
            ModelRequest(
                task=TASK,
                system="Write a short note.",
                messages=[ChatMessage("user", f"Note {i} for jane{i}@acme.test, call +44 20 7946 0{i:03d}")],
                cache=False,
            ),
        )
        async with services.db.tenant(bid) as s:
            await propose(s, bid, Proposal(action_type="test.send_note", title=f"Note {i}"))
    finally:
        current_task.reset(token)


async def test_approved_work_teaches_a_model_that_answers_first_once_it_passes_its_check(
    services: Services, app: Any, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    monkeypatch.setattr(services.settings, "own_model_min_examples", 10)
    monkeypatch.setattr(own_models, "HOLDOUT_SHARE", 40)
    monkeypatch.setitem(services.gateway._providers, "ours", Ours())
    staff = await _staff(app, services)

    for i in range(3):
        await _approved_example(services, bid, i)
    await Worker(services).run_until_idle()
    ready = (await staff.get("/api/v1/platform/models/readiness")).json()["items"]
    assert all(r["task"] != TASK for r in ready)  # no consent, nothing counted

    assert (await founder.put(b(business, "/learning"), json={"share_for_training": True})).status_code == 200
    for i in range(3, 20):
        await _approved_example(services, bid, i)
    await Worker(services).run_until_idle()
    ready = (await staff.get("/api/v1/platform/models/readiness")).json()["items"]
    mine = next(r for r in ready if r["task"] == TASK)
    assert mine["approved_examples"] == 20 and mine["ready"] is True

    built = await staff.post("/api/v1/platform/models/training-sets", json={"task": TASK})
    assert built.status_code == 201, built.text
    ts = built.json()
    assert ts["train_count"] + ts["holdout_count"] == 20 and ts["holdout_count"] > 0
    raw, _ = await services.blobs.get(ts["train_key"])
    assert b"acme.test" not in raw and b"7946" not in raw and b"[email]" in raw
    assert orjson.loads(raw.splitlines()[0])["messages"][-1]["role"] == "assistant"

    bad = await staff.post(
        "/api/v1/platform/models",
        json={"task": TASK, "provider": "nowhere", "model": "x", "training_set_id": ts["id"]},
    )
    assert bad.status_code == 422
    ids = {}
    for name in ("junk", "good"):
        made = await staff.post(
            "/api/v1/platform/models",
            json={"task": TASK, "provider": "ours", "model": name, "training_set_id": ts["id"]},
        )
        assert made.status_code == 201, made.text
        ids[name] = made.json()["id"]
    assert (await staff.post(f"/api/v1/platform/models/{ids['good']}/promote")).status_code == 409  # unchecked
    for model_id in ids.values():
        assert (await staff.post(f"/api/v1/platform/models/{model_id}/evaluate")).status_code == 202
    await Worker(services).run_until_idle()
    junk = await staff.post(f"/api/v1/platform/models/{ids['junk']}/promote")
    assert junk.status_code == 409 and "0%" in junk.text
    good = await staff.post(f"/api/v1/platform/models/{ids['good']}/promote")
    assert good.status_code == 200 and good.json()["status"] == "live" and good.json()["pass_rate"] == 1.0

    req = ModelRequest(task=TASK, system="Write a short note.", messages=[ChatMessage("user", "hi")], cache=False)
    result = await services.gateway.run(bid, req)
    assert result.rung == "own" and result.provider == "ours"
    hard = await services.gateway.run(
        bid, ModelRequest(task=TASK, system="s", messages=[ChatMessage("user", "x")], cache=False, hard=True)
    )
    assert hard.rung != "own"  # hard jobs never go to a small model
    gates = (await staff.get("/api/v1/platform/stages")).json()["gates"]
    assert TASK in gates[4]["evidence"]["trained_tasks"]

    assert (await staff.post(f"/api/v1/platform/models/{ids['good']}/retire")).status_code == 204
    assert (await services.gateway.run(bid, req)).rung != "own"
