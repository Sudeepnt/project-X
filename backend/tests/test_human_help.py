"""Human help, end to end: agents and people together from day one.

Every card that waits for a person is a help item. The founder handles it, gives it to someone on their team, or
sends it to a Project X operator, once or always. Operator touches are paid from a prepaid wallet (held, then
charged only when the operator finishes; released when it's handed back or the founder does it first). Operators
see only their businesses' queue and only the item they claimed. Failed actions come back as "take over". Every
step is in the ledger, and the one number (human minutes per business per month) is read from the records."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.settings import Settings
from projectx.spine.bench import service as bench
from projectx.spine.bench.models import BenchQueueItem, HelpItem, Wallet
from projectx.spine.billing import service as billing
from projectx.spine.billing.models import Subscription
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor
from projectx.spine.decisions.models import Decision
from projectx.spine.decisions.service import Proposal, propose
from projectx.spine.identity.models import User
from projectx.spine.jobs.registry import PermanentFailure
from projectx.spine.jobs.worker import Worker
from projectx.spine.ledger.models import LedgerEvent
from projectx.spine.notifications.models import Notification
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Membership
from tests.conftest import new_business
from tests.test_blueprint_gaps import b, other_user

register_action(
    ActionType(
        key="test.help_send_email",
        module="gtm",
        title="Send a drafted email",
        description="t",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)
register_action(
    ActionType(
        key="test.help_breaks",
        module="finance",
        title="Sync an invoice that breaks",
        description="t",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)

# What the balance does is under test here; the checks a plan includes are in test_included_checks.py.
pytestmark = pytest.mark.usefixtures("pays_per_check")


@executor("test.help_send_email")
async def _send(ctx: ExecutionContext) -> ExecutionResult:
    return ExecutionResult(data={"sent_to": ctx.payload.get("to"), "subject": ctx.payload.get("subject")})


@executor("test.help_breaks")
async def _breaks(ctx: ExecutionContext) -> ExecutionResult:
    raise PermanentFailure("the accounting app refused the invoice")


async def _card(services: Services, bid: uuid.UUID, action: str = "test.help_send_email", **extra: Any) -> uuid.UUID:
    async with services.db.tenant(bid) as s:
        out = await propose(
            s,
            bid,
            Proposal(
                action_type=action,
                title="Reply to the Acme enquiry",
                summary="Draft ready",
                payload={"to": "lead-1", "subject": "Hello"},
                **extra,
            ),
        )
    assert out.decision_id is not None
    return out.decision_id


async def _item_for(services: Services, bid: uuid.UUID, decision_id: uuid.UUID, kind: str | None = None) -> HelpItem:
    async with services.db.tenant(bid) as s:
        stmt = select(HelpItem).where(HelpItem.decision_id == decision_id).order_by(HelpItem.created_at.desc())
        if kind:
            stmt = stmt.where(HelpItem.kind == kind)
        item = (await s.scalars(stmt)).first()
    assert item is not None
    return item


async def _top_up(services: Services, settings: Settings, bid: uuid.UUID, cents: int = 1500, ref: str = "") -> str:
    """A verified Dodo webhook for a one-time wallet top-up (the amount comes from our price list)."""
    shop = settings.model_copy(update={"dodo_wallet_product_ids": {"1500": "pdt_w15", "2000": "pdt_w20"}})
    async with services.db.session() as s:
        await billing.subscription_of(s, bid)
    event = {
        "type": "payment.succeeded",
        "data": {
            "payment_id": ref or f"pay_{uuid.uuid4().hex[:8]}",
            "product_cart": [{"product_id": {1500: "pdt_w15", 2000: "pdt_w20"}[cents], "quantity": 1}],
            "metadata": {"business_id": str(bid), "purpose": "help_wallet_topup", "amount_minor": "999999"},
        },
    }
    async with services.db.tenant(bid) as s:
        return await billing.apply_dodo_event(s, shop, f"evt_{uuid.uuid4().hex}", event, bid)


async def _staff(app: Any, services: Services) -> Any:
    staff = await other_user(app, "Staff")
    async with services.db.session() as s:
        await s.execute(update(User).where(User.id == uuid.UUID(staff.user["id"])).values(is_staff=True))
    return staff


async def _operator(app: Any, services: Services, staff: Any, name: str = "Asha") -> Any:
    op = await other_user(app, name)
    res = await staff.put("/api/v1/bench/operators", json={"user_id": op.user["id"], "display_name": name})
    assert res.status_code == 200, res.text
    op.operator_id = res.json()["id"]
    return op


async def test_a_waiting_card_is_a_help_item_with_the_founder_and_costs_nothing_when_they_do_it(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    decision_id = await _card(services, bid)
    listed = await founder.get(b(business, "/help"))
    assert listed.status_code == 200, listed.text
    mine = [i for i in listed.json()["items"] if i["decision_id"] == str(decision_id)]
    assert len(mine) == 1 and mine[0]["handler"] == "founder" and mine[0]["kind"] == "approve"
    assert listed.json()["wallet"]["balance_minor"] == 0

    item_id = mine[0]["id"]
    assert (await founder.get(b(business, f"/help/{item_id}"))).json()["opened_at"] is not None  # the clock starts
    ok = await founder.post(b(business, f"/decisions/{decision_id}/approve"), json={})
    assert ok.status_code == 200, ok.text
    item = await _item_for(services, bid, decision_id)
    assert item.status == "done" and item.finished_as == "founder" and item.outcome == "approved"
    assert item.charge_minor == 0
    async with services.db.tenant(bid) as s:
        assert await s.get(Wallet, bid) is None  # nobody touched the wallet


async def test_an_empty_wallet_keeps_the_work_with_the_founder_and_says_top_up(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    decision_id = await _card(services, bid)
    item = await _item_for(services, bid, decision_id)
    send = b(business, f"/help/{item.id}/send")
    empty = await founder.post(send, json={"to": "projectx", "always": True})
    assert empty.status_code == 409 and empty.json()["code"] == "wallet_empty"  # the screen offers to add money
    assert (await founder.get(b(business, "/help/rules"))).json()["rules"] == []  # and nothing half done stays
    sent = await founder.post(send, json={"to": "projectx", "when_paid": True})  # they are adding to it
    assert sent.status_code == 200, sent.text
    assert sent.json()["handler"] == "founder" and sent.json()["routed_by"] == "when_paid"
    async with services.db.tenant(bid) as s:
        kinds = (await s.scalars(select(Notification.kind).where(Notification.business_id == bid))).all()
        assert "help.wallet_empty" in kinds
        assert await s.get(BenchQueueItem, item.id) is None  # nothing reached an operator

    # They pressed once. The moment there is money it goes over, without a second press.
    await _top_up(services, settings, bid, 1500)
    assert (await _item_for(services, bid, decision_id)).handler == "projectx"
    async with services.db.tenant(bid) as s:
        said = (await s.scalars(select(Notification.body).where(Notification.kind == "wallet.topped_up"))).all()
    assert said == ["1 thing that waited for it is with the Project X team now."]


async def test_top_ups_come_only_from_verified_payments_once_and_never_touch_the_plan(
    services: Services, settings: Settings, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    assert await _top_up(services, settings, bid, 1500, ref="pay_same") == "wallet_credited"
    assert await _top_up(services, settings, bid, 1500, ref="pay_same") == "wallet_duplicate"  # a replayed payment
    assert await _top_up(services, settings, bid, 2000) == "wallet_credited"
    w = (await founder.get(b(business, "/wallet"))).json()
    # The amounts come from our price list, never from the event's metadata (which claimed 9,999.99).
    assert w["balance_minor"] == 3500 and w["touch_price_minor"] == 25 and w["touches_left"] == 140
    assert [e["kind"] for e in w["entries"]] == ["topup", "topup"]

    failed = {
        "type": "payment.failed",
        "data": {"metadata": {"business_id": str(bid), "purpose": "help_wallet_topup"}},
    }
    async with services.db.tenant(bid) as s:
        outcome = await billing.apply_dodo_event(s, settings, f"evt_{uuid.uuid4().hex}", failed, bid)
    assert outcome == "wallet_payment_failed"
    async with services.db.session() as s:
        sub = await s.get(Subscription, bid)
        assert sub is not None and sub.status == "active"  # a failed top-up is not a failed subscription

    no_shop = await founder.post(b(business, "/wallet/topup"), json={"amount_minor": 1500})
    assert no_shop.status_code in (422, 503)  # top-up products aren't configured on the test server


async def test_always_send_to_project_x_then_an_operator_claims_edits_approves_and_the_touch_is_charged(
    services: Services, settings: Settings, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff, "Asha")
    ravi = await _operator(app, services, staff, "Ravi")
    assigned = await staff.put(
        "/api/v1/bench/assignments", json={"business_id": str(bid), "operator_id": asha.operator_id}
    )
    assert assigned.status_code == 200, assigned.text
    same = await staff.put(
        "/api/v1/bench/assignments",
        json={"business_id": str(bid), "operator_id": asha.operator_id, "role": "backup"},
    )
    assert same.status_code == 409  # the backup is a different person
    await staff.put(
        "/api/v1/bench/assignments", json={"business_id": str(bid), "operator_id": ravi.operator_id, "role": "backup"}
    )

    first = await _card(services, bid)
    item = await _item_for(services, bid, first)
    sent = await founder.post(b(business, f"/help/{item.id}/send"), json={"to": "projectx", "always": True})
    assert sent.status_code == 200, sent.text
    assert sent.json()["handler"] == "projectx" and sent.json()["rule_scope"] == "test.help_send_email"
    assert sent.json()["before"] == []  # no choice stood here: taking the press back leaves none
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["held_minor"] == 25 and w["available_minor"] == 1475  # one touch set aside, not yet charged

    # The next card of the same kind goes straight to Project X by itself.
    second = await _card(services, bid)
    nxt = await _item_for(services, bid, second)
    assert nxt.handler == "projectx" and nxt.routed_by == "rule" and nxt.charge_minor == 25

    # The named operator sees both at once; the backup doesn't yet; a stranger needs staff to add them.
    q = [i for i in (await asha.get("/api/v1/bench/queue")).json()["items"] if i["business_id"] == str(bid)]
    assert {i["item_id"] for i in q} >= {str(item.id), str(nxt.id)} and all(i["role"] == "primary" for i in q)
    assert not [i for i in (await ravi.get("/api/v1/bench/queue")).json()["items"] if i["business_id"] == str(bid)]
    assert (await founder.get("/api/v1/bench/queue")).status_code == 403

    # Before claiming, the operator can't read the work.
    path = f"/api/v1/bench/items/{bid}/{item.id}"
    assert (await asha.get(path)).status_code == 404
    claimed = await asha.post(f"{path}/claim")
    assert claimed.status_code == 200 and claimed.json()["status"] == "claimed", claimed.text
    assert (await ravi.post(f"{path}/claim")).status_code in (404, 409)
    packet = (await asha.get(path)).json()
    assert packet["decision"]["payload"] == {"to": "lead-1", "subject": "Hello"}
    # the item, its card and the written steps for its pack; nothing else of the business
    assert set(packet) == {"item", "business", "always", "decision", "how_its_done", "ticket"}
    assert packet["ticket"] is None  # only a customer's question has one

    async with services.db.tenant(bid) as s:  # five minutes of work
        await s.execute(
            update(HelpItem).where(HelpItem.id == item.id).values(opened_at=utcnow() - timedelta(minutes=5))
        )
    approved = await asha.post(
        f"{path}/approve", json={"payload_patch": {"subject": "Hello from us"}, "note": "Warmer subject"}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["decision_status"] == "approved"
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, first)
        assert d is not None and d.edited and d.decided_by == uuid.UUID(asha.user["id"])
        done = await s.get(HelpItem, item.id)
        assert done is not None and done.finished_as == "projectx" and done.charge_minor == 25
        assert 290 <= done.handled_seconds <= 320
        steps = [
            e.data["step"]
            for e in (
                await s.scalars(
                    select(LedgerEvent)
                    .where(LedgerEvent.type == "spine.help.changed", LedgerEvent.subject_id == item.id)
                    .order_by(LedgerEvent.seq)
                )
            ).all()
        ]
        assert steps == ["raised", "routed", "routed", "claimed", "done"]
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["balance_minor"] == 1475 and w["held_minor"] == 25  # charged one; the second item still holds one
    assert [e["kind"] for e in w["entries"]][:2] == ["charge", "hold"]
    await Worker(services).run_until_idle()
    async with services.db.tenant(bid) as s:
        ran = await s.get(Decision, first)
        assert ran is not None and ran.status == "executed" and ran.result["subject"] == "Hello from us"

    minutes = (await founder.get(b(business, "/help/minutes"))).json()
    assert minutes["touches"]["projectx"]["touches"] == 1 and minutes["projectx_minutes"] >= 4.8
    assert minutes["wallet_spent_minor"] == 25
    assert minutes["human_minutes"] >= minutes["projectx_minutes"]
    assert len(minutes["previous_months"]) == 2

    card = (await staff.get("/api/v1/bench/operators")).json()["operators"]
    mine = next(o for o in card if o["operator_id"] == asha.operator_id)
    assert mine["done"] == 1 and mine["accuracy"] == 1.0 and mine["businesses"] == 1


async def test_taking_work_back_or_an_operator_handing_it_back_never_charges(
    services: Services, settings: Settings, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)

    # Taken back while the operator has it in hand: the hold is released and the operator loses access.
    first = await _item_for(services, bid, await _card(services, bid))
    await founder.post(b(business, f"/help/{first.id}/send"), json={"to": "projectx"})
    path = f"/api/v1/bench/items/{bid}/{first.id}"
    assert (await asha.post(f"{path}/claim")).status_code == 200  # no one is named, so any operator may take it
    back = await founder.post(b(business, f"/help/{first.id}/send"), json={"to": "me"})
    assert back.status_code == 200 and back.json()["handler"] == "founder", back.text
    assert (await asha.post(f"{path}/approve", json={})).status_code == 404

    # Handed back by the operator: it returns to the founder with the reason, uncharged.
    second = await _item_for(services, bid, await _card(services, bid))
    await founder.post(b(business, f"/help/{second.id}/send"), json={"to": "projectx"})
    path2 = f"/api/v1/bench/items/{bid}/{second.id}"
    await asha.post(f"{path2}/claim")
    assert (await asha.post(f"{path2}/return", json={"reason": ""})).status_code == 422
    returned = await asha.post(f"{path2}/return", json={"reason": "Needs the founder's own pricing call"})
    assert returned.status_code == 200, returned.text
    assert returned.json()["item"]["handler"] == "founder" and returned.json()["item"]["routed_by"] == "returned"

    # The founder did it before any operator claimed it: also uncharged.
    third_card = await _card(services, bid)
    third = await _item_for(services, bid, third_card)
    await founder.post(b(business, f"/help/{third.id}/send"), json={"to": "projectx"})
    await founder.post(b(business, f"/decisions/{third_card}/approve"), json={})
    finished = await _item_for(services, bid, third_card)
    assert finished.finished_as == "founder" and finished.charge_minor == 0

    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["balance_minor"] == 1500 and w["held_minor"] == 0
    assert "charge" not in {e["kind"] for e in w["entries"]}
    card = (await staff.get("/api/v1/bench/operators")).json()["operators"]
    assert next(o for o in card if o["operator_id"] == asha.operator_id)["returned"] == 1


async def test_the_backup_sees_waiting_work_after_a_while_and_anyone_after_twice_that(
    services: Services, settings: Settings, app: Any, founder: Any
) -> None:
    business = await new_business(founder)
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    named, backup, other = (
        await _operator(app, services, staff, "Named"),
        await _operator(app, services, staff, "Backup"),
        await _operator(app, services, staff, "Other"),
    )
    for op, role in ((named, "primary"), (backup, "backup")):
        await staff.put(
            "/api/v1/bench/assignments", json={"business_id": str(bid), "operator_id": op.operator_id, "role": role}
        )
    item = await _item_for(services, bid, await _card(services, bid))
    await founder.post(b(business, f"/help/{item.id}/send"), json={"to": "projectx"})

    async def sees(op: Any) -> bool:
        return str(item.id) in {i["item_id"] for i in (await op.get("/api/v1/bench/queue")).json()["items"]}

    assert await sees(named) and not await sees(backup) and not await sees(other)
    for minutes, expect_backup, expect_other in (
        (settings.help_backup_after_minutes + 1, True, False),
        (10_000, True, True),
    ):
        async with services.db.session() as s:
            await s.execute(
                update(BenchQueueItem)
                .where(BenchQueueItem.item_id == item.id)
                .values(created_at=utcnow() - timedelta(minutes=minutes))
            )
        assert await sees(backup) is expect_backup and await sees(other) is expect_other


async def test_team_members_get_work_by_name_and_standing_rules_can_point_at_them(
    services: Services, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    meera = await other_user(app, "Meera")
    outsider = await other_user(app, "Outsider")
    async with services.db.session() as s:
        s.add(Membership(user_id=uuid.UUID(meera.user["id"]), business_id=bid, role="editor"))

    item = await _item_for(services, bid, await _card(services, bid))
    nobody = await founder.post(
        b(business, f"/help/{item.id}/send"), json={"to": "team", "assignee_id": outsider.user["id"]}
    )
    assert nobody.status_code == 422  # only people on the team
    given = await founder.post(
        b(business, f"/help/{item.id}/send"), json={"to": "team", "assignee_id": meera.user["id"], "always": True}
    )
    assert given.status_code == 200 and given.json()["assignee_id"] == meera.user["id"], given.text
    theirs = (await meera.get(b(business, "/help?mine=true"))).json()["items"]
    assert [i["id"] for i in theirs] == [str(item.id)]
    async with services.db.tenant(bid) as s:
        note = await s.scalar(
            select(Notification).where(Notification.kind == "help.assigned", Notification.business_id == bid)
        )
        assert note is not None and note.user_id == uuid.UUID(meera.user["id"])

    ok = await meera.post(b(business, f"/decisions/{item.decision_id}/approve"), json={})
    assert ok.status_code == 200, ok.text
    assert (await _item_for(services, bid, item.decision_id)).finished_as == "team"  # type: ignore[arg-type]

    nxt = await _item_for(services, bid, await _card(services, bid))
    assert nxt.handler == "team" and nxt.assignee_id == uuid.UUID(meera.user["id"]) and nxt.routed_by == "rule"
    rules = (await founder.get(b(business, "/help/rules"))).json()["rules"]
    assert rules == [
        {
            "scope": "test.help_send_email",
            "title": "Send a drafted email",
            "to": "team",
            "assignee_id": meera.user["id"],
        }
    ]
    assert (await meera.put(b(business, "/help/rules"), json={"scope": "*", "to": "projectx"})).status_code == 403
    assert (await founder.delete(b(business, "/help/rules/test.help_send_email"))).status_code == 204


async def test_a_failed_action_comes_back_as_take_over_and_an_operator_can_finish_it_by_hand(
    services: Services, settings: Settings, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    put = await founder.put(b(business, "/help/rules"), json={"scope": "test.help_breaks", "to": "projectx"})
    assert put.status_code == 200, put.text

    decision_id = await _card(services, bid, "test.help_breaks")
    approve_item = await _item_for(services, bid, decision_id, "approve")
    assert approve_item.handler == "projectx"
    await asha.post(f"/api/v1/bench/items/{bid}/{approve_item.id}/claim")
    assert (await asha.post(f"/api/v1/bench/items/{bid}/{approve_item.id}/approve", json={})).status_code == 200
    await Worker(services).run_until_idle()

    take_over = await _item_for(services, bid, decision_id, "take_over")
    assert take_over.handler == "projectx" and take_over.status == "open"
    assert "refused the invoice" in take_over.details
    await bench.reconcile(services)  # a failed card doesn't close the take-over by itself
    assert (await _item_for(services, bid, decision_id, "take_over")).status == "open"

    path = f"/api/v1/bench/items/{bid}/{take_over.id}"
    await asha.post(f"{path}/claim")
    packet = (await asha.get(path)).json()
    assert packet["decision"]["status"] == "failed" and "refused" in packet["decision"]["result"]["error"]
    assert (await asha.post(f"{path}/approve", json={})).status_code == 409  # the card is settled: finish by hand
    done = await asha.post(f"{path}/done", json={"note": "Entered the invoice in the accounting app by hand"})
    assert done.status_code == 200, done.text
    assert done.json()["item"]["finished_as"] == "projectx" and done.json()["item"]["outcome"] == "done"
    w = (await founder.get(b(business, "/wallet"))).json()
    assert w["balance_minor"] == 1450 and w["held_minor"] == 0  # two touches: the approval and the take-over


async def test_agents_ask_for_a_person_to_finalise_and_the_founder_can_ask_for_help_on_anything(
    services: Services, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    async with services.db.tenant(bid) as s:
        item = await bench.request_help(
            s,
            bid,
            title="Check the scanned bill from the printer",
            details="Total read as 4,250",
            pack="finance.payables",
        )
        item_id = item.id
    got = (await founder.get(b(business, f"/help/{item_id}"))).json()
    assert got["kind"] == "finalise" and got["pack"] == "finance.payables" and got["handler"] == "founder"
    async with services.db.tenant(bid) as s:  # an agent's ask is announced (cards announce themselves)
        told = await s.scalar(
            select(Notification).where(Notification.kind == "help.needed", Notification.business_id == bid)
        )
        assert told is not None and told.link == f"/help/{item_id}"
    async with services.db.tenant(bid) as s:  # it took the founder three minutes
        await s.execute(
            update(HelpItem).where(HelpItem.id == item_id).values(opened_at=utcnow() - timedelta(minutes=3))
        )
    done = await founder.post(b(business, f"/help/{item_id}/done"), json={"note": "Total is 4,520; fixed"})
    assert done.status_code == 200 and done.json()["finished_as"] == "founder", done.text
    assert 170 <= done.json()["handled_seconds"] <= 200
    assert (await founder.post(b(business, f"/help/{item_id}/done"), json={})).status_code == 409

    asked = await founder.post(
        b(business, "/help"), json={"title": "Find me three printers in Pune", "details": "Quotes by Friday"}
    )
    assert asked.status_code == 201, asked.text
    assert asked.json()["kind"] == "ask" and asked.json()["routed_by"] == "when_paid"  # no wallet yet
    cancelled = await founder.post(b(business, f"/help/{asked.json()['id']}/cancel"))
    assert cancelled.json()["status"] == "cancelled"

    minutes = (await founder.get(b(business, "/help/minutes"))).json()
    assert minutes["touches"]["founder"]["touches"] == 1
    assert minutes["by_pack"][0]["pack"] == "finance.payables"
    assert (await founder.get(b(business, "/help/minutes?month=12-2026"))).status_code == 422


async def test_operator_accuracy_counts_what_they_approved_that_was_reversed_and_staff_can_credit_a_wallet(
    services: Services, settings: Settings, app: Any, founder: Any, business: dict[str, Any]
) -> None:
    bid = uuid.UUID(business["id"])
    await _top_up(services, settings, bid, 1500)
    staff = await _staff(app, services)
    asha = await _operator(app, services, staff)
    item = await _item_for(services, bid, await _card(services, bid))
    await founder.post(b(business, f"/help/{item.id}/send"), json={"to": "projectx"})
    await asha.post(f"/api/v1/bench/items/{bid}/{item.id}/claim")
    await asha.post(f"/api/v1/bench/items/{bid}/{item.id}/approve", json={})
    async with services.db.tenant(bid) as s:
        d = await s.get(Decision, item.decision_id)
        assert d is not None
        await bench.on_decision_undone(s, bid, d)
    card = (await staff.get("/api/v1/bench/operators")).json()["operators"]
    assert next(o for o in card if o["operator_id"] == asha.operator_id)["accuracy"] == 0.0

    assert (
        await founder.post(f"/api/v1/bench/wallets/{bid}/adjust", json={"amount_minor": 25, "note": "Founder tries"})
    ).status_code == 403
    credit = await staff.post(
        f"/api/v1/bench/wallets/{bid}/adjust", json={"amount_minor": 25, "note": "Our mistake on the Acme reply"}
    )
    assert credit.status_code == 200 and credit.json()["balance_minor"] == 1500, credit.text
