"""Partners, listings, review, installs, the runtime that turns ledger events into proposals, monthly charges, and
signals from partners' own systems (the physical layer: a warehouse saying an order left, a till saying stock is
low).

- A partner signs up once and gets a slug; their pack keys start with it.
- A listing holds versions. Each version is checked by the kit when it is saved; only a clean one can be sent for
  review, and only staff approve. An approved version is immutable; a new one starts as a draft.
- A business installs a live listing (the owner; a paid one only after confirming the monthly price). Installing
  starts reading the ledger from that moment, adds a country pack's compliance rules to the business's calendar, and
  gives the partner's system a signing secret for signals.
- Every few minutes each install reads its new ledger events, and every trigger that fires becomes a proposal that
  the policy engine handles like any other (asks first, runs alone, or is refused).
- Signals arrive signed. They are stored with the install and recorded in the ledger as kind and status only, so a
  pack can react to them and no personal data enters the ledger.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta
from html import escape
from typing import Any

import structlog
from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from projectx.db.base import Base, IdMixin, TenantMixin, TimestampMixin
from projectx.kernel import keys
from projectx.kernel.errors import Conflict, Forbidden, NotFound, ValidationFailed
from projectx.kernel.money import format_money
from projectx.kernel.time import utcnow
from projectx.services import Services
from projectx.spine.jobs.registry import periodic
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.marketplace import kit
from projectx.spine.tenancy.models import Business

log = structlog.get_logger("marketplace")
MAX_EVENTS_PER_RUN = 500


class PackPartner(IdMixin, TimestampMixin, Base):
    """A company that builds packs. Platform-wide: listings are seen by every business."""

    __tablename__ = "pack_partners"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    email: Mapped[str] = mapped_column(String(320))
    share_bp: Mapped[int] = mapped_column(Integer, default=7000)  # the partner's share of what installs pay
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | suspended


class PackListing(IdMixin, TimestampMixin, Base):
    __tablename__ = "pack_listings"

    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pack_partners.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(110), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    module: Mapped[str] = mapped_column(String(30))
    country: Mapped[str | None] = mapped_column(String(2))
    price_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # a month, in USD cents; 0 is free
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | live | withdrawn
    live_version: Mapped[int | None] = mapped_column(Integer)
    installs: Mapped[int] = mapped_column(Integer, default=0)
    rating_sum: Mapped[int] = mapped_column(Integer, default=0)
    rating_count: Mapped[int] = mapped_column(Integer, default=0)


class PackVersion(IdMixin, TimestampMixin, Base):
    __tablename__ = "pack_versions"
    __table_args__ = (Index("uq_pack_versions", "listing_id", "version", unique=True),)

    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pack_listings.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    manifest: Mapped[dict[str, Any]] = mapped_column(default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(default=dict)  # the kit's checks
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | in_review | approved | rejected
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[uuid.UUID | None]
    reviewed_at: Mapped[datetime | None]
    price_minor: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")  # what it asks once approved


class PackInstall(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "pack_installs"
    __table_args__ = (Index("uq_pack_installs_listing", "business_id", "listing_id", unique=True),)

    listing_id: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | removed
    cursor_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    price_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    rules: Mapped[list[Any]] = mapped_column(default=list)  # compliance rule keys this install added
    rating: Mapped[int | None] = mapped_column(Integer)
    proposed: Mapped[int] = mapped_column(Integer, default=0)


class PackEarning(IdMixin, TimestampMixin, Base):
    """What a partner is owed for one install in one month: their share of its price. Names no business: a partner
    never learns who uses their pack. Kept, like any record of money."""

    __tablename__ = "pack_earnings"
    __table_args__ = (
        Index("uq_pack_earnings", "install_id", "period", unique=True),
        Index("ix_pack_earnings_partner", "partner_id", "paid_at"),
    )

    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pack_partners.id", ondelete="CASCADE"))
    listing_id: Mapped[uuid.UUID]
    install_id: Mapped[uuid.UUID]
    period: Mapped[str] = mapped_column(String(7))  # "2026-12"
    amount_minor: Mapped[int] = mapped_column(BigInteger)  # USD cents, like every pack price
    paid_at: Mapped[datetime | None]
    paid_reference: Mapped[str] = mapped_column(String(200), default="", server_default="")


class PartnerSignal(IdMixin, TenantMixin, TimestampMixin, Base):
    __tablename__ = "pack_signals"
    __table_args__ = (Index("ix_pack_signals_install", "business_id", "install_id"),)

    install_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(40))
    ref: Mapped[str] = mapped_column(String(100), default="")
    status: Mapped[str] = mapped_column(String(40), default="")
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)  # the partner's details; never copied to the ledger


class InstallEvent(EventData):
    install_id: str
    pack: str
    status: str


class SignalEvent(EventData):
    install_id: str
    pack: str
    kind: str
    ref: str = ""
    status: str = ""


register_event("marketplace.pack.changed", "A marketplace pack was installed, removed or proposed work", InstallEvent)
register_event(
    "marketplace.partner.signal", "A partner's own system reported something (kind and status only)", SignalEvent
)


# ---------------------------------------------------------------- partners and listings


async def become_partner(session: AsyncSession, user_id: uuid.UUID, name: str, email: str) -> PackPartner:
    if await session.scalar(select(PackPartner.id).where(PackPartner.user_id == user_id)):
        raise Conflict("You're already a partner")
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "partner"
    slug = base
    while await session.scalar(select(PackPartner.id).where(PackPartner.slug == slug)):
        slug = f"{base}-{secrets.token_hex(2)}"
    p = PackPartner(user_id=user_id, name=name[:200], slug=slug, email=email[:320])
    session.add(p)
    await session.flush()
    return p


async def partner_of(session: AsyncSession, user_id: uuid.UUID) -> PackPartner:
    p = await session.scalar(select(PackPartner).where(PackPartner.user_id == user_id))
    if p is None:
        raise Forbidden("Sign up as a partner first", code="not_partner")
    if p.status != "active":
        raise Forbidden("This partner account is suspended")
    return p


async def save_version(
    session: AsyncSession, partner: PackPartner, manifest: dict[str, Any], *, price_minor: int = 0
) -> tuple[PackListing, PackVersion]:
    """Create the listing on the first save; each save after an approved version starts a new draft version. What
    businesses see of a skill on offer (its name, words and price) changes only when we approve the new version."""
    report = kit.check(manifest, partner_slug=partner.slug)
    key = str(manifest.get("key", ""))
    listing = await session.scalar(select(PackListing).where(PackListing.key == key).with_for_update())
    if listing is not None and listing.partner_id != partner.id:
        raise Forbidden("That key belongs to another partner")
    if price_minor < 0 or price_minor > 1_000_000:
        raise ValidationFailed("The monthly price is between 0 and 10,000.00")
    if listing is None:
        if not kit.KEY.match(key) or not key.startswith(f"{partner.slug}."):
            raise ValidationFailed(f"key must look like “{partner.slug}.<name>”")
        listing = PackListing(
            partner_id=partner.id,
            key=key,
            title=str(manifest.get("title", key))[:200],
            module=str(manifest.get("module", ""))[:30],
        )
        session.add(listing)
        await session.flush()
    if listing.live_version is None:
        _show(listing, manifest, price_minor)
    latest = await session.scalar(
        select(PackVersion).where(PackVersion.listing_id == listing.id).order_by(PackVersion.version.desc()).limit(1)
    )
    if latest is not None and latest.status in ("draft", "rejected"):
        latest.manifest, latest.report, latest.status, latest.review_note = manifest, report, "draft", ""
        latest.price_minor = price_minor
        return listing, latest
    if latest is not None and latest.status == "in_review":
        raise Conflict("A version is waiting for review; wait for the answer before changing it")
    v = PackVersion(
        listing_id=listing.id,
        version=(latest.version + 1) if latest else 1,
        manifest=manifest,
        report=report,
        price_minor=price_minor,
    )
    session.add(v)
    await session.flush()
    return listing, v


def _show(listing: PackListing, manifest: dict[str, Any], price_minor: int) -> None:
    """Put a version's own words and price on the listing."""
    listing.title = str(manifest.get("title", listing.title))[:200]
    listing.description = str(manifest.get("description", ""))[:4000]
    listing.module = str(manifest.get("module", listing.module))[:30]
    listing.country = manifest.get("country") or None
    listing.price_minor = price_minor


