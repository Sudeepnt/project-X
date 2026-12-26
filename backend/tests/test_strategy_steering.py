"""Strategy: a price suggestion read from closed deals, a price test that splits proposals and turns a winning price
into a change that asks first, and the quarterly board pack sent to the board on a yes."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from projectx.modules.strategy import steering
from projectx.services import Services
from projectx.spine.jobs.worker import Worker
from projectx.spine.tenancy.models import Business
from tests.test_gtm_sales import _approve, _deal, g_, s_


def st(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}/strategy{path}"


async def _close(founder: Any, business: dict[str, Any], deal_id: str, won: bool) -> None:
    body: dict[str, Any] = {"stage_key": "advertiser"} if won else {"stage_key": "lost", "lost_reason": "Too expensive"}
    assert (await founder.patch(g_(business, f"/deals/{deal_id}"), json=body)).status_code == 200


async def test_price_suggestion_waits_then_reads_closed_deals(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    assert (await founder.get(st(business, "/pricing/suggestion"))).json()["move"] == "wait"
    for i, won in enumerate([False, False, True, True, True, True, True, True]):
        _, d = await _deal(services, founder, business, value=50_000 + 10_000 * i)
        await _close(founder, business, d, won)
    s = (await founder.get(st(business, "/pricing/suggestion"))).json()
    assert s["move"] == "raise" and s["by_bp"] == 1000 and s["deals"] == 8  # dearest deals win as often


async def test_a_price_test_splits_proposals_and_a_winner_becomes_a_change(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        biz.settings = {**(biz.settings or {}), "sales": {"price_book": {"Retainer": 100_000}}}
    t = await founder.post(
        st(business, "/pricing/tests"), json={"line": "Retainer", "test_minor": 130_000, "min_deals": 1}
    )
    assert t.status_code == 201, t.text
    arms: dict[int, str] = {}
    for _ in range(20):
        _, d = await _deal(services, founder, business, value=0)
        await founder.post(s_(business, f"/deals/{d}/proposal"), json={"lines": [{"description": "Retainer"}]})
        async with services.db.tenant(bid) as s:
            arm = await s.scalar(select(steering.PriceArm).where(steering.PriceArm.deal_id == uuid.UUID(d)))
            assert arm is not None
            arms.setdefault(arm.unit_minor, d)
        if len(arms) == 2:
            break
    assert set(arms) == {100_000, 130_000}
    await _close(founder, business, arms[100_000], won=False)
    await _close(founder, business, arms[130_000], won=True)
    await Worker(services).run_until_idle()
    test = (await founder.get(st(business, "/pricing/tests"))).json()["items"][0]
    assert test["status"] == "done" and test["result"]["winner"] == "test" and test["decision_id"]
    await _approve(founder, business, test["decision_id"])
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        assert biz.settings["sales"]["price_book"]["Retainer"] == 130_000


async def test_board_pack_is_built_once_and_sent_on_a_yes(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        biz.settings = {**(biz.settings or {}), "strategy": {"board_emails": ["chair@board.example"]}}
    p = await founder.post(st(business, "/board-packs"), json={"period": "2026-Q3"})
    assert p.status_code == 201, p.text
    titles = [x["title"] for x in p.json()["sections"]]
    assert titles[0] == "The three numbers" and "Decisions waiting" in titles and "Forecast against actual" in titles
    assert (await founder.post(st(business, "/board-packs"), json={"period": "2026-Q3"})).status_code == 409
    text = await founder.get(st(business, "/board-packs/2026-Q3/text"))
    assert text.text.startswith("# ") and "## Top risks" in text.text
    before = len(services.sent_emails)  # type: ignore[attr-defined]
    await _approve(founder, business, p.json()["decision_id"])
    await Worker(services).run_until_idle()
    mails = [m for m in services.sent_emails[before:] if m["to"] == "chair@board.example"]  # type: ignore[attr-defined]
    assert len(mails) == 1 and "board report for July to September 2026" in mails[0]["subject"]
    assert (await founder.get(st(business, "/board-packs"))).json()["items"][0]["status"] == "sent"


def test_quarter_helpers() -> None:
    from datetime import date

    assert steering.quarter_of(date(2026, 11, 3)) == "2026-Q4"
    assert steering.quarter_bounds("2026-Q4") == (date(2026, 10, 1), date(2026, 12, 31))
    assert steering.quarter_bounds("2026-Q1") == (date(2026, 1, 1), date(2026, 3, 31))
