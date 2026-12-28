"""`projectx seed-support`: practice questions, so the Support section has something real to look at.

The coffee roaster of the practice village gets customers who ask things (one late and unhappy, one with a Project X
person, some answered, two months of solved ones), a help page that is open, and two questions it asked Project X
itself. Two other clients get customers who wait, for our own desk. Everybody is made up. Never in production.
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update

from projectx.logconfig import configure_logging
from projectx.services import Services
from projectx.settings import get_settings
from projectx.spine.identity.models import User
from projectx.spine.modules import load_modules

FOUNDER, NEIGHBOUR, STAFF = "founder@village.example", "neighbours@village.example", "staff@village.example"

ARTICLES = (
    (
        "Which grind for which brewer",
        "Moka pot: fine, like table salt.\nFilter and drip: medium, like sand.\nFrench press: coarse, like sea salt.\n"
        "Espresso: send us the name of your machine and we grind for it.",
    ),
    (
        "Pause or move your delivery",
        "Write to us before Thursday noon and we change the next delivery. A pause can be up to eight weeks. "
        "Nothing is charged while you pause.",
    ),
    (
        "A bag is missing or broken",
        "Tell us within seven days and send a photo of the box. We send the missing bags the next working day, "
        "or take them off your next bill.",
    ),
)

# name, email, company
PEOPLE = {
    "lena": ("Lena Hart", "lena@lanternbistro.example", "Lantern Bistro"),
    "omar": ("Omar Reyes", "omar@fernstreet.example", "Fern Street Offices"),
    "ines": ("Ines Falk", "ines@quietdesk.example", "Quiet Desk"),
    "tomas": ("Tomas Berg", "tomas@northgate.example", "Northgate Clinic"),
    "june": ("June Park", "june@papermill.example", "Papermill Studio"),
    "ravi": ("Ravi Sole", "ravi@harborhotel.example", "Harbor Hotel"),
}

# who | subject | kind | priority | mood | from | what was said: (side, hours ago, words)
OPEN: tuple[tuple[str, str, str, str, str, str, tuple[tuple[str, float, str], ...]], ...] = (
    (
        "ravi",
        "The machine you lent us is leaking",
        "problem",
        "urgent",
        "negative",
        "email",
        (
            (
                "in",
                3.2,
                "The espresso machine leaks from below since breakfast. We have 60 guests tomorrow. Please call.",
            ),
        ),
    ),
    (
        "lena",
        "Our order came two bags short",
        "problem",
        "high",
        "negative",
        "help_page",
        (
            ("in", 5, "We ordered twelve bags of the winter blend and got ten. The box was closed when it came."),
            ("note", 4.5, "Stock says twelve left the shelf. Ask the driver first."),
        ),
    ),
    (
        "omar",
        "Can we move our delivery to Thursday?",
        "question",
        "normal",
        "neutral",
        "email",
        (
            ("in", 52, "Nobody is at the front desk on Mondays any more. Could you come on Thursdays?"),
            ("out", 49, "Yes, Thursday works. Morning or afternoon?"),
            ("in", 6, "Morning, before ten if you can. And can you add one bag of decaf?"),
        ),
    ),
    (
        "june",
        "Do you have a decaf you like yourselves?",
        "feature",
        "low",
        "positive",
        "website",
        (("in", 9, "Half of our studio stopped with caffeine. Is there a decaf you would drink yourselves?"),),
    ),
    (
        "tomas",
        "Please put our tax number on the November bill",
        "billing",
        "normal",
        "neutral",
        "email",
        (
            ("in", 30, "Our accountant can't use the November bill without our tax number. Can you send a new one?"),
            ("out", 27, "Of course. Which number should it carry, and for which address?"),
        ),
    ),
)
WITH_US = (
    "ines",
    "Can we pause over the holidays?",
    "We close from Friday for two weeks. Can you skip those deliveries, and will we still be charged?",
)
SOLVED = (
    ("Which grind for a moka pot?", "We got a moka pot. Which grind should we order?", "Fine, like table salt.", "ai"),
    ("Where is our box?", "It should have come yesterday.", "It is on the van and comes before noon today.", "person"),
    ("Change the name on our bills", "We changed our name this month.", "Done. The next bill has it.", "person"),
    ("How long do the beans stay fresh?", "We buy a lot at once.", "Six weeks closed, two once open.", "ai"),
    ("Can we come and taste?", "Four of us, any morning.", "Yes. Tuesday at ten is yours.", "projectx"),
)
OTHERS = (  # another client | who | subject | words | hours ago
    ("Tidy Ledger", "Mae Lind", "When do you need our receipts?", "We have them on paper. Is a photo enough?", 31.0),
    ("Tidy Ledger", "Cole Marsh", "A bill was booked twice", "The rent is in there two times for October.", 5.0),
    ("Blue Door Web", "Asta Wren", "The booking form shows an error", "Patients can't book since this morning.", 11.0),
)


async def run_seed_support() -> None:
    settings = get_settings()
    configure_logging(settings)
    if settings.env not in ("dev", "test"):
        raise SystemExit("seed-support makes up customers: it runs in development only.")
    load_modules()
    services = Services.create(settings)
    try:
        done = await seed(services)
    finally:
        await services.close()
    print(
        "Practice questions are ready." if done else "Nothing to add: they are there, or there is no practice village."
    )


async def seed(services: Services) -> bool:
    from projectx.kernel.time import utcnow
    from projectx.modules.ops import support
    from projectx.modules.ops.models import Article, Ticket
    from projectx.spine.bench import wallet
    from projectx.spine.tenancy.models import Business, Membership
    from projectx.spine.twin.models import Contact

    now = utcnow()
    rng = random.Random(5)  # noqa: S311 - demo data
    async with services.db.session() as session:
        users = {
            u.email: u for u in await session.scalars(select(User).where(User.email.in_((FOUNDER, NEIGHBOUR, STAFF))))
        }
        if len(users) < 3:
            return False
        mine = select(Membership.business_id).where(Membership.user_id == users[FOUNDER].id)
        me = await session.scalar(select(Business).where(Business.id.in_(mine)).order_by(Business.created_at).limit(1))
        theirs = select(Membership.business_id).where(Membership.user_id == users[NEIGHBOUR].id)
        near = {b.name: b for b in await session.scalars(select(Business).where(Business.id.in_(theirs)))}
        if me is None:
            return False
        session.expunge_all()
    founder, staff = users[FOUNDER], users[STAFF]

    async with services.db.tenant(me.id) as session:
        if await session.scalar(select(Contact.id).where(Contact.email == PEOPLE["lena"][1])):
            return False
        business = await session.get(Business, me.id)
        assert business is not None
        business.settings = {
            **(business.settings or {}),
            "support": {
                "help_page": True,
                "welcome": "Ask us about your order, your delivery or your coffee. We read everything.",
                "sign_off": "Mira, Hillside Coffee Roasters",
            },
        }
        session.add_all(Article(business_id=me.id, title=title, body=body) for title, body in ARTICLES)
        contacts: dict[str, uuid.UUID] = {}
        for i, (key, (name, email, company)) in enumerate(PEOPLE.items()):
            c = Contact(
                business_id=me.id,
                name=name,
                email=email,
                company=company,
                stage="customer",
                source="referral",
                created_at=now - timedelta(days=90 - i * 9),
            )
            session.add(c)
            await session.flush()
            contacts[key] = c.id
        for i in range(26):  # two months of solved ones: the numbers and the weeks have something to show
            subject, asked, told, by = SOLVED[i % len(SOLVED)]
            who = rng.choice(list(PEOPLE))
            came = now - timedelta(days=2 + i * 2, hours=rng.randint(1, 8))
            answered = came + timedelta(minutes=rng.choice((6, 25, 70, 160, 300)))
            t = await _ticket(session, business, contacts[who], subject, asked, came, channel=rng.choice(CHANNELS))
            await _say(session, t, "in", PEOPLE[who][0], asked, came)
            await _say(session, t, "out", founder.name or "", told, answered, by=by, user=founder.id)
            t.status, t.first_response_at, t.waiting_since = "solved", answered, None
            t.solved_at = answered + timedelta(hours=rng.randint(1, 30))
            t.csat = rng.choice((5, 5, 4, 5, 3, None))
        for who, subject, kind, priority, mood, channel, said in OPEN:
            t = await _ticket(
                session,
                business,
                contacts[who],
                subject,
                said[0][2],
                now - timedelta(hours=said[0][1]),
                channel=channel,
            )
            t.kind, t.priority, t.sentiment = kind, priority, mood
            for side, hours, words in said:
                name = PEOPLE[who][0] if side == "in" else founder.name or ""
                await _say(session, t, side, name, words, now - timedelta(hours=hours), user=founder.id)
            _stand(business, t, said, now)
        name, subject, words = WITH_US
        t = await _ticket(session, business, contacts[name], subject, words, now - timedelta(hours=2), channel="email")
        await _say(session, t, "in", PEOPLE[name][0], words, now - timedelta(hours=2))
        if (await wallet.ensure(session, me.id, services.settings)).balance_minor < 500:
            await wallet.adjust(session, me.id, 1500, "Practice credit", staff.id, services.settings)
        await support.hand_to_us(session, t, founder.id)

    for client, person, subject, words, hours in OTHERS:
        b = near.get(client)
        if b is None:
            continue
        async with services.db.tenant(b.id) as session:
            c = Contact(
                business_id=b.id,
                name=person,
                email=f"{person.split()[0].lower()}@{client.split()[0].lower()}-client.example",
                stage="customer",
                source="referral",
            )
            session.add(c)
            await session.flush()
            at = now - timedelta(hours=hours)
            other: Ticket = await _ticket(session, b, c.id, subject, words, at, channel="email")
            await _say(session, other, "in", person, words, at)

    await _asks(services, me.id, near, users, now)
    return True


CHANNELS = ("email", "email", "help_page", "website", "phone")


async def _ticket(
    session: Any, business: Any, contact_id: uuid.UUID, subject: str, words: str, at: datetime, *, channel: str
) -> Any:
    """Written straight in, already sorted: the point is to look at it, not to have an AI read it again."""
    from projectx.modules.ops.conversation import due, next_number
    from projectx.modules.ops.models import Ticket

    ticket = Ticket(
        business_id=business.id,
        number=await next_number(session, business.id),
        contact_id=contact_id,
        subject=subject,
        body=words,
        channel=channel,
        priority="normal",
        waiting_since=at,
        created_at=at,
    )
    ticket.sla_due_at = due(business, ticket)
    session.add(ticket)
    await session.flush()
    return ticket


async def _say(
    session: Any,
    ticket: Any,
    side: str,
    name: str,
    words: str,
    at: datetime,
    *,
    by: str = "person",
    user: uuid.UUID | None = None,
) -> None:
    from projectx.modules.ops.conversation import add_message

    await add_message(
        session,
        ticket,
        direction=side,
        author="customer" if side == "in" else by,
        author_name=name if side == "in" or by == "person" else "",
        user_id=None if side == "in" else user,
        body=words,
        channel=ticket.channel,
        at=at,
    )


def _stand(business: Any, ticket: Any, said: tuple[tuple[str, float, str], ...], now: datetime) -> None:
    """Where it stands after what was said: whose turn it is, since when, and by when we promised."""
    from projectx.modules.ops.conversation import due

    answers = [hours for side, hours, _ in said if side == "out"]
    last_side, last_hours = next((side, hours) for side, hours, _ in reversed(said) if side != "note")
    if answers:
        ticket.first_response_at = now - timedelta(hours=answers[0])
    if last_side == "out":
        ticket.status, ticket.waiting_since = "waiting", None
    else:
        ticket.status, ticket.waiting_since = "open", now - timedelta(hours=last_hours)
        ticket.sla_due_at = due(business, ticket)


async def _asks(services: Services, me: uuid.UUID, near: dict[str, Any], users: dict[str, User], now: datetime) -> None:
    """What clients asked us: one waits for us, one we answered, one from another client that waits too long."""
    from projectx.spine.support import service
    from projectx.spine.support.models import SupportMessage, SupportRequest

    async def ask(
        business_id: uuid.UUID, who: str, subject: str, words: str, kind: str, page: str, hours: float
    ) -> Any:
        at = now - timedelta(hours=hours)
        async with services.db.tenant(business_id) as session:
            r = await service.ask(session, business_id, users[who], subject=subject, text=words, kind=kind, page=page)
            r.created_at = r.waiting_since = r.last_message_at = r.seen_at = at
            await session.execute(update(SupportMessage).where(SupportMessage.request_id == r.id).values(created_at=at))
            return r.id

    await ask(me, FOUNDER, "The board report shows November twice", BOARD, "problem", "/strategy", 5)
    second = await ask(me, FOUNDER, "Can my sister answer customers too?", SISTER, "how", "/support", 28)
    async with services.db.tenant(me) as session:
        r = await session.get(SupportRequest, second)
        assert r is not None
        staff = users[STAFF]
        await service.answer(session, services.settings, r, staff, (staff.name or "").split(" ")[0], TEAM)
    if "Tidy Ledger" in near:
        await ask(near["Tidy Ledger"].id, NEIGHBOUR, "Two bills for the same month", BILLS, "bill", "", 29)


BOARD = "On the page with my numbers, November is there two times and December is missing. I expected one of each."
SISTER = "She helps me on weekends. I want her to answer questions, but not see the bank."
TEAM = (
    "Yes. Open Settings, then Team, and invite her as an editor for Work and support only. She sees the questions "
    "and nothing about money. Write back if you want us to set it up with you."
)
BILLS = "We were charged twice for November. Can you look and take one back?"


__all__ = ["run_seed_support", "seed"]
