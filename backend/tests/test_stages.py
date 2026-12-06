"""The build sequence's gates and Company Zero's pass mark, read from the records; the platform's own numbers."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from projectx.kernel.time import utcnow
from projectx.modules.finance import books
from projectx.services import Services
from projectx.spine.incidents import report
from projectx.spine.stages import _months_back, pass_mark
from projectx.spine.tenancy.models import Business
from tests.test_village import _staff


async def test_staff_see_the_gates_and_company_zero_moves_past_stage_0(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    assert (await founder.get("/api/v1/platform/stages")).status_code == 403
    staff = await _staff(app, services)
    before = (await staff.get("/api/v1/platform/stages")).json()
    assert [g["stage"] for g in before["gates"]] == list(range(7))
    assert before["current_stage"] == 0 and before["gates"][0]["proof"]["company_zero_named"] is False

    assert (await staff.put("/api/v1/platform/facts/anything", json={"value": "x"})).status_code == 422
    set_zero = await staff.put("/api/v1/platform/facts/company_zero", json={"value": business["id"]})
    assert set_zero.status_code == 200
    after = (await staff.get("/api/v1/platform/stages")).json()
    assert after["gates"][0]["passed"] is True, after["gates"][0]  # a clean practice record
    assert after["current_stage"] == 1  # one closed loop is what's being built now
    assert after["gates"][1]["proof"]["content_sponsor_and_billing_loops_closed"] is False
    assert after["company_zero"]["pass_mark"]["passed"] is False

    numbers = await staff.get("/api/v1/platform/numbers")
    assert numbers.status_code == 200, numbers.text
    assert set(numbers.json()) >= {"revenue", "compute_usd_this_month", "gross_margin_usd", "churn_30d"}
    assert numbers.json()["businesses"]["active"] >= 1


async def test_the_pass_mark_needs_three_profitable_months_and_no_rescues(
    services: Services, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow()
    async with services.db.tenant(bid) as s:
        biz = await s.get(Business, bid)
        assert biz is not None
        await books.setup(s, biz)
        for i, (start, _end) in enumerate(_months_back(now.date(), 3)):
            await books.post(
                s,
                bid,
                entry_date=start + timedelta(days=3),
                memo="Sponsor paid",
                source=("test", uuid.uuid4(), f"m{i}"),
                currency="USD",
                lines=[(books.CASH, 50_000, 0), (books.REVENUE, 0, 50_000)],
            )
        mark = await pass_mark(s, bid, now)
        assert mark["checks"]["three_profitable_months_in_a_row"] is True
        assert mark["checks"]["founder_time_under_20_minutes_a_day"] is True
        assert mark["checks"]["no_rescues"] is True
        assert mark["checks"]["every_loop_closed"] is False  # nothing proven yet: not passed
        await report(s, bid, uuid.uuid4(), title="Fixed a filing by hand", module="finance", severity=1, rescued=True)
        mark = await pass_mark(s, bid, now)
        assert mark["checks"]["no_rescues"] is False and mark["rescues_90d"] == {"finance": 1}
