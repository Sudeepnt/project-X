"""The second look: important work is also read by a different model, never the one that wrote it; a failed look climbs
to a stronger model like a failed verifier; no other model, or an unreadable answer, shows as skipped, not passed."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select

from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.gateway.contracts import ChatMessage, ModelRequest, ProviderResponse
from projectx.spine.gateway.gateway import ModelGateway
from projectx.spine.gateway.models import ModelCall

RULES = "The headline must not promise a refund."
OK = '{"headline": "Hello", "score": 1.0}'
PASS = '{"passed": true, "reason": ""}'
FAIL = '{"passed": false, "reason": "It promises a refund"}'


class Headline(BaseModel):
    headline: str
    score: float


class Scripted:
    """Answers per model from a queue; the last answer repeats. Remembers which model saw which call."""

    def __init__(self, name: str, script: dict[str, list[str]]) -> None:
        self.name, self.script, self.calls = name, script, []

    async def complete(self, *, model: str, req: ModelRequest) -> ProviderResponse:
        self.calls.append((model, req.task))
        queue = self.script[model]
        text = queue.pop(0) if len(queue) > 1 else queue[0]
        return ProviderResponse(text=text, model=model, input_tokens=500, output_tokens=100)


def _gw(settings: Settings, services: Services, provider: Scripted) -> ModelGateway:
    s = settings.model_copy(update={"llm_small": "fake:small", "llm_mid": "fake:mid", "llm_frontier": "fake:big"})
    return ModelGateway(s, services.db, providers={"fake": provider})  # type: ignore[dict-item]


def _req(**kw: Any) -> ModelRequest:
    return ModelRequest(
        task="test.answer",
        system="Write a headline.",
        messages=[ChatMessage("user", f"x {uuid.uuid4()}")],
        output_schema=Headline,
        second_look=RULES,
        **kw,
    )


async def test_a_different_model_checks_and_passes(
    settings: Settings, services: Services, business: dict[str, Any]
) -> None:
    p = Scripted("fake", {"small": [OK], "mid": [PASS], "big": [PASS]})
    out = await _gw(settings, services, p).run(uuid.UUID(business["id"]), _req())
    assert out.model == "small" and out.second_look == {"checked_by": "fake:big", "passed": True, "reason": ""}
    assert p.calls == [("small", "test.answer"), ("big", "test.answer.second_look")]


async def test_a_failed_look_climbs_and_the_new_answer_is_checked_by_another_model(
    settings: Settings, services: Services, business: dict[str, Any]
) -> None:
    p = Scripted("fake", {"small": [OK], "mid": [OK], "big": [FAIL, PASS]})
    bid = uuid.UUID(business["id"])
    out = await _gw(settings, services, p).run(bid, _req())
    assert out.model == "mid" and out.second_look is not None and out.second_look["passed"] is True
    assert [m for m, _ in p.calls] == ["small", "big", "mid", "big"]
    async with services.db.tenant(bid) as s:
        statuses = [
            (c.model, c.status)
            for c in (
                await s.execute(
                    select(ModelCall).where(ModelCall.task.like("test.answer%")).order_by(ModelCall.created_at)
                )
            ).scalars()
        ]
    assert ("small", "second_look_failed") in statuses and ("mid", "ok") in statuses


async def test_the_checker_is_never_the_model_that_wrote_it(
    settings: Settings, services: Services, business: dict[str, Any]
) -> None:
    p = Scripted("fake", {"small": [PASS], "mid": [PASS], "big": [OK]})
    out = await _gw(settings, services, p).run(uuid.UUID(business["id"]), _req(rung="frontier"))
    assert out.model == "big" and out.second_look is not None and out.second_look["checked_by"] == "fake:mid"


async def test_unreadable_checkers_are_skipped_then_the_next_one_tries(
    settings: Settings, services: Services, business: dict[str, Any]
) -> None:
    p = Scripted("fake", {"small": [OK], "mid": [PASS], "big": ["not json at all"]})
    out = await _gw(settings, services, p).run(uuid.UUID(business["id"]), _req())
    assert out.second_look is not None and out.second_look["checked_by"] == "fake:mid"
    q = Scripted("fake", {"small": [OK], "mid": ["???"], "big": ["???"]})
    out = await _gw(settings, services, q).run(uuid.UUID(business["id"]), _req())
    assert out.second_look is not None and out.second_look["checked_by"] is None and "skipped" in out.second_look


async def test_with_no_other_model_the_work_is_marked_not_independently_checked(
    services: Services, business: dict[str, Any]
) -> None:
    out = await services.gateway.run(uuid.UUID(business["id"]), _req())
    assert out.provider == "offline" and out.second_look is not None
    assert out.second_look["checked_by"] is None and "no other model" in out.second_look["skipped"]
    plain = ModelRequest(task="test.plain", system="s", messages=[ChatMessage("user", "hi")], output_schema=Headline)
    assert (await services.gateway.run(uuid.UUID(business["id"]), plain)).second_look is None  # only when asked
