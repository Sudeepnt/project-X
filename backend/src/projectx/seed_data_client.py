"""`projectx seed-data-client`: a practice client who sells data, and a new tool outside that does the same work.

It shows the thing the world outside is for: what came out, what it could cost this client, and what to charge
instead. The client, its deals, the tools and their links are all made up, and each tool says so. Public figures (price
rises, exchange rates) are never made up here: the worker reads the real ones. It never runs in production.
"""

from __future__ import annotations

import random
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select

from projectx.logconfig import configure_logging
from projectx.services import Services
from projectx.settings import get_settings
from projectx.spine.identity.models import User
from projectx.spine.identity.security import hash_password
from projectx.spine.modules import load_modules

SELLER = "data@village.example"
OUR_EMPLOYEE = "operator@village.example"
MADE_UP = "Made up, so you can try this page."

PRICES = {"Verified buyer list, 1,000 companies": 4_000_000, "Monthly lead list": 2_500_000, "Market report": 6_000_000}

# where, title, link, words under it, days ago, votes, site
OUTSIDE = (
    (
        "hacker_news",
        "Launch HN: Leadloom, an AI agent that builds verified B2B lead lists for $49 a month",
        "https://leadloom.example/launch",
        "Type who you want to reach. It finds the companies, checks the emails and gives you the list.",
        2,
        240,
        "",
    ),
    (
        "gdelt",
        "Rowan launches AI market research reports in minutes",
        "https://business-daily.example/rowan",
        "",
        5,
        0,
        "business-daily.example",
    ),
    (
        "github",
        "listsmith: open source AI agent for lead generation",
        "https://listsmith.example",
        "Finds and checks business leads.",
        9,
        900,
        "",
    ),
)


async def run_seed_data_client() -> None:
    settings = get_settings()
    configure_logging(settings)
    if settings.env not in ("dev", "test"):
        raise SystemExit("seed-data-client makes up news about the world: it runs in development only.")
    load_modules()
    services = Services.create(settings)
    try:
        password = await seed(services)
    finally:
        await services.close()
    if password is None:
        print("The practice client who sells data is already there.")
        return
    print("The practice client who sells data is ready. Sign in at", settings.web_url)
    print(f"  {SELLER}   password: {password}")


async def seed(services: Services) -> str | None:
    from projectx.kernel.time import utcnow
    from projectx.modules.strategy import outside
    from projectx.modules.strategy.engine import opinions
    from projectx.spine.bench.models import Operator, OperatorAssignment
    from projectx.spine.tenancy.models import Business
    from projectx.spine.tenancy.service import create_business
    from projectx.spine.world import collect
    from projectx.spine.world.weigh import Found

    now = utcnow()
    password = secrets.token_urlsafe(9)
    async with services.db.session() as session:
        if await session.scalar(select(User.id).where(User.email == SELLER)):
            return None
        user = User(email=SELLER, name="Kiran", password_hash=hash_password(password))
        session.add(user)
        await session.flush()
        business = await create_business(
            session,
            owner=user,
            name="Fieldnote Data",
            business_model="service",
            country="IN",
            timezone="Asia/Kolkata",
            currency="INR",
            practice_mode=True,
            plan="scale",
            description="Checked company lists and market reports for sales teams",
        )
        await session.flush()
        business_id = business.id
        ours = await session.scalar(
            select(Operator).join(User, User.id == Operator.user_id).where(User.email == OUR_EMPLOYEE)
        )
        if ours is not None:
            session.add(OperatorAssignment(operator_id=ours.id, business_id=business_id, role="backup"))

    async with services.db.tenant(business_id) as session:
        row = await session.get(Business, business_id)
        assert row is not None
        row.settings = {**(row.settings or {}), "sales": {"price_book": dict(PRICES)}}
    await _deals(services, business_id)

    async with services.db.session() as session:
        for source, title, url, words, ago, votes, site in OUTSIDE:
            day = (now - timedelta(days=ago)).date()
            await collect.keep(
                session, Found(title, url, f"{words} {MADE_UP}".strip(), day, votes, site), source, "practice"
            )
    await outside.look(services, business_id)
    await opinions.refresh(services, business_id)
    return password


async def _deals(services: Services, business_id: uuid.UUID) -> None:
    """A year of deals, won and lost, so what a new tool could cost comes from the client's own records."""
    from projectx.kernel.time import utcnow
    from projectx.spine.twin.models import Contact, Deal, Pipeline

    rng = random.Random(4)  # noqa: S311 - demo data
    now = utcnow()
    kinds = [("Verified buyer list", 4_000_000)] * 4 + [("Monthly lead list", 2_500_000)] * 3
    kinds += [("Market report", 6_000_000)] * 3
    async with services.db.tenant(business_id) as session:
        pipeline = await session.scalar(select(Pipeline.id).limit(1))
        assert pipeline is not None
        for n in range(64):
            closed = now - timedelta(days=rng.randint(3, 330))
            what, value = rng.choice(kinds)
            won = rng.random() < 0.55
            contact = Contact(
                business_id=business_id,
                name=f"Practice customer {n + 1}",
                stage="customer" if won else "lead",
                source=rng.choice(("referral", "website", "linkedin")),
                created_at=closed - timedelta(days=rng.randint(8, 40)),
            )
            session.add(contact)
            await session.flush()
            session.add(
                Deal(
                    business_id=business_id,
                    pipeline_id=pipeline,
                    contact_id=contact.id,
                    title=f"{what} for customer {n + 1}",
                    stage_key="won" if won else "lost",
                    status="won" if won else "lost",
                    value_minor=value,
                    currency="INR",
                    deal_type="one_time",
                    won_at=closed if won else None,
                    lost_at=None if won else closed,
                    lost_reason=None if won else rng.choice(("too expensive", "no budget", "chose another")),
                    created_at=contact.created_at + timedelta(days=2),
                )
            )


__all__ = ["run_seed_data_client", "seed"]
