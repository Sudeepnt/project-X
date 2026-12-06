"""Tracing: one task's model calls, ledger events and decision cards come back as one ordered trace, a logged
model step replays through the gateway, and the optional Langfuse export sends no prompts unless allowed."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine import tracing
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest
from projectx.spine.jobs.queue import enqueue
from projectx.spine.jobs.registry import JobContext, job
from projectx.spine.jobs.worker import Worker
from tests.test_blueprint_gaps import b


@job("test.traced_task", max_attempts=1)
async def _traced(ctx: JobContext) -> dict[str, Any]:
    bid = ctx.require_business()
    await ctx.services.gateway.run(
        bid,
        ModelRequest(
            task="test.write_note",
            system="Write one line.",
            messages=[ChatMessage("user", "A note about the weekly numbers")],
            cache=False,
        ),
    )
    async with ctx.services.db.tenant(bid) as s:
        await propose(s, bid, Proposal(action_type="test.forecasted", title="Raise the price 5%"))
    return {"ok": True}


async def _run_traced(services: Services, bid: uuid.UUID) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        job_id = await enqueue(s, "test.traced_task", {}, business_id=bid)
    assert job_id is not None
    await Worker(services).run_until_idle()
    return job_id


async def test_a_task_comes_back_as_one_trace_and_a_model_step_replays(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    job_id = await _run_traced(services, bid)

    listed = (await founder.get(b(business, "/traces"))).json()["items"]
    row = next(i for i in listed if i["trace_id"] == str(job_id))
    assert row["task"] == "test.traced_task" and row["status"] == "succeeded" and row["model_calls"] == 1

    t = (await founder.get(b(business, f"/traces/{job_id}"))).json()
    kinds = [s["kind"] for s in t["steps"]]
    assert {"model", "event", "decision"} <= set(kinds), kinds
    assert any(s["kind"] == "event" and s["name"] == "spine.action.proposed" for s in t["steps"])
    model = next(s for s in t["steps"] if s["kind"] == "model")
    assert model["name"] == "test.write_note" and model["replayable"] is True
    assert [s["at"] for s in t["steps"]] == sorted(s["at"] for s in t["steps"])

    again = await founder.post(b(business, f"/traces/calls/{model['id']}/replay"))
    assert again.status_code == 200, again.text
    out = again.json()
    assert out["same"] is True and out["original"] == out["replay"]  # the offline model is deterministic
    assert (await founder.get(b(business, f"/traces/{uuid.uuid4()}"))).status_code == 404


async def test_the_langfuse_export_is_off_by_default_and_sends_no_prompts_unless_allowed(
    services: Services, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    await _run_traced(services, bid)
    assert await tracing.export(services, utcnow()) == 0  # not configured: nothing leaves

    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append({"auth": request.headers["Authorization"], "body": json.loads(request.content)})
        return httpx.Response(207, json={"successes": [], "errors": []})

    from pydantic import SecretStr

    monkeypatch.setattr(services.settings, "langfuse_host", "https://traces.example.test")
    monkeypatch.setattr(services.settings, "langfuse_public_key", SecretStr("pk-1"))
    monkeypatch.setattr(services.settings, "langfuse_secret_key", SecretStr("sk-1"))
    now = utcnow() + timedelta(seconds=1)
    n = await tracing.export(services, now, transport=httpx.MockTransport(handler))
    assert n >= 1 and sent and sent[0]["auth"].startswith("Basic ")
    batch = [e for req in sent for e in req["body"]["batch"]]
    gens = [e["body"] for e in batch if e["type"] == "generation-create" and e["body"]["name"] == "test.write_note"]
    assert gens and "input" not in gens[0] and "output" not in gens[0]
    assert {e["type"] for e in batch} == {"trace-create", "generation-create"}

    sent.clear()
    assert await tracing.export(services, now, transport=httpx.MockTransport(handler)) == 0  # the cursor moved
    assert sent == []
