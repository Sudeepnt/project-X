"""The prepaid wallet for Project X human help.

The founder tops up a small amount ($15 or $20, say) through a hosted checkout. Each touch by a Project X operator
takes a few cents from it. Nothing is charged to a bank or card per touch.

Money moves in three steps so a touch is never charged twice and never charged for work nobody did:
hold (when the item reaches an operator) → charge (when the operator finishes it) or release (when it is handed
back, withdrawn, or the founder does it first). Every movement is an append-only entry with the balance after it.
The balance changes only from verified payment webhooks, never from the browser returning from checkout.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import ValidationFailed
from projectx.kernel.money import format_money
from projectx.settings import Settings
from projectx.spine.bench.models import Wallet, WalletEntry
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.notifications.service import notify

if TYPE_CHECKING:
    from projectx.services import Services

SYSTEM = Actor.system("wallet")
PURPOSE = "help_wallet_topup"
LOW_TOUCHES = 5  # warn when the wallet covers fewer touches than this


class WalletChanged(EventData):
    entry: str  # topup | hold | release | charge | refund | adjust
    amount_minor: int
    balance_minor: int
    held_minor: int
    item_id: str | None = None


register_event("spine.wallet.changed", "The human-help wallet moved", WalletChanged)


async def get(session: AsyncSession, business_id: uuid.UUID, *, lock: bool = False) -> Wallet | None:
    stmt = select(Wallet).where(Wallet.business_id == business_id)
    if lock:
        stmt = stmt.with_for_update()
    found: Wallet | None = await session.scalar(stmt.execution_options(populate_existing=True))
    return found


async def ensure(session: AsyncSession, business_id: uuid.UUID, settings: Settings) -> Wallet:
    await session.execute(
        insert(Wallet)
        .values(business_id=business_id, currency="USD", touch_price_minor=settings.help_touch_price_usd_cents)
        .on_conflict_do_nothing(index_elements=[Wallet.business_id])
    )
    wallet = await get(session, business_id, lock=True)
    assert wallet is not None
    return wallet


def available(wallet: Wallet | None) -> int:
    return 0 if wallet is None else wallet.balance_minor - wallet.held_minor


def can_pay_touch(wallet: Wallet | None) -> bool:
    return wallet is not None and wallet.touch_price_minor > 0 and available(wallet) >= wallet.touch_price_minor


def view(wallet: Wallet | None, settings: Settings) -> dict[str, Any]:
    price = wallet.touch_price_minor if wallet and wallet.touch_price_minor else settings.help_touch_price_usd_cents
    avail = available(wallet)
    return {
        "currency": wallet.currency if wallet else "USD",
        "balance_minor": wallet.balance_minor if wallet else 0,
        "held_minor": wallet.held_minor if wallet else 0,
        "available_minor": avail,
        "touch_price_minor": price,
        "touches_left": avail // price if price > 0 else None,
        "topup_options_minor": sorted(int(a) for a in settings.dodo_wallet_product_ids)
        or list(settings.help_topup_usd_cents),
        "can_top_up": settings.dodo_api_key is not None and bool(settings.dodo_wallet_product_ids),
        "low": wallet is not None and price > 0 and avail < price * LOW_TOUCHES,
    }


async def _entry(
    session: AsyncSession,
    wallet: Wallet,
    kind: str,
    amount: int,
    *,
    item_id: uuid.UUID | None = None,
    provider_ref: str | None = None,
    note: str = "",
    by: uuid.UUID | None = None,
    actor: Actor = SYSTEM,
) -> None:
    session.add(
        WalletEntry(
            business_id=wallet.business_id,
            kind=kind,
            amount_minor=amount,
            balance_after=wallet.balance_minor,
            held_after=wallet.held_minor,
            item_id=item_id,
            provider_ref=provider_ref,
            note=note[:300],
            created_by=by,
        )
    )
    await append(
        session,
        business_id=wallet.business_id,
        type="spine.wallet.changed",
        actor=actor,
        data={
            "entry": kind,
            "amount_minor": amount,
            "balance_minor": wallet.balance_minor,
            "held_minor": wallet.held_minor,
            "item_id": str(item_id) if item_id else None,
        },
    )


async def hold(session: AsyncSession, business_id: uuid.UUID, item_id: uuid.UUID) -> int | None:
    """Set aside one touch for this item. None when the wallet can't pay for it."""
    wallet = await get(session, business_id, lock=True)
    if wallet is None or not can_pay_touch(wallet):
        return None
    price = wallet.touch_price_minor
    wallet.held_minor += price
    await _entry(session, wallet, "hold", price, item_id=item_id)
    return price


async def release(session: AsyncSession, business_id: uuid.UUID, item_id: uuid.UUID, amount: int, note: str) -> None:
    wallet = await get(session, business_id, lock=True)
    if wallet is None or amount <= 0:
        return
    wallet.held_minor = max(0, wallet.held_minor - amount)
    await _entry(session, wallet, "release", amount, item_id=item_id, note=note)


async def charge(
    session: AsyncSession, business_id: uuid.UUID, item_id: uuid.UUID, amount: int, *, low_touches: int
) -> None:
    """Turn the item's hold into a charge, and warn the founder once when the wallet runs low."""
    wallet = await get(session, business_id, lock=True)
    if wallet is None or amount <= 0:
        return
    wallet.held_minor = max(0, wallet.held_minor - amount)
    wallet.balance_minor -= amount
    await _entry(session, wallet, "charge", amount, item_id=item_id, note="Project X human touch")
    price = wallet.touch_price_minor
    if price > 0 and available(wallet) < price * low_touches and not wallet.low_warned:
        wallet.low_warned = True
        await notify(
            session,
            business_id,
            kind="wallet.low",
            level="warning",
            title="Your human-help wallet is running low",
            body=f"About {max(available(wallet), 0) // price} Project X touches left. Top up to keep sending work "
            "to a Project X person; without it, that work comes back to you.",
            link="/help",
        )


