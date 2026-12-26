"""Blueprint gaps closed: one-step export, the change detector, forecast and check, the scorecard, the
professional desk, and the demand check with the entry rule."""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.brain import detector, forecasts
from projectx.spine.brain.models import Forecast
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.identity.models import User
from projectx.spine.jobs.models import Job
from projectx.spine.jobs.worker import Worker
from projectx.spine.memory.models import MemoryCase
from projectx.spine.notifications.models import Notification
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.policy.models import PolicySettings
from projectx.spine.twin.models import Contact
from tests.conftest import new_business, sign_up

register_action(
    ActionType(
        key="test.forecasted",
        module="gtm",
        title="Raise the price",
        description="t",
        default_level=Level.ASK_FIRST,
        max_level=Level.RUN_AND_TELL,
        reversible=True,
        undo="Put the old price back",
    )
)


@executor("test.forecasted")
async def _run(ctx: ExecutionContext) -> ExecutionResult:
    return ExecutionResult(data={"ok": True})


async def other_user(app: Any, name: str = "Someone Else") -> Any:
    """Each person needs their own browser: one shared client would carry the last sign-in's cookie."""
    import httpx

    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return await sign_up(c, name=name)


def b(business: dict[str, Any], path: str) -> str:
    return f"/api/v1/b/{business['id']}{path}"


# ---------------------------------------------------------------- export