async def submit(session: AsyncSession, partner: PackPartner, listing_id: uuid.UUID) -> PackVersion:
    listing = await session.get(PackListing, listing_id)
    if listing is None or listing.partner_id != partner.id:
        raise NotFound("Listing not found")
    v = await session.scalar(
        select(PackVersion)
        .where(PackVersion.listing_id == listing.id)
        .order_by(PackVersion.version.desc())
        .limit(1)
        .with_for_update()
    )
    if v is None or v.status != "draft":
        raise Conflict("Nothing to submit")
    report = kit.check(v.manifest, partner_slug=partner.slug)  # re-run: the platform may have changed since
    v.report = report
    if not report["ok"]:
        raise ValidationFailed("Fix the kit's problems first: " + "; ".join(report["problems"][:5]))
    v.status = "in_review"
    return v


async def review(
    session: AsyncSession, settings: Any, version_id: uuid.UUID, *, approve: bool, note: str, staff_id: uuid.UUID
) -> PackVersion:
    v = await session.get(PackVersion, version_id, with_for_update=True)
    if v is None or v.status != "in_review":
        raise NotFound("No version waiting for review")
    listing = await session.get(PackListing, v.listing_id, with_for_update=True)
    assert listing is not None
    v.status, v.review_note, v.reviewed_by, v.reviewed_at = (
        ("approved" if approve else "rejected"),
        note[:2000],
        staff_id,
        utcnow(),
    )
    if approve:
        _show(listing, v.manifest, v.price_minor)
        listing.status, listing.live_version = "live", v.version
    p = await session.get(PackPartner, listing.partner_id)
    if p is not None:
        title = str(v.manifest.get("title") or listing.title)
        said = f" We wrote: {note.strip()}" if note.strip() else ""
        await tell(
            session,
            settings,
            p,
            f"“{title}” is on offer" if approve else f"“{title}” needs a change",
            (
                f"We read “{title}”, and businesses can add it now."
                if approve
                else f"We read “{title}” and it can't go on offer yet."
            )
            + said,
        )
    return v


