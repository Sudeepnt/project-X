"""The overnight batch queue: deferred work waits for the business's quiet window, goes out as one provider batch at
half price where the provider has batches (one by one otherwise), and hands the answer to the named job."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import select

from projectx.kernel.errors import ValidationFailed
from projectx.services import Services
from projectx.spine import batch
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest, ProviderResponse
from projectx.spine.gateway.models import ModelCall
from projectx.spine.jobs.registry import JobContext, get_job, job
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business

SEEN: list[dict[str, Any]] = []


class Summary(BaseModel):
    headline: str


if get_job("test.batch_done") is None:

    @job("test.batch_done")
    async def _done(ctx: JobContext) -> None:
        async with ctx.services.db.tenant(ctx.require_business()) as s:
            item = await batch.answer(s, uuid.UUID(ctx.payload["batch_item_id"]))
            SEEN.append(
                {"tag": ctx.payload.get("tag"), "status": item.status, "text": item.text, "parsed": item.parsed}
            )


def _req(text: str, schema: type[BaseModel] | None = None) -> ModelRequest:
    return ModelRequest(
        task="test.summary",
        system="Summarise.",
        messages=[ChatMessage("user", text)],
        output_schema=schema,
        max_tokens=200,
    )


async def _biz(services: Services, bid: uuid.UUID) -> Business:
    async with services.db.tenant(bid) as s:
        b = await s.get(Business, bid)
        assert b is not None
        s.expunge(b)
        return b


async def test_deferred_work_waits_for_the_quiet_window_then_reaches_its_job(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    SEEN.clear()
    async with services.db.tenant(bid) as s:
        b = await s.get(Business, bid)
        assert b is not None
        with pytest.raises(ValidationFailed):
            await batch.defer(s, b, _req("x"), then="no.such.job")
        item = await batch.defer(s, b, _req("Quarterly notes"), then="test.batch_done", payload={"tag": "a"})
        run_after = item.run_after
    b = await _biz(services, bid)
    assert batch.in_window(b, run_after)
    outside = run_after - timedelta(hours=3)
    assert not batch.in_window(b, outside)
    assert (await batch.run_business(services, bid, outside))["ran"] == 0  # not yet
    inside = run_after + timedelta(minutes=30)
    assert (await batch.run_business(services, bid, inside))["ran"] == 1  # offline has no batches: one by one
    await Worker(services).run_until_idle()
    assert SEEN and SEEN[0]["tag"] == "a" and SEEN[0]["status"] == "done" and SEEN[0]["text"]


class FakeBatches:
    def __init__(self) -> None:
        self.submitted: list[list[tuple[str, str, ModelRequest]]] = []
        self.ready = False

    async def complete(self, *, model: str, req: ModelRequest) -> ProviderResponse:  # pragma: no cover - unused
        raise AssertionError("batched work must not run one by one")

    async def submit_batch(self, items: list[tuple[str, str, ModelRequest]]) -> str:
        self.submitted.append(items)
        return "batch_1"

    async def batch_results(self, batch_id: str) -> dict[str, ProviderResponse | str] | None:
        if not self.ready:
            return None
        ids = [cid for cid, _, _ in self.submitted[0]]
        return {
            ids[0]: ProviderResponse(
                text='{"headline": "Sales up"}', model="claude-haiku-5-5", input_tokens=1000, output_tokens=1000
            ),
            ids[1]: "errored",
        }


async def test_batches_go_out_together_at_half_price_and_a_failure_is_retried(
    services: Services, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    SEEN.clear()
    fake = FakeBatches()

    async def first_rung(business_id: uuid.UUID, req: ModelRequest) -> tuple[str, str, str, Any]:
        return "small", "fake", "claude-haiku-5-5", fake

    monkeypatch.setattr(services.gateway, "first_rung", first_rung)
    async with services.db.tenant(bid) as s:
        b = await s.get(Business, bid)
        assert b is not None
        one = await batch.defer(s, b, _req("first", Summary), then="test.batch_done", payload={"tag": "one"})
        two = await batch.defer(s, b, _req("second", Summary), then="test.batch_done", payload={"tag": "two"})
        when: datetime = one.run_after + timedelta(minutes=5)
        one_id, two_id = one.id, two.id
    first = await batch.run_business(services, bid, when)
    assert first["submitted"] == 2 and len(fake.submitted) == 1 and len(fake.submitted[0]) == 2
    assert (await batch.run_business(services, bid, when + timedelta(minutes=15)))["collected"] == 0  # processing
    fake.ready = True
    assert (await batch.run_business(services, bid, when + timedelta(minutes=30)))["collected"] == 2
    await Worker(services).run_until_idle()
    assert [x["tag"] for x in SEEN] == ["one"] and SEEN[0]["parsed"] == {"headline": "Sales up"}
    async with services.db.tenant(bid) as s:
        done = await s.get(batch.BatchItem, one_id)
        retry = await s.get(batch.BatchItem, two_id)
        assert done is not None and done.status == "done"
        assert retry is not None and retry.status == "queued" and retry.attempts == 1  # tried again next window
        calls = list((await s.execute(select(ModelCall).where(ModelCall.provider == "fake:batch"))).scalars())
        ok = next(c for c in calls if c.status == "ok")
        assert ok.cost_micro_usd == (1000 * 0.10 + 1000 * 0.50) // 2  # half the usual price


async def test_the_weekly_report_waits_for_the_night_when_batching_is_on(
    services: Services, business: dict[str, Any]
) -> None:
    from projectx.modules.gtm.models import Report
    from projectx.spine.jobs.queue import enqueue

    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        b = await s.get(Business, bid)
        assert b is not None
        b.settings = {**(b.settings or {}), "ai": {"overnight_batches": True}}
        await enqueue(s, "gtm.weekly_report", business_id=bid)
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        assert await s.scalar(select(Report).where(Report.business_id == bid)) is None  # not written yet
        item = await s.scalar(select(batch.BatchItem).where(batch.BatchItem.then_job == "gtm.weekly_report_finish"))
        assert item is not None and item.status == "queued"
        when = item.run_after + timedelta(minutes=5)
    assert (await batch.run_business(services, bid, when))["ran"] == 1
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        report = await s.scalar(select(Report).where(Report.business_id == bid))
        assert report is not None and report.narrative and "{{" not in report.narrative