async def test_one_step_export_has_everything_of_one_business_and_no_secrets(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    other = await new_business(founder)
    await founder.post(b(business, "/gtm/contacts"), json={"email": "mine@example.com", "stage": "lead"})
    await founder.post(b(other, "/gtm/contacts"), json={"email": "theirs@example.com", "stage": "lead"})
    res = await founder.get(b(business, "/export"))
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/zip" and "attachment" in res.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(res.content))
    names = set(z.namelist())
    assert {"manifest.json", "business.json", "tables/ledger_events.jsonl", "tables/contacts.jsonl"} <= names
    assert not [n for n in names if "vault_secrets" in n or "vault_keys" in n]
    contacts = z.read("tables/contacts.jsonl").decode()
    assert "mine@example.com" in contacts and "theirs@example.com" not in contacts
    manifest = json.loads(z.read("manifest.json"))
    assert manifest["tables"]["contacts"] == 1 and "vault_secrets" in manifest["left_out"]
    teammate = await other_user(app)
    assert (await teammate.get(b(business, "/export"))).status_code in (403, 404)


# ---------------------------------------------------------------- change detector


def test_the_statistics_tell_a_shift_from_chance() -> None:
    assert detector.poisson_tail(10, 10.0) > 0.4
    assert detector.poisson_tail(30, 10.0) < 1e-5 and detector.poisson_tail(0, 10.0) < 1e-4
    from datetime import date

    today = date(2026, 11, 30)
    steady = [today - timedelta(days=d) for d in range(0, 98, 1) if d % 2 == 0]  # one lead every other day
    started = today - timedelta(weeks=20)
    assert detector.count_reading("leads", "gtm", "Leads", steady, today, started).status == "normal"
    dried = [d for d in steady if (today - d).days >= 14]  # nothing in the last two weeks
    shifted = detector.count_reading("leads", "gtm", "Leads", dried, today, started)
    assert shifted.status == "shifted" and shifted.recent == 0 and "down" in shifted.sentence()
    assert detector.count_reading("leads", "gtm", "Leads", steady, today, today - timedelta(weeks=3)).status == "thin"
    assert detector.spread_reading("x", "finance", "X", [40, 45], [10, 11, 9, 12, 10, 11, 10]).status == "shifted"


async def test_a_shift_lowers_autonomy_tells_the_founder_and_replans_once(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow()
    async with services.db.tenant(bid) as s:
        from projectx.spine.tenancy.models import Business

        await s.execute(update(Business).where(Business.id == bid).values(created_at=now - timedelta(weeks=20)))
        for day in range(15, 98):  # steady enquiries for months, then nothing for two weeks
            s.add(Contact(business_id=bid, stage="lead", created_at=now - timedelta(days=day)))
    first = await detector.check(services, bid)
    assert first["new_shifts"] == {"gtm": ["leads"]}, first
    async with services.db.tenant(bid) as s:
        policy = await s.get(PolicySettings, bid)
        assert policy is not None and "gtm" in policy.degraded_modules
        notes = (await s.execute(select(Notification).where(Notification.kind == "brain.conditions_changed"))).scalars()
        note = next(iter(notes))
        assert "New enquiries a week is down" in note.body
    async with services.db.session() as s:
        replans = (
            (await s.execute(select(Job.payload).where(Job.business_id == bid, Job.kind == "spine.daily_cycle")))
            .scalars()
            .all()
        )
    assert any(p.get("reason") == "conditions changed" for p in replans)

    again = await detector.check(services, bid)
    assert again["new_shifts"] == {}  # said once, not every check
    drivers = (await founder.get(b(business, "/strategy/drivers"))).json()
    assert drivers["conditions_changed"] == ["gtm"] and drivers["half_life_weeks"] == 4.0
    view = (await founder.get(b(business, "/brain/conditions"))).json()
    assert "gtm" in view["careful_in"] and any(
        x["key"] == "leads" and x["status"] == "shifted" for x in view["signals"]
    )
    assert (await founder.post(b(business, "/brain/conditions/gtm/reviewed"))).status_code == 200
    assert (await founder.get(b(business, "/brain/conditions"))).json()["careful_in"] == {}


# ---------------------------------------------------------------- forecast and check


async def test_forecasts_are_registered_when_actions_run_and_checked_when_due(
    services: Services, founder: Any, business: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    bid = uuid.UUID(business["id"])
    value = {"now": 100.0}

    async def metric(session: Any, business_id: Any, name: str) -> float | None:
        return value["now"] if name == "gtm.revenue_minor" else None

    monkeypatch.setattr(forecasts, "read_metric", metric)
    ids = []
    for confidence, change in ((0.7, 10), (0.7, 10), (0.9, 20)):
        async with services.db.tenant(bid) as s:
            out = await propose(
                s,
                bid,
                Proposal(
                    action_type="test.forecasted",
                    title="Raise price",
                    forecast={
                        "metric": "gtm.revenue_minor",
                        "expect_change_pct": change,
                        "within_days": 30,
                        "confidence": confidence,
                    },
                ),
            )
            ids.append(out.decision_id)
        await founder.post(b(business, f"/decisions/{out.decision_id}/approve"), json={})
    async with services.db.tenant(bid) as s:
        await propose(
            s,
            bid,
            Proposal(
                action_type="test.forecasted",
                title="No metric",
                forecast={"metric": "nobody.reports", "expected": 5, "within_days": 9, "confidence": 0.5},
            ),
        )
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        rows = list((await s.execute(select(Forecast).order_by(Forecast.created_at))).scalars())
    assert [f.status for f in rows] == ["open", "open", "open"]
    assert sorted(f.expected for f in rows) == [110, 110, 120] and {f.baseline for f in rows} == {100}

    value["now"] = 108.0  # moved 80% of the promised 10%: a hit for the 10% ones, a miss for the 20% one
    later = utcnow() + timedelta(days=31)
    checked = await forecasts.check_due(services, bid, later)
    assert sorted(c["status"] for c in checked) == ["hit", "hit", "miss"]
    async with services.db.tenant(bid) as s:
        lesson = (await s.execute(select(MemoryCase).where(MemoryCase.kind == "forecast_miss"))).scalars().one()
    assert "it reached 108" in lesson.lesson
    record = (await founder.get(b(business, "/brain/forecasts"))).json()["track_record"]
    assert record["hit_rate"] == 0.67
    assert {x["said"]: x["came_true"] for x in record["buckets"]} == {0.7: 1.0, 0.9: 0.0}


def test_forecast_specs_and_judging() -> None:
    assert forecasts.parse({"metric": "m", "expected": 5, "within_days": 30, "confidence": 0.7}) is not None
    assert forecasts.parse({"metric": "m", "expected": 5, "within_days": 30}) is None  # no confidence: words only
    assert forecasts.parse({"metric": "m", "within_days": 30, "confidence": 0.5}) is None
    assert forecasts.judge(100, 110, 106) and not forecasts.judge(100, 110, 104)
    assert forecasts.judge(100, 90, 94) and not forecasts.judge(100, 90, 104)  # downward promises too
    assert forecasts.judge(100, 100, 103) and not forecasts.judge(100, 100, 120)


# ---------------------------------------------------------------- scorecard


async def test_the_scorecard_scores_each_department_from_its_records(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    now = utcnow()
    async with services.db.tenant(bid) as s:
        for status, edited in (
            ("executed", False),
            ("executed", True),
            ("executed", False),
            ("failed", False),
            ("rejected", False),
        ):
            out = await propose(s, bid, Proposal(action_type="test.forecasted", title=status))
            d = await s.get(Decision, out.decision_id)
            assert d is not None
            d.status, d.edited, d.decided_at = status, edited, now
    card = (await founder.get(b(business, "/brain/scorecard?weeks=2"))).json()
    gtm = next(m for m in card["modules"] if m["module"] == "gtm")
    assert gtm["actions"] == 5
    assert gtm["failures"] == 0.8 and gtm["throughput"] == 0.75 and gtm["money"] == 1.0
    assert gtm["score"] == round(0.5 * 0.8 + 0.25 * 1.0 + 0.25 * 0.75, 3)
    assert gtm["override_rate"] == 0.4  # one edited and one rejected, of five decided
    assert len(gtm["weeks"]) == 1 and card["weights"]["failures"] == 0.5


# ---------------------------------------------------------------- professional desk


async def test_the_professional_handshake_from_trigger_to_learning(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine.tenancy.models import Business

    bid = uuid.UUID(business["id"])
    async with services.db.session() as s:  # professionals are licensed per country
        await s.execute(update(Business).where(Business.id == bid).values(country="IN"))
    await founder.put(b(business, "/desk/settings"), json={"require": {"finance.file_tax": "tax"}})
    async with services.db.tenant(bid) as s:
        out = await propose(
            s,
            bid,
            Proposal(
                action_type="finance.file_tax",
                title="File November GST",
                summary="GST payable 18,000.00",
                payload={"period": "2026-11"},
            ),
        )
    card = out.decision_id
    blocked = await founder.post(b(business, f"/decisions/{card}/approve"), json={})
    assert blocked.status_code == 409 and blocked.json()["code"] == "needs_professional"

    sent = await founder.post(
        b(business, "/desk/requests"),
        json={
            "tier": 1,
            "kind": "tax",
            "title": "Review November GST",
            "decision_id": str(card),
            "questions": ["Is the input credit on the laptop allowed?"],
        },
    )
    assert sent.status_code == 201, sent.text
    request_id = sent.json()["id"]
    assert sent.json()["packet"]["action"]["type"] == "finance.file_tax"

    pro = await other_user(app, "Meera CA")
    profile = await pro.put(
        "/api/v1/desk/profile",
        json={
            "name": "Meera Iyer",
            "kind": "tax",
            "licence_no": "ICAI-123456",
            "country": "IN",
        },
    )
    assert profile.json()["status"] == "pending"
    assert (await pro.get("/api/v1/desk/queue")).status_code == 403  # unverified: sees nothing
    staff = await other_user(app, "Staff")
    async with services.db.session() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(staff.user["id"])).values(is_staff=True))
    assert (await pro.post(f"/api/v1/desk/professionals/{profile.json()['id']}/verify")).status_code == 403
    assert (await staff.post(f"/api/v1/desk/professionals/{profile.json()['id']}/verify")).status_code == 200

    q = await pro.get("/api/v1/desk/queue")
    assert q.status_code == 200, q.text
    queue = q.json()["items"]
    item = next(q for q in queue if q["request_id"] == request_id)
    # no case text: only what kind of work it is, and which money a quote for it is written in
    assert set(item) == {"request_id", "business_id", "kind", "tier", "tier_name", "waiting_since", "currency"}
    case = f"/api/v1/desk/cases/{business['id']}/{request_id}"
    assert (await pro.get(case)).status_code == 404  # not before accepting
    accepted = await pro.post(f"{case}/accept")
    assert accepted.status_code == 200 and accepted.json()["status"] == "accepted", accepted.text
    rival = await other_user(app, "Rival")
    await rival.put(
        "/api/v1/desk/profile",
        json={"name": "Rival", "kind": "tax", "licence_no": "X-1", "country": profile.json()["country"]},
    )
    async with services.db.session() as s:
        from projectx.spine.desk.models import Professional

        await s.execute(update(Professional).where(Professional.name == "Rival").values(status="verified"))
    assert (await rival.post(f"{case}/accept")).status_code == 409

    await pro.post(
        f"{case}/work",
        json={"note": "Laptop credit is allowed; corrected the payable.", "draft": "GST payable 16,200.00"},
    )
    assert (await pro.post(f"{case}/sign-off", json={"confirm": False})).status_code == 422
    signed = await pro.post(f"{case}/sign-off", json={"confirm": True, "note": "Reviewed."})
    assert signed.json()["signer_licence"] == "ICAI-123456" and signed.json()["final"] == "GST payable 16,200.00"

    approved = await founder.post(b(business, f"/decisions/{card}/approve"), json={})
    assert approved.status_code == 200, approved.text
    async with services.db.tenant(bid) as s:
        lesson = (await s.execute(select(MemoryCase).where(MemoryCase.kind == "professional_edit"))).scalars().one()
    assert "Laptop credit is allowed" in lesson.lesson
    rated = await founder.post(b(business, f"/desk/requests/{request_id}/rate"), json={"stars": 5})
    assert rated.json()["rating"] == 5
    assert (await pro.get("/api/v1/desk/profile")).json()["rating"] == 5.0


# ---------------------------------------------------------------- demand check and entry rule


async def test_a_demand_check_passes_on_signups_and_conversations(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.modules.gtm.models import LandingPage

    bid = uuid.UUID(business["id"])
    assert (await founder.get(b(business, "/strategy/entry"))).json()["admitted"] is False
    async with services.db.tenant(bid) as s:
        page = LandingPage(
            business_id=bid, slug=f"idea-{uuid.uuid4().hex[:4]}", title="AI bookkeeping", views=400, submissions=60
        )
        s.add(page)
        await s.flush()
        page_id = page.id
    res = await founder.post(
        b(business, "/strategy/demand-checks"),
        json={
            "idea": "Bookkeeping run by AI",
            "promise": "Books closed by the 3rd",
            "landing_page_id": str(page_id),
            "target_signups": 100,
            "target_conversations": 2,
        },
    )
    assert res.status_code == 201, res.text
    check = res.json()["id"]
    view = (await founder.get(b(business, f"/strategy/demand-checks/{check}"))).json()
    assert view["status"] == "running" and view["progress"]["signups_needed"] == 40
    async with services.db.tenant(bid) as s:
        await s.execute(update(LandingPage).where(LandingPage.id == page_id).values(submissions=120))
    url = b(business, f"/strategy/demand-checks/{check}/conversations")
    await founder.post(url, json={"who": "Agency owner", "outcome": "not_interested"})
    await founder.post(url, json={"who": "Consultant", "outcome": "interested"})
    done = (await founder.post(url, json={"who": "Coach", "outcome": "committed", "note": "Will pay 49"})).json()
    assert done["status"] == "passed" and done["result"]["conversations"] == 2
    assert (await founder.post(url, json={"who": "Late", "outcome": "interested"})).status_code == 422
    entry = (await founder.get(b(business, "/strategy/entry"))).json()
    assert entry["admitted"] is True and entry["demand_checks_passed"] == 1


# ---------------------------------------------------------------- step and money limits per task


async def test_a_task_stops_and_asks_at_its_step_limit(
    settings: Any, services: Services, business: dict[str, Any]
) -> None:
    from pydantic import BaseModel as Model

    from projectx.kernel.tasks import current_task
    from projectx.spine.gateway.contracts import ChatMessage, ModelRequest, TaskLimitReached
    from projectx.spine.gateway.gateway import ModelGateway

    class Line(Model):
        text: str

    bid = uuid.UUID(business["id"])
    gw = ModelGateway(settings.model_copy(update={"llm_task_max_steps": 3}), services.db)
    task = uuid.uuid4()

    def ask() -> ModelRequest:
        return ModelRequest(
            task="test.loop",
            system="s",
            messages=[ChatMessage("user", uuid.uuid4().hex)],
            output_schema=Line,
            cache=False,
        )

    token = current_task.set(task)
    try:
        for _ in range(3):
            await gw.run(bid, ask())
        for _ in range(2):  # stopped, and asked once, not every time
            with pytest.raises(TaskLimitReached):
                await gw.run(bid, ask())
    finally:
        current_task.reset(token)
    await gw.run(bid, ask())  # another task is unaffected
    async with services.db.tenant(bid) as s:
        notes = list((await s.execute(select(Notification).where(Notification.kind == "task.limit_reached"))).scalars())
    assert len(notes) == 1 and "3 model steps" in notes[0].body


# ---------------------------------------------------------------- the coach


async def test_the_coach_writes_the_week_from_the_records(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    quiet = (await founder.get(b(business, "/brain/coach"))).json()
    assert quiet["lines"] == ["A quiet week: nothing scored, shifted or came due."]
    async with services.db.tenant(bid) as s:
        for _ in range(2):
            out = await propose(s, bid, Proposal(action_type="test.forecasted", title="Salesy price post"))
            await s.flush()
            d = await s.get(Decision, out.decision_id)
            assert d is not None
            d.status, d.reason_code, d.decided_at = "rejected", "too_salesy", utcnow()
        out = await propose(s, bid, Proposal(action_type="test.forecasted", title="Fine"))
        d = await s.get(Decision, out.decision_id)
        assert d is not None
        d.status, d.decided_at = "executed", utcnow()
    week = (await founder.get(b(business, "/brain/coach"))).json()
    assert any("You turned down 2 cards, mostly as too salesy." in line for line in week["lines"]), week
    assert any("lesson" in m for m in week["meaning"])
    assert "Best run this week: Marketing and sales" in week["body"]


# ---------------------------------------------------------------- the practice company


async def test_a_practice_company_runs_with_failures_and_the_gate_reads_the_records(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    from projectx.spine import practice
    from projectx.spine.integrations.mailing import sender_for
    from projectx.spine.tenancy.models import Business

    bid = uuid.UUID(business["id"])
    real = await founder.put(b(business, "/practice"), json={"level": 0.3})
    assert real.status_code == 422 and real.json()["code"] == "not_practice"  # never on a real business
    async with services.db.session() as s:
        await s.execute(update(Business).where(Business.id == bid).values(practice_mode=True))
    for i in range(40):
        await founder.post(
            b(business, "/gtm/contacts"), json={"email": f"p{i}-{uuid.uuid4().hex[:4]}@example.com", "stage": "lead"}
        )
    assert (await founder.put(b(business, "/practice"), json={"level": 0.2})).status_code == 422  # not a level
    res = await founder.put(b(business, "/practice"), json={"level": 0.3, "seed": 7})
    broken = res.json()["broken"]["contacts_without_email"]
    assert 5 <= broken <= 20, broken  # about 30% of 40

    sender = await sender_for(services, bid)
    outcomes = []
    for _ in range(60):
        try:
            await sender.send(to="x@example.com", subject="s", html="h", text="t")
            outcomes.append("sent")
        except practice.PracticeOutage:
            outcomes.append("down")
    assert 8 <= outcomes.count("down") <= 32  # the mail server is down about 30% of the time
    other = await new_business(founder)  # a real business is never touched
    real_sender = await sender_for(services, uuid.UUID(other["id"]))
    for _ in range(20):
        await real_sender.send(to="x@example.com", subject="s", html="h", text="t")

    async with services.db.tenant(bid) as s:
        out = await propose(s, bid, Proposal(action_type="test.forecasted", title="Try a price"))
    await founder.post(b(business, f"/decisions/{out.decision_id}/approve"), json={})
    await Worker(services).run_until_idle()
    report = (await founder.get(b(business, "/practice/gate"))).json()
    assert report["practice_level"] == 0.3 and report["passed"] is True, report
    assert report["executed"] >= 1 and all(report["checks"].values())

    async with services.db.tenant(bid) as s:  # break a rule behind the gate's back: it must notice
        sneaky = await propose(s, bid, Proposal(action_type="test.forecasted", title="Ran with no record"))
        d = await s.get(Decision, sneaky.decision_id)
        assert d is not None
        d.status, d.decided_by = "executed", uuid.UUID(founder.user["id"])
    broken_gate = (await founder.get(b(business, "/practice/gate"))).json()
    assert broken_gate["passed"] is False and broken_gate["problems"]["unrecorded"] == [str(sneaky.decision_id)]


def test_a_malformed_webhook_timestamp_is_refused_not_a_crash() -> None:
    import base64

    from projectx.modules.gtm.crm.webhooks import verify_standard_webhook, verify_stripe

    assert verify_stripe(b"{}", "t=notanumber,v1=abc", "secret") is False
    assert verify_stripe(b"{}", "t=,v1=abc", "secret") is False
    secret = "whsec_" + base64.b64encode(b"k" * 16).decode()
    headers = {"webhook-id": "m1", "webhook-timestamp": "12abc", "webhook-signature": "v1,AAAA"}
    assert verify_standard_webhook(b"{}", headers, secret) is False