async def earn(session: AsyncSession, install: PackInstall, period: str) -> None:
    """The partner's share of a month that was just charged."""
    listing = await session.get(PackListing, install.listing_id)
    partner = await session.get(PackPartner, listing.partner_id) if listing else None
    if listing is None or partner is None:
        return
    session.add(
        PackEarning(
            partner_id=partner.id,
            listing_id=listing.id,
            install_id=install.id,
            period=period,
            amount_minor=install.price_minor * partner.share_bp // 10_000,
        )
    )


async def earnings(session: AsyncSession, partner_id: uuid.UUID) -> dict[str, Any]:
    """Month by month, newest first, and what is still owed."""
    rows = await session.execute(
        select(
            PackEarning.period,
            func.sum(PackEarning.amount_minor),
            func.count(),
            func.coalesce(func.sum(PackEarning.amount_minor).filter(PackEarning.paid_at.is_(None)), 0),
            func.max(PackEarning.paid_at),
        )
        .where(PackEarning.partner_id == partner_id)
        .group_by(PackEarning.period)
        .order_by(PackEarning.period.desc())
    )
    months = [
        {
            "period": period,
            "amount_minor": int(total),
            "businesses": int(n),
            "owed_minor": int(owed),
            "paid_at": paid_at.isoformat() if paid_at and not owed else None,
        }
        for period, total, n, owed, paid_at in rows.all()
    ]
    return {"currency": "USD", "owed_minor": sum(m["owed_minor"] for m in months), "months": months[:36]}


