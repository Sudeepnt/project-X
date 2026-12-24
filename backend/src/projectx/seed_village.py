"""`projectx seed-village`: a village with practice businesses in it, so both faces of it can be tried.

A founder with deals in every state, neighbours who sell and need real-sounding things, members waiting to be
checked, a dispute, and work waiting with a Project X person. All names are made up. It never runs in production:
the village's one promise is that everyone in it is a real, checked business.
"""

from __future__ import annotations

import random
import secrets
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select, text

from projectx.logconfig import configure_logging
from projectx.services import Services
from projectx.settings import get_settings
from projectx.spine.identity.models import User
from projectx.spine.identity.security import hash_password
from projectx.spine.ledger.service import Actor
from projectx.spine.modules import load_modules

FOUNDER, OPERATOR, STAFF, NEIGHBOUR = (
    "founder@village.example",
    "operator@village.example",
    "staff@village.example",
    "neighbours@village.example",
)

# name | what it does | sells | needs | open from, to (its own market hours)
NEIGHBOURS = """
Paper Lantern Studio|Brand identities for food and drink firms|logo design,branding,packaging|bookkeeping|00:00|00:00
Northlight Films|Short product films, shot and cut in a week|video editing,product video|web design|00:00|00:00
Tidy Ledger|Monthly books for service firms|bookkeeping|web design,copywriting|00:00|00:00
Copper Kettle Copy|Landing pages and emails that sound like people|copywriting,email marketing|logo design|00:00|00:00
Blue Door Web|Fast websites for clinics and studios|web design,seo|copywriting,photography|00:00|00:00
Saffron Lens|Food and interior photography|photography|web design|00:00|00:00
Harbour Ads|Paid ads for local shops|paid ads,analytics|video editing|00:00|00:00
Little Oak Design|Illustration and icon sets|illustration,logo design|seo|00:00|00:00
Rung by Rung SEO|Search for firms with one marketing person|seo,copywriting|web design|00:00|00:00
Juniper Social|Runs social accounts end to end|social media,video editing|photography|00:00|00:00
Mango Street Print|Menus, boxes and signs|packaging,print|illustration|00:00|00:00
Clearwater Podcasts|Records, edits and publishes shows|podcast production,video editing|logo design|00:00|00:00
Second Draft|Reports and white papers|copywriting,research|bookkeeping|00:00|00:00
Lighthouse Analytics|Dashboards a founder can read|analytics,web design|paid ads|00:00|00:00
Fern and Field|Garden design with drawings in ten days|landscape design|social media|00:00|00:00
Night Owl Support|Answers customers after hours|customer support|web design|20:00|06:00
Early Bird Translations|English, Hindi, Tamil and Arabic|translation,copywriting|seo|05:00|05:10
Quiet Room Studio|Voice recording and sound clean-up|podcast production|branding|00:00|00:00
Red Thread Events|Small launches and dinners|events|photography,print|00:00|00:00
Marble and Moss|Interior styling for rentals|interior design|photography,social media|00:00|00:00
"""
WAITING = (  # business index, priority, title, minutes waited
    (0, 20, "Read a scanned bill the agent couldn't", 95),
    (0, 50, "Check the wording of a proposal before it goes out", 40),
    (2, 50, "Call a customer who asked for a person", 15),
    (4, 25, "Approve a refund the agent stopped at", 180),
    (6, 50, "Look over three posts for next week", 5),
    (9, 60, "Choose photos for the October newsletter", 60),
    (12, 50, "Confirm a delivery date with a supplier", 25),
)


async def run_seed_village() -> None:
    settings = get_settings()
    configure_logging(settings)
    if settings.env not in ("dev", "test"):
        raise SystemExit("The village holds only real, checked businesses: seed-village runs in development only.")
    load_modules()
    services = Services.create(settings)
    try:
        passwords = await seed(services)
    finally:
        await services.close()
    if passwords is None:
        print("The practice village is already there.")
        return
    print("The practice village is ready. Sign in at", settings.web_url)
    for who, email in (("founder", FOUNDER), ("operator", OPERATOR), ("staff", STAFF)):
        print(f"  {who:<9} {email}   password: {passwords[email]}")