async def credit_topup(
    session: AsyncSession, business_id: uuid.UUID, amount: int, provider_ref: str, settings: Settings
) -> bool:
    """Add a paid top-up once (the same payment id never credits twice). Fixes the touch price at today's price."""
    wallet = await ensure(session, business_id, settings)
    seen = await session.scalar(
        select(WalletEntry.id).where(WalletEntry.business_id == business_id, WalletEntry.provider_ref == provider_ref)
    )
    if seen is not None:
        return False
    wallet.balance_minor += amount
    wallet.touch_price_minor = settings.help_touch_price_usd_cents
    if available(wallet) >= wallet.touch_price_minor * LOW_TOUCHES:
        wallet.low_warned = False
    await _entry(session, wallet, "topup", amount, provider_ref=provider_ref, note="Top-up")
    went = await _send_what_waited(session, business_id)
    await notify(
        session,
        business_id,
        kind="wallet.topped_up",
        title=f"Wallet topped up: {format_money(amount, wallet.currency)}",
        body=("1 thing that waited for it is" if went == 1 else f"{went} things that waited for it are")
        + " with the Project X team now."
        if went
        else "Project X people can take the work you send them.",
        link="/help",
    )
    return True


async def _send_what_waited(session: AsyncSession, business_id: uuid.UUID) -> int:
    from projectx.spine.bench.service import send_once_paid  # it uses this module

    return await send_once_paid(session, business_id)


async def adjust(
    session: AsyncSession, business_id: uuid.UUID, amount: int, note: str, by: uuid.UUID, settings: Settings
) -> Wallet:
    """Staff only: a credit (we pay for our own mistakes) or a correction. Positive adds, negative takes away."""
    if amount == 0 or not note.strip():
        raise ValidationFailed("Give an amount and a reason")
    wallet = await ensure(session, business_id, settings)
    if wallet.balance_minor + amount < wallet.held_minor:
        raise ValidationFailed("That would take the wallet below what is already held for open work")
    wallet.balance_minor += amount
    await _entry(
        session, wallet, "refund" if amount > 0 else "adjust", abs(amount), note=note, by=by, actor=Actor.user(by)
    )
    if amount > 0:
        await _send_what_waited(session, business_id)
    return wallet


def product_for_amount(settings: Settings, amount: int) -> str:
    product = settings.dodo_wallet_product_ids.get(str(amount))
    if not product:
        raise ValidationFailed("Pick one of the top-up amounts on offer")
    return product


def amount_for_product(settings: Settings, product_id: str | None) -> int | None:
    return next((int(a) for a, pid in settings.dodo_wallet_product_ids.items() if pid == product_id), None)


def is_topup_event(event: dict[str, Any]) -> bool:
    data: dict[str, Any] = event.get("data") or {}
    return (data.get("metadata") or {}).get("purpose") == PURPOSE


async def apply_payment_event(
    session: AsyncSession, settings: Settings, event: dict[str, Any], business_id: uuid.UUID
) -> str:
    """A payment webhook for a wallet top-up. The amount comes from our own price list for the product paid for,
    never from the event's metadata."""
    kind = str(event.get("type", ""))
    data: dict[str, Any] = event.get("data") or {}
    if kind == "payment.succeeded":
        cart = data.get("product_cart") or []
        product_id = (cart[0] or {}).get("product_id") if cart else None
        amount = amount_for_product(settings, product_id)
        payment_id = str(data.get("payment_id") or "")
        if amount is None or not payment_id:
            return "wallet_unknown_product"
        credited = await credit_topup(session, business_id, amount, f"dodo:{payment_id}", settings)
        return "wallet_credited" if credited else "wallet_duplicate"
    if kind == "payment.failed":
        await notify(
            session,
            business_id,
            kind="wallet.topup_failed",
            level="warning",
            title="Your wallet top-up didn't go through",
            body="Nothing was added and nothing was charged. Try again or use another card.",
            link="/help",
        )
        return "wallet_payment_failed"
    return "ignored"


async def entries(session: AsyncSession, business_id: uuid.UUID, limit: int = 100) -> list[dict[str, Any]]:
    rows = (
        await session.scalars(
            select(WalletEntry)
            .where(WalletEntry.business_id == business_id)
            .order_by(WalletEntry.created_at.desc(), WalletEntry.id.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "id": str(e.id),
            "kind": e.kind,
            "amount_minor": e.amount_minor,
            "balance_after": e.balance_after,
            "held_after": e.held_after,
            "item_id": str(e.item_id) if e.item_id else None,
            "note": e.note,
            "at": e.created_at.isoformat(),
        }
        for e in rows
    ]


async def start_topup(
    session: AsyncSession, services: Services, business_id: uuid.UUID, amount: int, *, email: str, name: str
) -> dict[str, Any]:
    """A hosted checkout page for a one-time top-up. The money arrives only through the verified webhook."""
    from projectx.spine.billing import service as billing

    product = product_for_amount(services.settings, amount)
    dodo = billing.client(services)
    await billing.subscription_of(session, business_id)  # so the webhook can find whose payment it is
    await ensure(session, business_id, services.settings)
    checkout = await dodo.create_checkout(
        product_id=product,
        email=email,
        name=name,
        return_url=f"{services.settings.web_url}/b/{business_id}/help?topup=done",
        metadata={"business_id": str(business_id), "purpose": PURPOSE, "amount_minor": str(amount)},
    )
    return {"url": checkout["checkout_url"]}
