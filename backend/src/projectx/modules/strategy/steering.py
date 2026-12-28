"""Pricing and the board pack (blueprint §6, strategy and steering: "pricing ... board pack"; graded by forecast
against actual and the three numbers).

- Pricing. A price suggestion read from the business's own closed deals: high win rates with the dearer deals winning
  as often suggest raising; low win rates where losses name price suggest lowering or repackaging. A price test
  splits new proposals for one line between the current price and a test price (by deal, so a customer sees one
  price); once both sides have enough closed deals, revenue per proposal decides, and a winning test price becomes a
  price change. Changing a price is a decision (asks first, can be undone).
- Board pack. Each quarter: the three numbers and their trend, forecast against actual cash, the month reports in
  the quarter, objectives, the top risks, the sales scorecard, and the decisions waiting on the founder. Kept as
  sections and as text, and sent to the board's addresses only after the founder says yes.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Index, Integer, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import today_in, utcnow
from projectx.services import Services
from projectx.spine.bus import BusContext, on
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor, undoer
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.lifecycle import queue_email
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.models import Business

AGENT = Actor.agent("strategy.steering")
PRICE_WORDS = ("price", "expensive", "cost", "budget", "cheaper", "afford")

CHANGE_PRICE = register_action(
    ActionType(
        key="strategy.change_price",
        module="strategy",
        pack="strategy.pricing",
        title="Change a price",
        yes="Approve the new price",
        description="Set a new price for a line in the price book; new proposals use it.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=True,
        undo="Put the old price back.",
    )
)
SEND_BOARD_PACK = register_action(
    ActionType(
        key="strategy.send_board_pack",
        module="strategy",
        pack="strategy.board",
        title="Send the board pack",
        yes="Approve and send",
        description="Email the quarter's board pack to the board.",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=False,
    )
)


class PriceTest(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "strategy_price_tests"
    __table_args__ = (Index("ix_strategy_price_tests_line", "business_id", "line", "status"),)

    line: Mapped[str] = mapped_column(String(300))
    current_minor: Mapped[int] = mapped_column(Integer)
    test_minor: Mapped[int] = mapped_column(Integer)
    min_deals: Mapped[int] = mapped_column(Integer, default=20)  # closed deals per side before deciding
    status: Mapped[str] = mapped_column(String(10), default="running")  # running | done | stopped
    result: Mapped[dict[str, Any] | None]
    decision_id: Mapped[uuid.UUID | None]


class PriceArm(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "strategy_price_arms"
    __table_args__ = (Index("uq_strategy_price_arm", "business_id", "test_id", "deal_id", unique=True),)

    test_id: Mapped[uuid.UUID]
    deal_id: Mapped[uuid.UUID]
    arm: Mapped[str] = mapped_column(String(7))  # current | test
    unit_minor: Mapped[int] = mapped_column(Integer)


class BoardPack(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "strategy_board_packs"
    __table_args__ = (Index("uq_strategy_board_pack", "business_id", "period", unique=True),)

    period: Mapped[str] = mapped_column(String(7))  # 2026-Q4
    sections: Mapped[list[Any]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(6), default="draft")  # draft | sent
    decision_id: Mapped[uuid.UUID | None]
    sent_at: Mapped[datetime | None]


class SteerEvent(EventData):
    ref_id: str
    status: str
    amount_minor: int | None = None


for _k, _d in (
    ("strategy.price.changed", "A price in the price book changed"),
    ("strategy.price_test.decided", "A price test reached a result"),
    ("strategy.board_pack.built", "The quarter's board pack was put together"),
    ("strategy.board_pack.sent", "The board pack went to the board"),
):
    register_event(_k, _d, SteerEvent)


def _sales(business: Business) -> dict[str, Any]:
    return dict((business.settings or {}).get("sales") or {})


# ---------------------------------------------------------------- pricing


async def suggest(session: AsyncSession) -> dict[str, Any]:
    from projectx.modules.gtm.sales import price_guide, scorecard

    guide = await price_guide(session)
    card = await scorecard(session)
    rate = card["win_rate"]
    losses = sum(card["loss_reasons"].values())
    price_losses = sum(n for r, n in card["loss_reasons"].items() if any(w in r for w in PRICE_WORDS))
    if guide["deals"] < 8 or rate is None:
        return {"move": "wait", "why": "Fewer than 8 closed deals with a value: too few to read prices from.", **guide}
    top = guide["bands"][-1] if guide["bands"] else None
    if rate >= 0.5 and top and top["win_rate"] >= rate - 0.05:
        return {
            "move": "raise",
            "by_bp": 1000,
            "why": f"You win {rate:.0%} of deals and the dearest ones win as "
            "often: customers aren't pushing back on price. Test 10% more.",
            **guide,
        }
    if rate < 0.25 and losses and price_losses / losses >= 0.4:
        return {
            "move": "lower_or_repackage",
            "by_bp": -1000,
            "why": f"You win {rate:.0%} and {price_losses} of "
            f"{losses} losses name price. Test a smaller package or 10% less.",
            **guide,
        }
    return {"move": "hold", "why": f"Win rate {rate:.0%} and losses don't point at price.", **guide}


async def start_test(
    session: AsyncSession, business: Business, line: str, test_minor: int, min_deals: int
) -> PriceTest:
    book = _sales(business).get("price_book") or {}
    if line not in book:
        raise ValidationFailed("Add the line to the price book first")
    if test_minor <= 0 or test_minor == int(book[line]):
        raise ValidationFailed("The test price must be positive and different")
    if await session.scalar(select(PriceTest.id).where(PriceTest.line == line, PriceTest.status == "running")):
        raise Conflict("A test is already running for this line")
    t = PriceTest(
        business_id=business.id, line=line, current_minor=int(book[line]), test_minor=test_minor, min_deals=min_deals
    )
    session.add(t)
    await session.flush()
    return t


async def price_for(session: AsyncSession, business: Business, line: str, deal_id: uuid.UUID) -> int | None:
    """The unit price a new proposal should use for this line: a running test splits deals half and half."""
    t = await session.scalar(select(PriceTest).where(PriceTest.line == line, PriceTest.status == "running"))
    if t is None:
        book = _sales(business).get("price_book") or {}
        return int(book[line]) if line in book else None
    arm = await session.scalar(select(PriceArm).where(PriceArm.test_id == t.id, PriceArm.deal_id == deal_id))
    if arm is None:
        side = "test" if deal_id.int % 2 else "current"
        arm = PriceArm(
            business_id=business.id,
            test_id=t.id,
            deal_id=deal_id,
            arm=side,
            unit_minor=t.test_minor if side == "test" else t.current_minor,
        )
        session.add(arm)
        await session.flush()
    return arm.unit_minor


async def evaluate(session: AsyncSession, business: Business, t: PriceTest) -> dict[str, Any] | None:
    from projectx.spine.twin.models import Deal

    sides: dict[str, dict[str, int]] = {
        "current": {"proposals": 0, "won": 0, "closed": 0, "revenue": 0},
        "test": {"proposals": 0, "won": 0, "closed": 0, "revenue": 0},
    }
    rows = (
        await session.execute(
            select(PriceArm, Deal).join(Deal, Deal.id == PriceArm.deal_id).where(PriceArm.test_id == t.id)
        )
    ).all()
    for arm, deal in rows:
        s = sides[arm.arm]
        s["proposals"] += 1
        if deal.status in ("won", "lost"):
            s["closed"] += 1
        if deal.status == "won":
            s["won"] += 1
            s["revenue"] += deal.value_minor
    if min(sides["current"]["closed"], sides["test"]["closed"]) < t.min_deals:
        return None
    per = {k: v["revenue"] / max(v["closed"], 1) for k, v in sides.items()}
    better = per["test"] > per["current"] * 1.05
    t.status = "done"
    t.result = {
        "sides": sides,
        "revenue_per_closed_minor": {k: round(v) for k, v in per.items()},
        "winner": "test" if better else "current",
    }
    await append(
        session,
        business_id=business.id,
        type="strategy.price_test.decided",
        actor=AGENT,
        subject=("price_test", t.id),
        data={"ref_id": str(t.id), "status": t.result["winner"]},
    )
    if better:
        t.decision_id = await propose_change(
            session,
            business,
            t.line,
            t.test_minor,
            why=f"The test price earned {per['test'] / max(per['current'], 1):.0%} "
            "of the current price's revenue per closed deal.",
        )
    return t.result


async def propose_change(
    session: AsyncSession, business: Business, line: str, new_minor: int, *, why: str
) -> uuid.UUID:
    book = _sales(business).get("price_book") or {}
    if line not in book:
        raise ValidationFailed("Add the line to the price book first")
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=CHANGE_PRICE.key,
            title=f"Change the price of “{line}” from {format_money(int(book[line]), business.currency)} "
            f"to {format_money(new_minor, business.currency)}",
            payload={"line": line, "new_minor": int(new_minor)},
            why_now=why,
            if_no="The price stays as it is.",
            requested_by="pack:strategy.pricing",
            priority=40,
        ),
    )
    return res.decision_id  # type: ignore[return-value]


async def _set_price(services: Services, business_id: uuid.UUID, line: str, minor: int | None) -> int | None:
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id, with_for_update=True)
        if business is None:
            raise NotFound("Business not found")
        sales = _sales(business)
        book = dict(sales.get("price_book") or {})
        old = book.get(line)
        if minor is None:
            book.pop(line, None)
        else:
            book[line] = int(minor)
        business.settings = {**(business.settings or {}), "sales": {**sales, "price_book": book}}
        await append(
            session,
            business_id=business_id,
            type="strategy.price.changed",
            actor=AGENT,
            subject=None,
            data={"ref_id": str(business_id), "status": line[:100], "amount_minor": minor},
        )
        return int(old) if old is not None else None


@executor(CHANGE_PRICE.key)
async def _change(ctx: ExecutionContext) -> ExecutionResult:
    old = await _set_price(ctx.services, ctx.business_id, ctx.payload["line"], int(ctx.payload["new_minor"]))
    return ExecutionResult(
        data={"line": ctx.payload["line"], "old_minor": old},
        undo_payload={"line": ctx.payload["line"], "old_minor": old},
        summary=f"New price for {ctx.payload['line']}.",
    )


@undoer(CHANGE_PRICE.key)
async def _restore(ctx: ExecutionContext) -> dict[str, Any]:
    u = ctx.undo_payload or {}
    await _set_price(ctx.services, ctx.business_id, u["line"], u.get("old_minor"))
    return {"restored": True}


@on("gtm.deal.changed", "strategy.price_tests", when=lambda d: d.get("status") in ("won", "lost"))
async def on_closed(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        business = await session.get(Business, ctx.business_id)
        if business is None:
            return None
        arm_tests = (
            await session.execute(
                select(PriceTest)
                .join(PriceArm, PriceArm.test_id == PriceTest.id)
                .where(PriceArm.deal_id == uuid.UUID(ctx.data["deal_id"]), PriceTest.status == "running")
            )
        ).scalars()
        out = {}
        for t in list(arm_tests):
            result = await evaluate(session, business, t)
            out[str(t.id)] = result["winner"] if result else "running"
        return out


# ---------------------------------------------------------------- board pack


def quarter_of(day: date) -> str:
    return f"{day.year}-Q{(day.month - 1) // 3 + 1}"


def quarter_bounds(period: str) -> tuple[date, date]:
    year, q = int(period[:4]), int(period[-1])
    start = date(year, 3 * (q - 1) + 1, 1)
    end = date(year + (q == 4), (3 * q) % 12 + 1, 1) - timedelta(days=1)
    return start, end


def quarter_name(period: str) -> str:
    """ "2026-Q4" as a person says it: October to December 2026."""
    start, end = quarter_bounds(period)
    return f"{start:%B} to {end:%B %Y}"


def board_emails(business: Business) -> list[str]:
    return [str(e) for e in ((business.settings or {}).get("strategy") or {}).get("board_emails") or []]


async def _sections(session: AsyncSession, business: Business, period: str) -> list[dict[str, str]]:
    """The seven parts of a pack, read from the records as they stand now."""
    from projectx.modules.finance.planning import CashForecast, ManagementReport
    from projectx.modules.gtm.sales import scorecard
    from projectx.modules.strategy.models import Objective
    from projectx.modules.strategy.risks import register
    from projectx.modules.strategy.service import company_numbers, find_risks, metric_value, objective_state
    from projectx.spine.bench.review import with_us
    from projectx.spine.brain import steer
    from projectx.spine.decisions.models import Decision

    start, end = quarter_bounds(period)
    numbers = await company_numbers(session, business.id)
    reports = list(
        (
            await session.execute(
                select(ManagementReport)
                .where(
                    ManagementReport.period >= start.strftime("%Y-%m"), ManagementReport.period <= end.strftime("%Y-%m")
                )
                .order_by(ManagementReport.period)
            )
        ).scalars()
    )
    forecasts = list(
        (
            await session.execute(
                select(CashForecast).where(
                    CashForecast.made_on >= start, CashForecast.made_on <= end, CashForecast.error_bp.is_not(None)
                )
            )
        ).scalars()
    )
    errors = [abs(int(f.error_bp)) for f in forecasts if f.error_bp is not None]
    today = today_in(business.timezone)
    objectives = list((await session.execute(select(Objective).where(Objective.status == "active"))).scalars())
    pending = list(
        (
            await session.execute(
                select(Decision)
                .where(Decision.status == "pending", ~with_us())
                .order_by(Decision.priority, Decision.created_at)
                .limit(10)
            )
        ).scalars()
    )
    card = await scorecard(session)
    # The register first (what people wrote down and scored), then what the rules see today and nobody has listed yet.
    listed = [r for r in await register(session) if r.status != "accepted"]
    keys = {r.key for r in listed}
    risk_lines = [r.title for r in listed] + [r.message for r in find_risks(numbers) if r.key not in keys]

    def money(minor: Any) -> str:
        return format_money(int(minor or 0), business.currency)

    flat: dict[str, Any] = {}
    for part in numbers.values():
        if isinstance(part, dict):
            flat.update(part)
    tn = steer.three_numbers(flat)
    churn = f"{_percent(tn['churn_rate'])}" if isinstance(tn["churn_rate"], int | float) else "not known yet"
    unknown = "not known yet"
    three = [  # these are always today's: the quarter's own figures are under "Month by month"
        f"As things stand on {today.day} {today:%B %Y}:",
        f"- Income this month: {money(tn['revenue_minor']) if tn['revenue_minor'] is not None else unknown}",
        f"- Profit this month: {money(tn['profit_minor']) if tn['profit_minor'] is not None else unknown}",
        f"- Customers lost in the last 30 days: {churn}",
    ]
    state = {"active": "on the way", "met": "reached", "missed": "missed"}
    sales = [f"- Deals won: {card['win_rate']:.0%} of those that closed" if card["win_rate"] is not None else ""]
    if card["days_lead_to_deal"] is not None:
        sales.append(f"- Typical time from lead to deal: {card['days_lead_to_deal']:.0f} days")
    if card["loss_reasons"]:
        sales.append(
            "- Why deals were lost: " + ", ".join(f"{k} ({v})" for k, v in list(card["loss_reasons"].items())[:3])
        )
    return [
        {"title": "The three numbers", "text": "\n".join(three)},
        {
            "title": "Forecast against actual",
            "text": (
                f"{len(errors)} cash forecasts checked; typical miss {sorted(errors)[len(errors) // 2] / 100:.1f}%."
                if errors
                else "No cash forecasts have come due for checking yet."
            ),
        },
        {
            "title": "Month by month",
            "text": "\n".join(
                f"- {r.period}: income {money(_pl(r).get('total_income_minor'))}, net {money(_pl(r).get('net_minor'))}"
                for r in reports
            )
            or "No month of this quarter has a report yet.",
        },
        {
            "title": "What we aim for",
            "text": "\n".join(
                f"- {o.title}: "
                + state.get(objective_state(o, metric_value(numbers, o.metric), today)[0], "on the way")
                + f" (by {o.due_date.day} {o.due_date:%b %Y})"
                for o in objectives
            )
            or "No targets are running.",
        },
        {
            "title": "Top risks",
            "text": "\n".join(f"- {line}" for line in risk_lines[:5]) or "Nothing stands out.",
        },
        {
            "title": "Sales",
            "text": "\n".join(s for s in sales if s) or "No deals have closed yet.",
        },
        {
            "title": "Decisions waiting",
            "text": "\n".join(f"- {d.title}" for d in pending) or "Nothing waiting.",
        },
    ]


async def build_pack(session: AsyncSession, business: Business, period: str) -> BoardPack:
    if quarter_bounds(period)[0] > today_in(business.timezone):
        raise ValidationFailed("That quarter hasn't started yet", extra={"field": "period"})
    if await session.scalar(select(BoardPack.id).where(BoardPack.period == period)):
        raise Conflict("This quarter's pack already exists")
    pack = BoardPack(business_id=business.id, period=period, sections=await _sections(session, business, period))
    session.add(pack)
    await session.flush()
    await append(
        session,
        business_id=business.id,
        type="strategy.board_pack.built",
        actor=AGENT,
        subject=("board_pack", pack.id),
        data={"ref_id": str(pack.id), "status": "built"},
    )
    if board_emails(business):
        await ask_to_send(session, business, pack)
    return pack


async def is_waiting(session: AsyncSession, pack: BoardPack) -> bool:
    """Is a card to send this pack waiting for a yes right now?"""
    from projectx.spine.decisions.models import Decision

    if pack.decision_id is None:
        return False
    return await session.scalar(select(Decision.status).where(Decision.id == pack.decision_id)) == "pending"


async def ask_to_send(session: AsyncSession, business: Business, pack: BoardPack) -> BoardPack:
    """Make the card that sends a pack: when it is built, or later for one built before the board was known or whose
    card was turned down."""
    board = board_emails(business)
    if pack.status == "sent":
        raise Conflict("This pack has been sent")
    if not board:
        raise ValidationFailed("Say who gets it first: add at least one address")
    if await is_waiting(session, pack):
        raise Conflict("Sending this pack is already waiting for a yes")
    ended = quarter_bounds(pack.period)[1] < today_in(business.timezone)
    res = await decisions.propose(
        session,
        business.id,
        decisions.Proposal(
            action_type=SEND_BOARD_PACK.key,
            title=f"Email the board report for {quarter_name(pack.period)} to {_people(len(board))}",
            payload={"pack_id": str(pack.id)},
            preview={"text": render(business, pack)[:4000]},
            why_now="Those three months are over."
            if ended
            else "The three months are still running: this is it so far.",
            if_no="Nobody gets the report.",
            subject=("board_pack", pack.id),
            requested_by="pack:strategy.board",
            priority=30,
        ),
    )
    pack.decision_id = res.decision_id
    return pack


async def refresh_pack(session: AsyncSession, business: Business, pack: BoardPack) -> BoardPack:
    """Read the records again for a pack that has not gone out. Never while its card waits: what the founder says
    yes to is what is sent."""
    if pack.status == "sent":
        raise Conflict("This pack has been sent, so it stays as it was")
    if await is_waiting(session, pack):
        raise Conflict("Sending this pack is waiting for a yes. Answer that card first.")
    pack.sections = await _sections(session, business, pack.period)
    return pack


def _percent(share: float) -> str:
    """0% and 4%, but 2.5% when the half matters."""
    return f"{share:.1%}".replace(".0%", "%")


def _people(n: int) -> str:
    return "one person" if n == 1 else f"{n} people"


def _pl(report: Any) -> dict[str, Any]:
    return dict((report.body or {}).get("profit_and_loss") or {})


def render(business: Business, pack: BoardPack) -> str:
    out = [f"# {business.name}: board report for {quarter_name(pack.period)}", ""]
    for s in pack.sections:
        out += [f"## {s['title']}", "", s["text"], ""]
    return "\n".join(out).strip() + "\n"


@executor(SEND_BOARD_PACK.key)
async def _send_pack(ctx: ExecutionContext) -> ExecutionResult:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        pack = await session.get(BoardPack, uuid.UUID(ctx.payload["pack_id"]), with_for_update=True)
        business = await session.get(Business, ctx.business_id)
        if pack is None or business is None:
            raise NotFound("Board pack not found")
        if pack.status == "sent":
            return ExecutionResult(data={"pack_id": str(pack.id), "already": True})
        board = board_emails(business)
        text = render(business, pack)
        for to in board:
            await queue_email(
                session,
                to=str(to),
                subject=f"{business.name}: board report for {quarter_name(pack.period)}",
                text=text,
                html="<pre>" + text.replace("&", "&amp;").replace("<", "&lt;") + "</pre>",
                business_id=business.id,
            )
        pack.status, pack.sent_at = "sent", utcnow()
        await append(
            session,
            business_id=business.id,
            type="strategy.board_pack.sent",
            actor=AGENT,
            subject=("board_pack", pack.id),
            data={"ref_id": str(pack.id), "status": "sent"},
        )
        return ExecutionResult(data={"pack_id": str(pack.id), "sent_to": len(board)}, summary="Board pack sent.")


async def weekly(services: Services, business_id: uuid.UUID) -> None:
    """In the first weeks of a quarter, put last quarter's pack together once."""
    async with services.db.tenant(business_id) as session:
        business = await session.get(Business, business_id)
        if business is None:
            return
        today = today_in(business.timezone)
        last = quarter_of(quarter_bounds(quarter_of(today))[0] - timedelta(days=1))
        if quarter_bounds(quarter_of(today))[0] + timedelta(days=21) < today:
            return
        if await session.scalar(select(func.count()).select_from(BoardPack).where(BoardPack.period == last)):
            return
        await build_pack(session, business, last)