async def owed(session: AsyncSession) -> list[dict[str, Any]]:
    """Every partner we owe money, the largest first: for our staff, who pay by hand."""
    total = func.sum(PackEarning.amount_minor)
    rows = await session.execute(
        select(PackPartner, total, func.min(PackEarning.period), func.max(PackEarning.period))
        .join(PackEarning, PackEarning.partner_id == PackPartner.id)
        .where(PackEarning.paid_at.is_(None))
        .group_by(PackPartner.id)
        .order_by(total.desc())
    )
    return [
        {
            "partner_id": str(p.id),
            "name": p.name,
            "email": p.email,
            "owed_minor": int(amount),
            "currency": "USD",
            "from": first,
            "through": last,
        }
        for p, amount, first, last in rows.all()
    ]


async def mark_paid(
    session: AsyncSession, settings: Any, partner_id: uuid.UUID, *, through: str, amount_minor: int, reference: str
) -> int:
    """Staff paid a partner outside of here: close the months it covers. The amount typed must be the amount owed,
    so a month added meanwhile is never closed by mistake."""
    p = await session.get(PackPartner, partner_id, with_for_update=True)
    if p is None:
        raise NotFound("Partner not found")
    rows = list(
        await session.scalars(
            select(PackEarning)
            .where(PackEarning.partner_id == p.id, PackEarning.paid_at.is_(None), PackEarning.period <= through)
            .with_for_update()
        )
    )
    total = sum(r.amount_minor for r in rows)
    if not rows or total != amount_minor:
        raise Conflict("What we owe them has changed. Look at the amount again.")
    now, month = utcnow(), datetime.strptime(through, "%Y-%m")
    for r in rows:
        r.paid_at, r.paid_reference = now, reference[:200]
    await tell(
        session,
        settings,
        p,
        "We paid you",
        f"We sent you {format_money(total, 'USD')} for your skills, up to {month:%B %Y}."
        + (f" The reference is {reference}." if reference else ""),
    )
    return total


async def tell(session: AsyncSession, settings: Any, p: PackPartner, subject: str, text: str) -> None:
    from projectx.spine.lifecycle import queue_email

    link = f"{settings.web_url}/sell-a-skill"
    html = "".join(f"<p>{escape(part)}</p>" for part in (f"Hello {p.name},", text))
    await queue_email(
        session,
        to=p.email,
        subject=subject,
        text=f"Hello {p.name},\n\n{text}\n\n{link}\n",
        html=f'{html}<p><a href="{escape(link)}">Open your skills</a></p>',
    )


def listing_view(listing: PackListing, partner_name: str | None = None) -> dict[str, Any]:
    return {
        "id": str(listing.id),
        "key": listing.key,
        "title": listing.title,
        "description": listing.description,
        "module": listing.module,
        "country": listing.country,
        "price_minor": listing.price_minor,
        "currency": "USD",
        "status": listing.status,
        "live_version": listing.live_version,
        "installs": listing.installs,
        "rating": round(listing.rating_sum / listing.rating_count, 2) if listing.rating_count else None,
        "partner": partner_name,
    }


async def catalog(
    session: AsyncSession, *, country: str | None = None, module: str | None = None
) -> list[dict[str, Any]]:
    q = (
        select(PackListing, PackPartner.name)
        .join(PackPartner, PackPartner.id == PackListing.partner_id)
        .where(PackListing.status == "live", PackPartner.status == "active")
    )
    if country:
        q = q.where((PackListing.country == country.upper()) | PackListing.country.is_(None))
    if module:
        q = q.where(PackListing.module == module)
    rows = (await session.execute(q.order_by(PackListing.installs.desc(), PackListing.title))).all()
    return [listing_view(lst, name) for lst, name in rows]


async def live_manifest(session: AsyncSession, listing_id: uuid.UUID, version: int) -> kit.Manifest:
    v = await session.scalar(
        select(PackVersion).where(PackVersion.listing_id == listing_id, PackVersion.version == version)
    )
    if v is None or v.status != "approved":
        raise NotFound("That version isn't approved")
    return kit.Manifest.model_validate(v.manifest)


