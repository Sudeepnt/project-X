"""Two maps compared, in plain words: what is added, taken out or changed, and how many records each one touches.

The words name kinds and details and give counts. They never hold a record's name or a value, because our own people
read them too.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.spine.map.models import MapExtra, MapLink, MapRecord
from projectx.spine.map.shape import OWN, TYPE_WORDS, Detail, Kind, Link, Shape, title_of
from projectx.spine.map.values import Wrong, turned
from projectx.spine.tenancy.areas import AREAS

AT_ONCE = 500


@dataclass(frozen=True)
class Change:
    text: str
    level: Literal["fine", "stop"] = "fine"  # stop: it can't be published like this
    owner: bool = False  # takes something out of sight, or opens it to more people: the business's own yes

    def view(self) -> dict[str, Any]:
        return {"text": self.text, "stop": self.level == "stop", "needs_owner": self.owner}


def many(n: int, one: str, more: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (more or one + 's')}"


class Held:
    """How much there is of something. Counts only, each asked once."""

    def __init__(self, session: AsyncSession, business_id: uuid.UUID) -> None:
        self.session, self.business_id = session, business_id
        self._records: dict[str, int] | None = None

    async def records(self, kind: str) -> int:
        if self._records is None:
            rows = await self.session.execute(
                select(MapRecord.kind, func.count())
                .where(MapRecord.business_id == self.business_id, MapRecord.removed_at.is_(None))
                .group_by(MapRecord.kind)
            )
            self._records = {k: int(n) for k, n in rows.tuples()}
        return self._records.get(kind, 0)

    def _rows(self, kind: str) -> tuple[Any, list[Any]]:
        if kind.startswith(OWN):
            return MapRecord, [
                MapRecord.business_id == self.business_id,
                MapRecord.kind == kind,
                MapRecord.removed_at.is_(None),
            ]
        return MapExtra, [MapExtra.business_id == self.business_id, MapExtra.kind == kind]

    async def filled(self, kind: str, key: str) -> int:
        table, where = self._rows(kind)
        n = await self.session.scalar(
            select(func.count()).select_from(table).where(*where, func.jsonb_exists(table.values, key))
        )
        return int(n or 0)

    async def at(self, kind: str, key: str, choice: str) -> int:
        table, where = self._rows(kind)
        n = await self.session.scalar(
            select(func.count()).select_from(table).where(*where, table.values.contains({key: choice}))
        )
        return int(n or 0)

    async def doubles(self, kind: str, key: str) -> int:
        """How many values are there more than once."""
        table, where = self._rows(kind)
        value = table.values[key]
        twice = (
            select(value.label("v"))
            .where(*where, func.jsonb_exists(table.values, key))
            .group_by(value)
            .having(func.count() > 1)
            .subquery()
        )
        return int(await self.session.scalar(select(func.count()).select_from(twice)) or 0)

    async def unfit(self, kind: str, old: Detail, new: Detail) -> tuple[int, int]:
        """(how many values there are, how many can't become the new type)."""
        total = wrong = 0
        async for _, values in rows_with(self.session, self.business_id, kind, old.key):
            total += 1
            try:
                turned(old, new, values[old.key])
            except (Wrong, ValueError):
                wrong += 1
        return total, wrong

    async def linked(self, link: str) -> int:
        n = await self.session.scalar(
            select(func.count())
            .select_from(MapLink)
            .where(MapLink.business_id == self.business_id, MapLink.link == link)
        )
        return int(n or 0)

    async def linked_twice(self, link: str) -> int:
        """How many things have more than one of this link."""
        several = (
            select(MapLink.from_id)
            .where(MapLink.business_id == self.business_id, MapLink.link == link)
            .group_by(MapLink.from_id)
            .having(func.count() > 1)
            .subquery()
        )
        return int(await self.session.scalar(select(func.count()).select_from(several)) or 0)

    async def without_link(self, kind: str, link: str) -> int:
        have = select(MapLink.from_id).where(MapLink.business_id == self.business_id, MapLink.link == link)
        n = await self.session.scalar(
            select(func.count())
            .select_from(MapRecord)
            .where(
                MapRecord.business_id == self.business_id,
                MapRecord.kind == kind,
                MapRecord.removed_at.is_(None),
                MapRecord.id.not_in(have),
            )
        )
        return int(n or 0)


async def rows_with(
    session: AsyncSession, business_id: uuid.UUID, kind: str, key: str
) -> AsyncIterator[tuple[uuid.UUID, dict[str, Any]]]:
    """Every record of a kind (also one taken away, which can come back) that has this detail filled in."""
    table: Any = MapRecord if kind.startswith(OWN) else MapExtra
    after: uuid.UUID | None = None
    while True:
        stmt = select(table.id, table.values).where(
            table.business_id == business_id, table.kind == kind, func.jsonb_exists(table.values, key)
        )
        if after is not None:
            stmt = stmt.where(table.id > after)
        page = (await session.execute(stmt.order_by(table.id).limit(AT_ONCE))).tuples().all()
        for row_id, values in page:
            yield row_id, values
        if len(page) < AT_ONCE:
            return
        after = page[-1][0]


def retyped(live: Shape, new: Shape) -> list[tuple[str, Detail, Detail]]:
    """The details whose type changes: (kind, as it was, as it will be)."""
    out: list[tuple[str, Detail, Detail]] = []
    for kind in [*(k.key for k in new.kinds), *(e.kind for e in new.extras)]:
        before = {d.id: d for d in live.details_of(kind)}
        for d in new.details_of(kind):
            old = before.get(d.id)
            if old is not None and old.type != d.type:
                out.append((kind, old, d))
    return out


async def convert(session: AsyncSession, business_id: uuid.UUID, live: Shape, new: Shape) -> None:
    """Write the kept values of every detail that changes type in its new type. Called once it is known they all fit."""
    for kind, old, d in retyped(live, new):
        table: Any = MapRecord if kind.startswith(OWN) else MapExtra
        rows = [
            {"id": row_id, "values": {**values, d.key: turned(old, d, values[d.key])}}
            async for row_id, values in rows_with(session, business_id, kind, d.key)
        ]
        for n in range(0, len(rows), AT_ONCE):
            await session.execute(update(table), rows[n : n + AT_ONCE])


# ---------------------------------------------------------------- the comparison


async def compare(session: AsyncSession, business_id: uuid.UUID, live: Shape, new: Shape) -> list[Change]:
    held = Held(session, business_id)
    out: list[Change] = []
    before = {k.id: k for k in live.kinds}
    for k in new.kinds:
        out += await _kind(held, before.get(k.id), k)
    for e in new.extras:
        old = live.added_to(e.kind)
        out += await _details(held, e.kind, title_of(new, e.kind), old.details if old else [], e.details)
    links = {x.id: x for x in live.links}
    for x in new.links:
        out += await _link(held, new, links.get(x.id), x)
    if not out and set(live.shown) != set(new.shown):
        out.append(Change("The picture shows other built-in things."))
    return out


async def _kind(held: Held, old: Kind | None, k: Kind) -> list[Change]:
    if old is None:
        if k.hidden:
            return []
        shown = [d for d in k.details if not d.hidden]
        said = f", with {many(len(shown), 'detail')}" if shown else ""
        only = " Only the owner and admins see it." if k.private else ""
        return [Change(f"“{k.title}” is added{said}.{only}")]
    if old.hidden and k.hidden:
        return []
    n = await held.records(k.key)
    if k.hidden:
        if not n:
            return [Change(f"“{old.title}” is taken out. There are none yet.")]
        return [Change(f"“{old.title}” is taken out. {_kept(n)}", owner=True)]
    out: list[Change] = []
    if old.hidden:
        back = f", with its {many(n, 'record')}" if n else ""
        out.append(Change(f"“{k.title}” comes back{back}.", owner=n > 0))
    elif old.title != k.title:
        out.append(Change(f"“{old.title}” is now called “{k.title}”."))
    elif (old.many, old.what, old.name_label) != (k.many, k.what, k.name_label):
        out.append(Change(f"Some words about “{k.title}” change."))
    if old.department != k.department:
        out.append(
            Change(
                f"“{k.title}” moves from {AREAS[old.department]} to {AREAS[k.department]}. People let into only "
                f"{AREAS[k.department]} will see it, and those let into only {AREAS[old.department]} won't.",
                owner=n > 0,
            )
        )
    out += _private(k.title, old.private, k.private, n)
    if old.person != k.person:
        out.append(
            Change(
                f"The name of a “{k.title}” is a person's name now, and goes when that person asks to be forgotten."
                if k.person
                else f"The name of a “{k.title}” isn't a person's name now, and stays when they ask to be forgotten.",
                owner=not k.person and n > 0,
            )
        )
    out += await _details(held, k.key, k.title, old.details, k.details)
    out += _actions(old, k)
    return out


def _kept(n: int) -> str:
    return (
        "Its one record is kept out of sight, and comes back with it."
        if n == 1
        else f"Its {n:,} records are kept out of sight, and come back with it."
    )


def _private(title: str, was: bool, now: bool, n: int) -> list[Change]:
    if was == now:
        return []
    if now:
        return [Change(f"“{title}” is for the owner and admins only from now on.")]
    return [Change(f"“{title}” can be seen by the whole team, not only the owner and admins.", owner=n > 0)]


async def _details(held: Held, kind: str, of: str, old: list[Detail], new: list[Detail]) -> list[Change]:
    before = {d.id: d for d in old}
    out: list[Change] = []
    for d in new:
        was = before.get(d.id)
        if was is None:
            if not d.hidden:
                only = " Only the owner and admins see it." if d.private else ""
                out.append(Change(f"“{of}” gets the detail “{d.title}”: {TYPE_WORDS[d.type]}.{only}"))
        elif was.hidden and d.hidden:
            continue
        elif d.hidden:
            n = await held.filled(kind, d.key)
            said = f" {many(n, 'record has it', 'records have it')} filled in; that is kept." if n else ""
            out.append(Change(f"“{was.title}” is taken out of “{of}”.{said}", owner=n > 0))
        else:
            if was.hidden:
                n = await held.filled(kind, d.key)
                said = f", with what {many(n, 'record')} had" if n else ""
                out.append(Change(f"“{d.title}” comes back on “{of}”{said}.", owner=n > 0))
            out += await _detail(held, kind, of, was, d)
    if [d.id for d in new if d.id in before and not d.hidden] != [
        d.id for d in old if not d.hidden and any(x.id == d.id and not x.hidden for x in new)
    ]:
        out.append(Change(f"The details of “{of}” are in another order."))
    return out


async def _detail(held: Held, kind: str, of: str, was: Detail, d: Detail) -> list[Change]:
    out: list[Change] = []
    where = f"“{d.title}” on “{of}”"
    if was.title != d.title:
        out.append(Change(f"“{was.title}” on “{of}” is now called “{d.title}”."))
    elif was.hint != d.hint:
        out.append(Change(f"The hint under {where} changes."))
    if was.type != d.type:
        total, wrong = await held.unfit(kind, was, d)
        if wrong:
            out.append(
                Change(
                    f"{where} can't become {TYPE_WORDS[d.type]}: {wrong:,} of {many(total, 'value')} don't fit. "
                    "Put those right first, or add a new detail beside it.",
                    "stop",
                )
            )
        else:
            fits = f" All {many(total, 'value')} fit." if total > 1 else " The one value there fits." if total else ""
            out.append(Change(f"{where} changes from {TYPE_WORDS[was.type]} to {TYPE_WORDS[d.type]}.{fits}"))
    elif d.type == "choice":
        out += await _choices(held, kind, where, was, d)
    if d.required and not was.required:
        lacks = (await held.records(kind) if kind.startswith(OWN) else 0) - await held.filled(kind, d.key)
        said = (
            f" {many(lacks, 'record')} without it can stay as they are until somebody changes them."
            if lacks > 0
            else ""
        )
        out.append(Change(f"{where} has to be filled in from now on.{said}"))
    elif was.required and not d.required:
        out.append(Change(f"{where} can be left empty."))
    if d.unique and not was.unique:
        twice = await held.doubles(kind, d.key)
        if twice:
            out.append(
                Change(
                    f"{where} can't be made different for each one yet: {many(twice, 'value')} "
                    f"{'is' if twice == 1 else 'are'} there more than once.",
                    "stop",
                )
            )
        else:
            out.append(Change(f"{where} has to be different for each one."))
    elif was.unique and not d.unique:
        out.append(Change(f"{where} can be the same on several."))
    if was.private != d.private:
        out += _private(d.title, was.private, d.private, await held.filled(kind, d.key))
    if was.personal != d.personal:
        goes = "goes" if d.personal else "stays"
        text = f"{where} {goes} when the person it is about asks to be forgotten."
        out.append(Change(text, owner=not d.personal and await held.filled(kind, d.key) > 0))
    if was.stands != d.stands and not d.hidden:
        out.append(
            Change(
                f"{where} now says where it stands, and makes the board."
                if d.stands
                else f"{where} doesn't make the board any more."
            )
        )
    return out


async def _choices(held: Held, kind: str, where: str, was: Detail, d: Detail) -> list[Change]:
    before = {c.key: c for c in was.choices}
    out: list[Change] = []
    added = [c.title for c in d.choices if not c.hidden and (c.key not in before or before[c.key].hidden)]
    if added:
        out.append(Change(f"{where} can also be: {', '.join(f'“{t}”' for t in added)}."))
    for c in d.choices:
        old = before.get(c.key)
        if old is None or old.hidden:
            continue
        if c.hidden:
            n = await held.at(kind, d.key, c.key)
            said = f" {many(n, 'record stays', 'records stay')} at it until somebody changes them." if n else ""
            out.append(Change(f"“{old.title}” can't be chosen for {where} any more.{said}"))
        elif c.title != old.title:
            out.append(Change(f"The choice “{old.title}” of {where} is now called “{c.title}”."))
    return out


def _actions(old: Kind, k: Kind) -> list[Change]:
    before = {a.id: a for a in old.actions}
    out: list[Change] = []
    for a in k.actions:
        was = before.get(a.id)
        if (was is None or was.hidden) and not a.hidden:
            yes = " It asks for a yes first." if a.yes else ""
            out.append(Change(f"“{k.title}” gets the action “{a.title}”.{yes}"))
        elif was is not None and not was.hidden and a.hidden:
            out.append(Change(f"The action “{was.title}” is taken out of “{k.title}”."))
        elif was is not None and not a.hidden and was != a:
            ranks = ("owner", "admin", "anyone")
            wider = ranks.index(a.who) > ranks.index(was.who)
            looser = (was.yes and not a.yes) or wider
            said = " It doesn't ask for a yes any more." if was.yes and not a.yes else ""
            said += " More people can do it." if wider else ""
            out.append(Change(f"The action “{a.title}” of “{k.title}” changes.{said}", owner=looser))
    return out


async def _link(held: Held, new: Shape, was: Link | None, x: Link) -> list[Change]:
    ends = f"“{title_of(new, x.of)}” and “{title_of(new, x.to)}”"
    out: list[Change] = []
    if was is None or was.hidden:
        if x.hidden:
            return []
        n = await held.linked(x.key) if was is not None else 0
        back = f" again, with {many(n, 'link')} there from before" if n else ""
        out.append(Change(f"{ends} are linked{back}: {x.title} one way, {x.back} the other.", owner=n > 0))
    if was is None:
        return out
    of = new.kind(x.of)
    if x.hidden:
        if of is not None and of.hidden:
            return []  # it goes with the kind, which is said already
        n = await held.linked(x.key)
        said = f" {many(n, 'link is', 'links are')} kept out of sight." if n else ""
        return [Change(f"The link between {ends} is taken out.{said}", owner=n > 0)]
    if not was.hidden and (was.title, was.back) != (x.title, x.back):
        out.append(Change(f"The link between {ends} is called {x.title} one way and {x.back} the other."))
    if (was.of, was.to) != (x.of, x.to):
        out.append(Change(f"A link can't be moved to other ends. Take out “{was.title}” and add a new one.", "stop"))
    if was.many and not x.many:
        n = await held.linked_twice(x.key)
        if n:
            text = f"“{x.title}” can't be only one yet: {many(n, 'record has', 'records have')} more than one."
            out.append(Change(text, "stop"))
        else:
            out.append(Change(f"A “{title_of(new, x.of)}” has only one {x.title}."))
    elif x.many and not was.many:
        out.append(Change(f"A “{title_of(new, x.of)}” can have more than one {x.title}."))
    if x.required and not was.required:
        n = await held.without_link(x.of, x.key)
        said = f" {many(n, 'record')} without one can stay as they are until somebody changes them." if n else ""
        out.append(Change(f"A “{title_of(new, x.of)}” has to have a {x.title} from now on.{said}"))
    elif was.required and not x.required:
        out.append(Change(f"A “{title_of(new, x.of)}” can be without a {x.title}."))
    if was.private != x.private:
        out += _private(f"{x.title} of {title_of(new, x.of)}", was.private, x.private, await held.linked(x.key))
    return out