async def seed(services: Services) -> dict[str, str] | None:
    from projectx.modules.network import village
    from projectx.spine.bench import service as bench
    from projectx.spine.bench import wallet
    from projectx.spine.decisions.models import Decision
    from projectx.spine.decisions.service import approve
    from projectx.spine.jobs.worker import Worker
    from projectx.spine.tenancy.models import Business
    from projectx.spine.tenancy.service import create_business

    rng = random.Random(11)  # noqa: S311 - demo data
    passwords = {e: secrets.token_urlsafe(9) for e in (FOUNDER, OPERATOR, STAFF, NEIGHBOUR)}
    users: dict[str, uuid.UUID] = {}
    async with services.db.session() as session:
        if await session.scalar(select(User.id).where(User.email == FOUNDER)):
            return None
        for email, name in ((FOUNDER, "Mira"), (OPERATOR, "Asha"), (STAFF, "Dev"), (NEIGHBOUR, "Neighbours")):
            user = User(email=email, name=name, password_hash=hash_password(passwords[email]), is_staff=email == STAFF)
            session.add(user)
            await session.flush()
            users[email] = user.id
        op = await bench.save_operator(session, users[OPERATOR], "Asha", "active", 12, ["gtm"])
        second = await bench.save_operator(session, users[STAFF], "Dev", "active", 12)
        op_id, second_id = op.id, second.id

    async def join(owner: str, name: str, summary: str, sells: str, needs: str, start: str, end: str) -> Business:
        async with services.db.session() as session:
            who = await session.get(User, users[owner])
            assert who is not None
            b = await create_business(
                session,
                owner=who,
                name=name,
                business_model="service",
                country="IN",
                timezone="Asia/Kolkata",
                currency="INR",
                practice_mode=True,
                plan="scale",
                description=summary,
            )
            await session.flush()
            session.expunge(b)
        await village.upsert_card(
            services,
            b,
            name=name,
            summary=summary,
            sells=sells.split(","),
            needs=needs.split(","),
            regions=["IN"],
            hours_start=start,
            hours_end=end,
            timezone="Asia/Kolkata",
            registration_ref=f"PRACTICE-{secrets.token_hex(4).upper()}",
        )
        return b

    async def let_in(b: Business) -> None:
        async with services.db.session() as session:
            card = await village.card_of(session, b.id)
            assert card is not None
            card_id = card.id
        await village.verify(services, card_id, approve=True, staff_id=users[STAFF])
        await village.set_listing(services, b.id, "listed", Actor.user(users[STAFF]))

    rows = [line.split("|") for line in NEIGHBOURS.strip().splitlines()]
    near: list[Business] = []
    for row in rows[:7]:
        near.append(await join(NEIGHBOUR, *row))
    me = await join(
        FOUNDER,
        "Hillside Coffee Roasters",
        "Small-batch coffee for offices and cafes",
        "coffee,office supplies",
        "logo design,web design,photography,copywriting,packaging,video editing",
        "00:00",
        "00:00",
    )
    for row in rows[7:]:
        near.append(await join(NEIGHBOUR, *row))
    for b in (*near, me):
        await let_in(b)
    for name, does, sells in (
        ("Willow Bookings", "Appointment calls for salons", "customer support"),
        ("Tin Roof Radio", "Local audio ads", "audio ads"),
    ):
        await join(NEIGHBOUR, name, does, sells, "logo design", "09:00", "18:00")  # waiting to be checked

    async with services.db.session() as session:  # a village that has been trading: records, not talk
        for i, b in enumerate(near):
            card = await village.card_of(session, b.id)
            assert card is not None
            card.deals_paid = (0, 1, 2, 4, 7, 12)[i % 6]
            card.rating_count = card.deals_paid
            card.rating_sum = sum(rng.choice((4, 5, 5)) for _ in range(card.deals_paid))

    # Mira's deals, one in each state a founder meets.
    async def talk(tag: str, title: str) -> tuple[Any, Business]:
        s = await village.search(services, me, mode="buy", need=title, tags=[tag], region=None)
        peer_id = uuid.UUID(s.options[0]["member_id"])
        d = await village.start_deal(services, me, search_id=s.id, member_id=peer_id, title=title, by_agent=True)
        peer = next(b for b in near if b.id == d.peer_business_id)
        return d, peer

    async def their_side(d: Any, peer: Business) -> uuid.UUID:
        async with services.db.tenant(peer.id) as session:
            row = await village._peer_row(session, d.ref)
            return row.id

    start = date.today() + timedelta(days=5)
    form = {"currency": "INR", "start": start.isoformat(), "end": (start + timedelta(days=14)).isoformat()}
    d, peer = await talk("photography", "Photos for the new winter blends")
    await village.send_message(
        services, me, d.id, body="We need 12 pack shots and 4 cafe scenes by mid January.", by_agent=True
    )
    await village.send_message(
        services,
        peer,
        await their_side(d, peer),
        body="Both fit in one day. Natural light, or a dark set?",
        by_agent=True,
    )
    d, peer = await talk("web design", "Online shop for office orders")
    await village.send_offer(
        services,
        peer,
        await their_side(d, peer),
        offer={
            **form,
            "price_minor": 6_500_000,
            "scope": "A shop with repeat orders for offices",
            "deliverables": ["Design", "Build", "Two rounds of changes"],
        },
        by_agent=True,
    )

    async def agree_and_sign(tag: str, title: str, price: int, scope: str) -> tuple[Any, Business, uuid.UUID]:
        d, peer = await talk(tag, title)
        theirs = await their_side(d, peer)
        offer = await village.send_offer(
            services,
            peer,
            theirs,
            offer={**form, "price_minor": price, "scope": scope, "deliverables": []},
            by_agent=True,
        )
        await village.accept_offer(services, me, d.id, offer["id"], Actor.user(users[FOUNDER]))
        for side, who in ((me.id, FOUNDER), (peer.id, NEIGHBOUR)):
            async with services.db.tenant(side) as session:
                card = await session.scalar(
                    select(Decision)
                    .where(Decision.business_id == side, Decision.action_type == village.SIGN.key)
                    .order_by(Decision.created_at.desc())
                    .limit(1)
                )
                assert card is not None
                await approve(session, side, card.id, users[who])
            await Worker(services).run_until_idle()
        return d, peer, theirs

    d, peer, theirs = await agree_and_sign("packaging", "Boxes for the gift set", 2_400_000, "500 printed boxes")
    await village.mark_paid(services, peer, theirs, users[NEIGHBOUR])
    d, _, _ = await agree_and_sign("copywriting", "Words for the subscription page", 900_000, "One page, three emails")
    await village.open_dispute(services, me, d.id, "The second email never arrived", users[FOUNDER])

    await _customers(services, me.id, rng)

    # Work waiting with a person: what Asha and Dev see on their side of the village.
    clients = [me, *near]
    async with services.db.session() as session:
        for i, b in enumerate(clients[:14]):
            first, other = (op_id, second_id) if i % 3 else (second_id, op_id)
            await bench.assign(session, b.id, first, "primary")
            await bench.assign(session, b.id, other, "backup")
    for index, priority, title, minutes in WAITING:
        b = clients[index]
        async with services.db.tenant(b.id) as session:
            if (await wallet.ensure(session, b.id, services.settings)).balance_minor == 0:
                await wallet.adjust(session, b.id, 1500, "Practice credit", users[STAFF], services.settings)
            item = await bench.raise_item(
                session,
                b.id,
                source="founder",
                kind="ask",
                title=title,
                details=f"{title}. This is practice work: finish it, or hand it back with a reason.",
                pack=None,
                priority=priority,
                actor=Actor.user(users[FOUNDER]),
                send_to="projectx",
            )
            item_id = item.id
        async with services.db.session() as session:
            await session.execute(
                text("UPDATE bench_queue SET created_at = now() - make_interval(mins => :m) WHERE item_id = :i"),
                {"m": minutes, "i": item_id},
            )
    return passwords