def reach(m: kit.Manifest) -> dict[str, Any]:
    """What a pack may see and what it may ask to do, in words, for the person deciding whether to install it."""
    from projectx.spine.ledger.events import _REGISTRY as EVENTS
    from projectx.spine.policy.actions import get_action

    actions = {t.propose.action: get_action(t.propose.action) for t in m.triggers}
    return {
        "may_see": [
            {
                "key": key,
                "what": EVENTS[key].description if key in EVENTS else key,
                "details": sorted(kit._fields(EVENTS.get(key))),
            }
            for key in sorted({t.event for t in m.triggers})
        ],
        "may_do": [
            {
                "key": key,
                "title": a.title if a else key,
                "description": a.description if a else "",
                "most": a.max_level.slug if a else "never",
                "moves_money": bool(a and a.moves_money),
                "can_be_undone": bool(a and a.reversible),
            }
            for key, a in sorted(actions.items())
        ],
    }


# ---------------------------------------------------------------- installs


def signal_secret(services: Services, business_id: uuid.UUID, install_id: uuid.UUID) -> str:
    """The secret a partner's system signs its signals with; derived, so nothing secret is stored."""
    key = keys.lasting(services.settings, "pack-signal").encode()
    return hmac.new(key, b"pack-signal:" + business_id.bytes + install_id.bytes, hashlib.sha256).hexdigest()


async def install(
    services: Services, business: Business, listing_id: uuid.UUID, *, confirm_cost: bool, actor: Actor
) -> tuple[PackInstall, str]:
    from projectx.modules.compliance.service import ComplianceRule
    from projectx.spine.desk.models import PlatformCharge
    from projectx.spine.ledger.models import LedgerEvent

    async with services.db.session() as session:
        listing = await session.get(PackListing, listing_id)
        if listing is None or listing.status != "live" or listing.live_version is None:
            raise NotFound("That pack isn't available")
        manifest = await live_manifest(session, listing.id, listing.live_version)
        price, key, version = listing.price_minor, listing.key, listing.live_version
    if price > 0 and not confirm_cost:
        raise ValidationFailed(f"This pack costs {price / 100:,.2f} USD a month. Confirm the cost to install it.")
    async with services.db.tenant(business.id) as session:
        found = await session.scalar(select(PackInstall).where(PackInstall.listing_id == listing_id).with_for_update())
        if found is not None and found.status == "active":
            raise Conflict("Already installed")
        cursor = int(await session.scalar(select(func.coalesce(func.max(LedgerEvent.seq), 0))) or 0)
        if found is None:
            found = PackInstall(business_id=business.id, listing_id=listing_id, version=version)
            session.add(found)
        found.status, found.version, found.cursor_seq, found.price_minor = "active", version, cursor, price
        added = []
        existing = set((await session.execute(select(ComplianceRule.key))).scalars())
        for r in manifest.compliance_rules:
            rkey = f"p_{r.key}"[:60]
            if rkey in existing:
                continue
            session.add(
                ComplianceRule(
                    business_id=business.id,
                    key=rkey,
                    title=r.title,
                    authority=r.authority,
                    area=r.area,
                    kind=r.kind,
                    monthly_day=r.monthly_day,
                    quarterly_offset_days=r.quarterly_offset_days,
                    yearly=[list(x) for x in r.yearly],
                )
            )
            added.append(rkey)
        found.rules = added
        await session.flush()
        period = utcnow().strftime("%Y-%m")
        paid = await session.scalar(  # removed and added again in the same month: that month is charged only once
            select(PlatformCharge.id).where(
                PlatformCharge.kind == "marketplace",
                PlatformCharge.ref_id == found.id,
                PlatformCharge.period == period,
            )
        )
        if price > 0 and paid is None:
            session.add(
                PlatformCharge(
                    business_id=business.id,
                    kind="marketplace",
                    ref_type="pack_install",
                    ref_id=found.id,
                    period=period,
                    amount_minor=price,
                    currency="USD",
                    note=f"Pack {key}",
                )
            )
            await earn(session, found, period)
        await append(
            session,
            business_id=business.id,
            type="marketplace.pack.changed",
            actor=actor,
            subject=("pack_install", found.id),
            data={"install_id": str(found.id), "pack": key, "status": "installed"},
        )
        install_id = found.id
    async with services.db.session() as session:
        listing = await session.get(PackListing, listing_id, with_for_update=True)
        if listing is not None:
            listing.installs += 1
    async with services.db.tenant(business.id) as session:
        row = await session.get(PackInstall, install_id)
        assert row is not None
        session.expunge(row)
    return row, signal_secret(services, business.id, install_id)


