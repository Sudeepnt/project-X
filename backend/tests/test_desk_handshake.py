"""The professional handshake, end to end: rules that send a case by themselves, quotes the founder accepts,
missed response times, managed engagements (tier 2), professionals proposing work, proof on hand-back, and the
platform's own fee kept apart from the professional's."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.desk import service as desk
from projectx.spine.desk.models import DeskQueueItem, DeskRequest, PlatformCharge, Professional
from projectx.spine.jobs.worker import Worker
from projectx.spine.notifications.models import Notification
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business
from tests.conftest import new_business
from tests.test_blueprint_gaps import b, other_user

register_action(
    ActionType(
        key="test.pay_vendor",
        module="finance",
        title="Pay a vendor",
        description="t",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
        moves_money=True,
    )
)


@executor("test.pay_vendor")
async def _pay(ctx: ExecutionContext) -> ExecutionResult:
    return ExecutionResult(data={"paid": True, "bank_ref": "UTR123"}, external_ref="UTR123")


async def _setup(services: Services, founder: Any, country: str = "IN") -> tuple[dict[str, Any], uuid.UUID]:
    business = await new_business(founder)
    bid = uuid.UUID(business["id"])
    async with services.db.session() as s:
        await s.execute(update(Business).where(Business.id == bid).values(country=country))
    return business, bid


async def _professional(app: Any, services: Services, kind: str, country: str = "IN", hours: int = 24) -> Any:
    pro = await other_user(app, f"Pro {kind}")
    res = await pro.put(
        "/api/v1/desk/profile",
        json={
            "name": f"Pro {uuid.uuid4().hex[:4]}",
            "kind": kind,
            "licence_no": f"LIC-{uuid.uuid4().hex[:6]}",
            "country": country,
            "response_hours": hours,
        },
    )
    assert res.status_code == 200, res.text
    async with services.db.session() as s:
        await s.execute(
            update(Professional).where(Professional.id == uuid.UUID(res.json()["id"])).values(status="verified")
        )
    pro.profile = res.json()
    return pro


async def _pay_card(services: Services, bid: uuid.UUID, amount: int, confidence: float | None = None) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        out = await propose(
            s,
            bid,
            Proposal(
                action_type="test.pay_vendor",
                title=f"Pay the printer {amount}",
                summary="Invoice 42",
                amount_minor=amount,
                currency="INR",
                forecast={"metric": "x", "expected": 1, "within_days": 30, "confidence": confidence}
                if confidence
                else None,
            ),
        )
    assert out.decision_id is not None
    return out.decision_id


async def _desk_request_for(services: Services, bid: uuid.UUID, decision_id: uuid.UUID) -> DeskRequest | None:
    async with services.db.tenant(bid) as s:
        return await s.scalar(select(DeskRequest).where(DeskRequest.decision_id == decision_id))


async def test_rules_send_big_or_unsure_actions_to_the_desk_by_themselves(
    services: Services, app: Any, founder: Any
) -> None:
    business, bid = await _setup(services, founder)
    put = await founder.put(
        b(business, "/desk/settings"), json={"amount_over_minor": 1_000_000, "confidence_below": 0.6}
    )
    assert put.status_code == 200 and put.json()["amount_over_minor"] == 1_000_000, put.text

    small = await _pay_card(services, bid, 50_000)
    assert await _desk_request_for(services, bid, small) is None  # under the line: no professional

    big = await _pay_card(services, bid, 2_000_000)
    r = await _desk_request_for(services, bid, big)
    assert r is not None and r.trigger == "amount" and r.kind == "accounting" and r.tier == 1
    assert r.packet["action"]["amount_minor"] == 2_000_000
    held = await founder.post(b(business, f"/decisions/{big}/approve"), json={})
    assert held.status_code == 409 and held.json()["code"] == "needs_professional"

    unsure = await _pay_card(services, bid, 60_000, confidence=0.4)
    r2 = await _desk_request_for(services, bid, unsure)
    assert r2 is not None and r2.trigger == "low_confidence" and "40%" in r2.packet["questions"][0]

    # The founder is the pilot: withdrawing the desk request lets them decide alone.
    assert (await founder.post(b(business, f"/desk/requests/{r2.id}/cancel"))).status_code == 200
    assert (await founder.post(b(business, f"/decisions/{unsure}/approve"), json={})).status_code == 200


async def test_a_quote_waits_for_the_founder_and_a_missed_promise_goes_back_to_the_queue(
    services: Services, app: Any, founder: Any
) -> None:
    business, bid = await _setup(services, founder)
    sent = await founder.post(b(business, "/desk/requests"), json={"tier": 1, "kind": "legal", "title": "Read the NDA"})
    rid = sent.json()["id"]
    pro = await _professional(app, services, "legal")
    case = f"/api/v1/desk/cases/{business['id']}/{rid}"

    quoted = await pro.post(f"{case}/accept", json={"quote_minor": 300_000, "quote_note": "Flat fee"})
    assert quoted.status_code == 200 and quoted.json()["status"] == "quoted", quoted.text
    assert (await pro.post(f"{case}/work", json={"note": "early"})).status_code == 409  # not before the yes
    declined = await founder.post(b(business, f"/desk/requests/{rid}/quote"), json={"accept": False})
    assert declined.json()["status"] == "open" and declined.json()["quote"] is None
    async with services.db.session() as s:
        assert (await s.get(DeskQueueItem, uuid.UUID(rid))).status == "open"  # type: ignore[union-attr]

    other = await _professional(app, services, "legal", hours=24)
    again = await other.post(f"{case}/accept", json={"quote_minor": 200_000})
    assert again.json()["quote"]["amount_minor"] == 200_000 and again.json()["quote"]["currency"] == "INR"
    started = await founder.post(b(business, f"/desk/requests/{rid}/quote"), json={"accept": True})
    assert started.json()["status"] == "accepted" and started.json()["respond_by"], started.text
    mine = (await other.get("/api/v1/desk/cases")).json()["items"]
    assert any(c["request_id"] == rid and c["respond_by"] for c in mine)

    # The promised time passes with no answer: the case goes back, the miss counts, the founder is told.
    out = await desk.sweep(services, utcnow() + timedelta(hours=25))
    assert out["lapsed"] >= 1
    view = (await founder.get(b(business, f"/desk/requests/{rid}"))).json()
    assert view["status"] == "open" and view["professional"] is None
    assert (await other.get("/api/v1/desk/profile")).json()["missed_response_times"] == 1
    assert any(i["request_id"] == rid for i in (await pro.get("/api/v1/desk/queue")).json()["items"])
    async with services.db.tenant(bid) as s:
        kinds = set((await s.execute(select(Notification.kind))).scalars())
    assert {"desk.quoted", "desk.lapsed"} <= kinds


async def test_a_managed_professional_owns_a_pack_gets_cases_directly_and_proposes_signed_work(
    services: Services, app: Any, founder: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services.settings, "desk_fee_managed_usd_cents", 2500)
    business, bid = await _setup(services, founder)
    assert (
        await founder.post(b(business, "/desk/requests"), json={"tier": 2, "kind": "accounting", "title": "Books"})
    ).status_code == 422  # a managed engagement names its pack
    no_fee = await founder.post(
        b(business, "/desk/requests"),
        json={"tier": 2, "kind": "accounting", "title": "Monthly books", "pack": "finance.books"},
    )
    assert no_fee.status_code == 422 and no_fee.json()["code"] == "confirm_cost"
    eng = await founder.post(
        b(business, "/desk/requests"),
        json={
            "tier": 2,
            "kind": "accounting",
            "title": "Monthly books",
            "pack": "finance.books",
            "confirm_fee_usd": 25,
        },
    )
    assert eng.status_code == 201, eng.text
    eid = eng.json()["id"]
    pro = await _professional(app, services, "accounting")
    eng_case = f"/api/v1/desk/cases/{business['id']}/{eid}"
    accepted = await pro.post(f"{eng_case}/accept")
    assert accepted.json()["status"] == "accepted" and accepted.json()["respond_by"] is None
    assert (await pro.post(f"{eng_case}/sign-off", json={"confirm": True})).status_code == 409

    # A new accounting case skips the queue and lands with the professional who owns the pack.
    item = await founder.post(b(business, "/desk/requests"), json={"tier": 1, "kind": "accounting", "title": "Q3 VAT"})
    assert item.json()["status"] == "accepted" and item.json()["parent_id"] == eid
    assert item.json()["professional"] == pro.profile["name"]

    # Under the engagement they move the work themselves: it arrives signed, and the policy engine still holds it.
    outside = await pro.post(
        f"{eng_case}/propose", json={"action_type": "legal.send_demand_letter", "title": "Chase the client"}
    )
    assert outside.status_code == 403 and outside.json()["code"] == "outside_kind"
    proposed = await pro.post(
        f"{eng_case}/propose",
        json={"action_type": "test.pay_vendor", "title": "Pay the printer", "summary": "Bill 7", "amount_minor": 9900},
    )
    assert proposed.status_code == 200 and proposed.json()["status"] == "waiting_for_approval", proposed.text
    decision_id = uuid.UUID(proposed.json()["decision_id"])
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, decision_id)
        assert d is not None and d.requested_by == "desk.accounting" and pro.profile["name"] in (d.why_now or "")
    child = await _desk_request_for(services, bid, decision_id)
    assert child is not None and child.status == "signed_off" and child.parent_id == uuid.UUID(eid)

    # Step 6: once approved and run, the signed case keeps the proof read from the result.
    assert (await founder.post(b(business, f"/decisions/{decision_id}/approve"), json={})).status_code == 200
    await Worker(services).run_until_idle()
    filed = await _desk_request_for(services, bid, decision_id)
    assert filed is not None and filed.status == "filed" and filed.proof is not None
    assert filed.proof["result"]["bank_ref"] == "UTR123"

    # The platform's monthly fee for the engagement is recorded once a month, never twice.
    await desk.sweep(services, utcnow())
    await desk.sweep(services, utcnow())
    charges = (await founder.get(b(business, "/desk/charges"))).json()["items"]
    managed = [c for c in charges if c["kind"] == "desk_managed"]
    assert len(managed) == 1 and managed[0]["amount_minor"] == 2500 and managed[0]["currency"] == "USD"

    ended = await founder.post(b(business, f"/desk/requests/{eid}/end"))
    assert ended.json()["status"] == "ended"
    after = await founder.post(b(business, "/desk/requests"), json={"tier": 1, "kind": "accounting", "title": "Next"})
    assert after.json()["status"] == "open"  # back to the open queue


async def test_the_review_fee_is_confirmed_first_and_charged_once_on_sign_off(
    services: Services, app: Any, founder: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services.settings, "desk_fee_review_usd_cents", 500)
    business, bid = await _setup(services, founder)
    settings = (await founder.get(b(business, "/desk/settings"))).json()
    assert settings["platform_fee_usd_cents"]["review"] == 500
    sent = await founder.post(
        b(business, "/desk/requests"), json={"tier": 1, "kind": "tax", "title": "GST check", "confirm_fee_usd": 5}
    )
    assert sent.status_code == 201
    rid = sent.json()["id"]
    pro = await _professional(app, services, "tax")
    case = f"/api/v1/desk/cases/{business['id']}/{rid}"
    await pro.post(f"{case}/accept")
    assert (await pro.post(f"{case}/sign-off", json={"confirm": True})).status_code == 200
    async with services.db.tenant(bid) as s:
        rows = list((await s.execute(select(PlatformCharge))).scalars())
    assert [(c.kind, c.amount_minor, c.currency, c.status) for c in rows] == [("desk_review", 500, "USD", "due")]


async def test_our_staff_can_stop_a_professional_and_their_cases_find_someone_else(
    services: Services, app: Any, founder: Any
) -> None:
    from tests.test_human_help import _staff

    staff = await _staff(app, services)
    business, _ = await _setup(services, founder, country="KE")
    sent = await founder.post(b(business, "/desk/requests"), json={"tier": 1, "kind": "legal", "title": "Secret lease"})
    rid = sent.json()["id"]
    pro = await _professional(app, services, "legal", country="KE")

    # Told that a case waits, once and without a word of what it is about.
    async with services.db.session() as s:
        assert await desk.tell_new_cases(s, services.settings, utcnow()) >= 1
        assert await desk.tell_new_cases(s, services.settings, utcnow()) == 0
    case = f"/api/v1/desk/cases/{business['id']}/{rid}"
    assert (await pro.post(f"{case}/accept", json={})).status_code == 200

    path = f"/api/v1/desk/professionals/{pro.profile['id']}/stop"
    assert (await pro.post(path, json={"reason": "Not me"})).status_code == 403
    stopped = await staff.post(path, json={"reason": "The bar has no such number."})
    assert stopped.status_code == 200 and stopped.json()["status"] == "suspended", stopped.text
    assert (await staff.post(path, json={"reason": "Again please"})).status_code == 409
    assert (await pro.get(case)).status_code == 403
    view = (await founder.get(b(business, f"/desk/requests/{rid}"))).json()
    assert view["status"] == "open" and view["professional"] is None
    async with services.db.session() as s:
        assert (await s.get(DeskQueueItem, uuid.UUID(rid))).status == "open"  # type: ignore[union-attr]
    await Worker(services).run_until_idle()
    mails = [m for m in services.sent_emails if pro.profile["name"] in m["text"]]  # type: ignore[attr-defined]
    assert {"A new case you could take", "You can't take cases for now"} <= {m["subject"] for m in mails}
    assert "The bar has no such number." in str(mails) and "lease" not in str(mails)