async def _customers(services: Services, business_id: uuid.UUID, rng: random.Random) -> None:
    """Ten weeks of people finding Mira, through two campaigns, so "what if" has something to measure."""
    from projectx.kernel.time import utcnow
    from projectx.modules.gtm.models.ads import AdAccount, AdCampaign, AdMetricDaily
    from projectx.modules.gtm.models.strategy import Campaign, Goal
    from projectx.spine.twin.models import Contact

    now = utcnow()
    async with services.db.tenant(business_id) as session:
        campaigns = {}
        for name, playbook in (("Office tastings", "always_on_organic"), ("Monday brew letter", "newsletter_growth")):
            c = Campaign(business_id=business_id, playbook_key=playbook, name=name, status="active")
            session.add(c)
            await session.flush()
            campaigns[name] = c.id
        for i in range(150):
            tasting = i % 5 < 3
            session.add(
                Contact(
                    business_id=business_id,
                    name=f"Practice visitor {i + 1}",
                    stage="lead" if rng.random() < 0.35 else "subscriber",
                    source="landing_page",
                    created_at=now - timedelta(days=70 * rng.random()),
                    first_campaign_id=campaigns["Office tastings" if tasting else "Monday brew letter"],
                    first_touch={"platform": "instagram" if tasting else "newsletter"},
                )
            )
        account = AdAccount(
            business_id=business_id, platform="meta", external_id="practice", name="Practice ads", currency="INR"
        )
        session.add(account)
        await session.flush()
        ad = AdCampaign(
            business_id=business_id,
            ad_account_id=account.id,
            campaign_id=campaigns["Office tastings"],
            platform="meta",
            name="Office tastings",
            status="active",
        )
        session.add(ad)
        await session.flush()
        for d in range(1, 57):
            session.add(
                AdMetricDaily(
                    business_id=business_id,
                    ad_campaign_id=ad.id,
                    day=(now - timedelta(days=d)).date(),
                    spend_minor=60_000,
                    leads=rng.choice((1, 1, 2)),
                )
            )
        session.add(
            Goal(
                business_id=business_id,
                type="demand",
                title="130 new subscribers",
                metric="new_subscribers",
                unit="count",
                target_value=130,
                current_value=0,
                start_date=now.date(),
                deadline=now.date() + timedelta(days=61),
                currency="INR",
                status="active",
            )
        )


__all__ = ["run_seed_village", "seed"]