async def uninstall(services: Services, business: Business, install_id: uuid.UUID, actor: Actor) -> None:
    from sqlalchemy import delete

    from projectx.modules.compliance.service import ComplianceRule

    async with services.db.tenant(business.id) as session:
        row = await session.get(PackInstall, install_id, with_for_update=True)
        if row is None or row.status != "active":
            raise NotFound("Not installed")
        row.status = "removed"
        if row.rules:
            await session.execute(delete(ComplianceRule).where(ComplianceRule.key.in_(row.rules)))
        listing_id, rules = row.listing_id, row.rules
        row.rules = []
        await append(
            session,
            business_id=business.id,
            type="marketplace.pack.changed",
            actor=actor,
            subject=("pack_install", row.id),
            data={"install_id": str(row.id), "pack": str(listing_id), "status": "removed"},
        )
    async with services.db.session() as session:
        listing = await session.get(PackListing, listing_id, with_for_update=True)
        if listing is not None and listing.installs > 0:
            listing.installs -= 1
    log.info("marketplace.uninstalled", rules_removed=len(rules))


async def rate(services: Services, business: Business, install_id: uuid.UUID, stars: int) -> None:
    if not 1 <= stars <= 5:
        raise ValidationFailed("Stars are 1 to 5")
    async with services.db.tenant(business.id) as session:
        row = await session.get(PackInstall, install_id, with_for_update=True)
        if row is None:
            raise NotFound("Not installed")
        before, row.rating = row.rating, stars
        listing_id = row.listing_id
    async with services.db.session() as session:
        listing = await session.get(PackListing, listing_id, with_for_update=True)
        if listing is not None:
            listing.rating_sum += stars - (before or 0)
            listing.rating_count += 0 if before else 1


# ---------------------------------------------------------------- runtime


async def run_install(services: Services, business_id: uuid.UUID, install_id: uuid.UUID) -> int:
    """Read the install's new ledger events and propose what its triggers ask for. Returns proposals made."""
    from projectx.spine.decisions import service as decisions
    from projectx.spine.ledger.models import LedgerEvent

    async with services.db.tenant(business_id) as session:
        row = await session.get(PackInstall, install_id)
        if row is None or row.status != "active":
            return 0
        listing_id_version = (row.listing_id, row.version)
    async with services.db.session() as session:
        listing = await session.get(PackListing, listing_id_version[0])
        if listing is None or listing.status != "live":
            return 0
        manifest = await live_manifest(session, *listing_id_version)
        key = listing.key
    types = sorted({t.event for t in manifest.triggers})
    if not types:
        return 0
    made = 0
    async with services.db.tenant(business_id) as session:
        row = await session.get(PackInstall, install_id, with_for_update=True)
        assert row is not None
        events = list(
            (
                await session.execute(
                    select(LedgerEvent)
                    .where(LedgerEvent.seq > row.cursor_seq, LedgerEvent.type.in_(types))
                    .order_by(LedgerEvent.seq)
                    .limit(MAX_EVENTS_PER_RUN)
                )
            ).scalars()
        )
        for ev in events:
            for t in kit.fire(manifest, ev.type, ev.data or {}):
                await decisions.propose(
                    session,
                    business_id,
                    decisions.Proposal(
                        action_type=t.propose.action,
                        title=kit.render(t.propose.title, ev.data or {})[:200],
                        payload={k: kit.render(v, ev.data or {}) for k, v in t.propose.payload.items()},
                        why_now=t.propose.why_now or f"{manifest.title} reacts to {ev.type}.",
                        if_no="Nothing happens.",
                        requested_by=f"partner:{key}",
                        priority=60,
                    ),
                )
                made += 1
        if events:
            row.cursor_seq = events[-1].seq
        else:
            row.cursor_seq = max(
                row.cursor_seq, int(await session.scalar(select(func.coalesce(func.max(LedgerEvent.seq), 0))) or 0)
            )
        row.proposed += made
        if made:
            await append(
                session,
                business_id=business_id,
                type="marketplace.pack.changed",
                actor=Actor.agent(f"partner:{key}"),
                subject=("pack_install", row.id),
                data={"install_id": str(row.id), "pack": key, "status": f"proposed:{made}"},
            )
    return made


@periodic("spine.marketplace.run", every=timedelta(minutes=5))
async def run_all(services: Services, now: datetime) -> None:
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    for bid in bids:
        async with services.db.tenant(bid) as session:
            ids = list((await session.execute(select(PackInstall.id).where(PackInstall.status == "active"))).scalars())
        for iid in ids:
            try:
                await run_install(services, bid, iid)
            except Exception:
                log.exception("marketplace.install_failed", install_id=str(iid))


@periodic("spine.marketplace.charges", every=timedelta(hours=12))
async def monthly_charges(services: Services, now: datetime) -> None:
    """Each paid install is charged once per calendar month while it stays installed."""
    from projectx.spine.desk.models import PlatformCharge

    period = now.strftime("%Y-%m")
    async with services.db.session() as session:
        bids = list((await session.execute(select(Business.id).where(Business.status == "active"))).scalars())
    for bid in bids:
        async with services.db.tenant(bid) as session:
            paid = list(
                (
                    await session.execute(
                        select(PackInstall).where(PackInstall.status == "active", PackInstall.price_minor > 0)
                    )
                ).scalars()
            )
            for row in paid:
                exists = await session.scalar(
                    select(PlatformCharge.id).where(
                        PlatformCharge.ref_type == "pack_install",
                        PlatformCharge.ref_id == row.id,
                        PlatformCharge.period == period,
                    )
                )
                if not exists:
                    session.add(
                        PlatformCharge(
                            business_id=bid,
                            kind="marketplace",
                            ref_type="pack_install",
                            ref_id=row.id,
                            period=period,
                            amount_minor=row.price_minor,
                            currency="USD",
                            note="Monthly pack price",
                        )
                    )
                    await earn(session, row, period)


# ---------------------------------------------------------------- signals from partners' systems


async def signal(
    services: Services,
    business_id: uuid.UUID,
    install_id: uuid.UUID,
    body: bytes,
    signature: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    expected = hmac.new(signal_secret(services, business_id, install_id).encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise Forbidden("Bad signature", code="bad_signature")
    kind = re.sub(r"[^a-z0-9_.-]", "", str(payload.get("kind", "")).lower())[:40]
    if not kind:
        raise ValidationFailed("A signal has a kind")
    async with services.db.tenant(business_id) as session:
        row = await session.get(PackInstall, install_id)
        if row is None or row.status != "active":
            raise NotFound("Unknown install")
        listing_id = row.listing_id
    async with services.db.session() as session:
        key = await session.scalar(select(PackListing.key).where(PackListing.id == listing_id)) or str(listing_id)
    async with services.db.tenant(business_id) as session:
        s = PartnerSignal(
            business_id=business_id,
            install_id=install_id,
            kind=kind,
            ref=str(payload.get("ref", ""))[:100],
            status=str(payload.get("status", ""))[:40],
            data=dict(payload.get("data") or {}),
        )
        session.add(s)
        await session.flush()
        await append(
            session,
            business_id=business_id,
            type="marketplace.partner.signal",
            actor=Actor.agent(f"partner:{key}"),
            subject=("pack_signal", s.id),
            data={"install_id": str(install_id), "pack": key, "kind": kind, "ref": s.ref, "status": s.status},
        )
        return {"received": True, "id": str(s.id)}
