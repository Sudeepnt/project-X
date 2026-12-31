"""The draft, publishing it as the next version, and going back to an older one.

There is one draft for a business, whoever works on it: the owner or an admin, or one of our people who looks after
them. Publishing makes it the next version, in use from that moment. Going back takes an older version's document and
publishes it as a new one, so the history only ever grows, and nothing kept since is lost.

When one of ours publishes, the owner and admins get a notice that says what changed. When that would take something
with records out of sight, or let more people see something, it isn't published: it becomes a card that only the
owner or an admin of the business can answer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import Conflict, NotFound, ValidationFailed
from projectx.spine.decisions import service as decisions
from projectx.spine.decisions.executors import ExecutionContext, ExecutionResult, executor, undoer
from projectx.spine.decisions.models import Decision
from projectx.spine.jobs.registry import PermanentFailure
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.map import changes, shape, starters
from projectx.spine.map.changes import Change
from projectx.spine.map.models import MapDraft, MapVersion
from projectx.spine.map.shape import Shape
from projectx.spine.notifications.service import notify
from projectx.spine.policy.actions import ActionType, register_action
from projectx.spine.policy.levels import Level
from projectx.spine.tenancy.areas import AREAS

PUBLISH = "spine.map.change_map"
PAGE = "/business?tab=links&map=versions"  # where a notice about the map leads


class MapPublished(EventData):
    version: int
    changes: int
    side: str
    back_to: int | None


register_event("spine.map.published", "The map of the business was changed", MapPublished)

register_action(
    ActionType(
        key=PUBLISH,
        module="spine",
        pack="spine.map",
        title="Change the map of the business",
        description="Publish a change to the business's own map that takes something with records out of sight, or "
        "lets more people see something. Prepared by the Project X team.",
        yes="Approve the change",
        default_level=Level.ASK_FIRST,
        max_level=Level.ASK_FIRST,
        reversible=True,
        undo="Go back to the version before.",
        pay=True,  # for the owner and admins only: it can name what only they see
        theirs_only=True,  # our people asked, so our people can't be the ones to say yes
        promotable=False,
    )
)


@dataclass(frozen=True)
class Editor:
    """Who is changing the map. `client`: the business's own owner or admin. `projectx`: one of our people."""

    side: Literal["client", "projectx"]
    user_id: uuid.UUID
    name: str


async def lock(session: AsyncSession, business_id: uuid.UUID) -> None:
    """One change to a business's map at a time."""
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"map:{business_id}"})


async def latest(session: AsyncSession, business_id: uuid.UUID) -> MapVersion | None:
    found: MapVersion | None = await session.scalar(
        select(MapVersion).where(MapVersion.business_id == business_id).order_by(MapVersion.number.desc()).limit(1)
    )
    return found


async def current(session: AsyncSession, business_id: uuid.UUID) -> tuple[int, Shape]:
    """The map in use, whole. Version 0 is a business that has changed nothing yet."""
    found = await latest(session, business_id)
    return (found.number, Shape.model_validate(found.shape)) if found is not None else (0, Shape())


async def _draft(session: AsyncSession, business_id: uuid.UUID) -> MapDraft | None:
    found: MapDraft | None = await session.scalar(
        select(MapDraft).where(MapDraft.business_id == business_id).execution_options(populate_existing=True)
    )
    return found


async def working(session: AsyncSession, business_id: uuid.UUID) -> Shape:
    """The draft, or the map in use when there is none."""
    draft = await _draft(session, business_id)
    return Shape.model_validate(draft.shape) if draft is not None else (await current(session, business_id))[1]


# ---------------------------------------------------------------- what the editor shows


async def editing(session: AsyncSession, business_id: uuid.UUID) -> dict[str, Any]:
    """The document to work on: the draft, or the map in use when nothing is being changed."""
    number, live = await current(session, business_id)
    draft = await _draft(session, business_id)
    now = Shape.model_validate(draft.shape) if draft is not None else live
    held = changes.Held(session, business_id)
    published = {p.id for p in [*live.kinds, *live.links, *(d for k in live.kinds for d in [*k.details, *k.actions])]}
    published |= {d.id for e in live.extras for d in e.details}
    return {
        "version": number,
        "rev": draft.rev if draft is not None else 0,
        "shape": now.model_dump(mode="json"),
        "published": sorted(published),
        "records": {k.key: await held.records(k.key) for k in now.kinds},
        "built_in": _built_in(now),
        "draft": await _draft_view(session, draft),
        "departments": [{"key": k, "title": v} for k, v in AREAS.items()],
        "names": {k.key: shape.type_name(k.key) for k in now.kinds},
    }


# The picture starts with these: a client, and the way from a deal to money.
START = ("client", "deal", "project", "invoice")


def _built_in(now: Shape) -> list[dict[str, Any]]:
    from projectx.spine.twin import objects

    drawn = {*START, *now.shown, *(x.to for x in now.links if not x.hidden), *(e.kind for e in now.extras)}
    out = []
    for kind, t in shape.built_in().items():
        out.append(
            {
                "kind": kind,
                "title": t.title,
                "many": t.many,
                "what": t.about,
                "department": t.kind.department,
                "drawn": kind in drawn,
                "links_to": sorted({x.to for x in objects.links() if x.source == kind and x.to in shape.built_in()}),
                "details": [
                    p.column for p in t.properties.values() if p.kind != "json" and not p.uuid and p.kind != "timestamp"
                ],
            }
        )
    return sorted(out, key=lambda k: str(k["title"]))


async def _draft_view(session: AsyncSession, draft: MapDraft | None) -> dict[str, Any] | None:
    if draft is None:
        return None
    asked = None
    if draft.decision_id is not None:
        card = await session.get(Decision, draft.decision_id)
        if card is not None:
            state = {"pending": "waiting", "approved": "waiting", "executing": "waiting", "rejected": "no"}
            asked = {"id": str(card.id), "state": state.get(card.status, "failed"), "note": card.note}
    return {
        "side": draft.side,
        "by": draft.by_name,
        "at": draft.updated_at.isoformat() if draft.updated_at else None,
        "asked": asked,
    }


async def comparison(session: AsyncSession, business_id: uuid.UUID, side: str) -> dict[str, Any]:
    """What publishing the draft would do, in words."""
    _, live = await current(session, business_id)
    draft = await _draft(session, business_id)
    found = await changes.compare(session, business_id, live, Shape.model_validate(draft.shape)) if draft else []
    return {
        "changes": [c.view() for c in found],
        "can_publish": bool(found) and not any(c.level == "stop" for c in found),
        "asks_owner": side == "projectx" and any(c.owner for c in found),
    }


async def history(session: AsyncSession, business_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(MapVersion).where(MapVersion.business_id == business_id).order_by(MapVersion.number.desc()).limit(200)
    )
    return [
        {
            "number": v.number,
            "at": v.created_at.isoformat(),
            "side": v.side,
            "by": v.by_name,
            "note": v.note,
            "changes": v.changes,
            "back_to": v.back_to,
        }
        for v in rows
    ]


# ---------------------------------------------------------------- changing the draft


async def _withdraw(session: AsyncSession, draft: MapDraft, why: str) -> None:
    """The owner was asked about a draft that is now another one."""
    if draft.decision_id is not None:
        await decisions.cancel(session, draft.business_id, draft.decision_id, reason=why)
        draft.decision_id = None


async def save(session: AsyncSession, business_id: uuid.UUID, raw: Any, rev: int, who: Editor) -> None:
    """Keep the document as the draft. `rev`: the one this change was made on, so nobody writes over somebody else."""
    await lock(session, business_id)
    _, live = await current(session, business_id)
    draft = await _draft(session, business_id)
    if rev != (draft.rev if draft is not None else 0):
        raise Conflict("Somebody else changed the map meanwhile. It is loaded again: make your change once more.")
    new = shape.settle(shape.read(raw), live)
    await _keep(session, business_id, draft, new, who)


async def _keep(
    session: AsyncSession, business_id: uuid.UUID, draft: MapDraft | None, new: Shape, who: Editor
) -> MapDraft:
    kept = new.model_dump(mode="json")
    if draft is None:
        draft = MapDraft(business_id=business_id, rev=0, shape=kept)
        session.add(draft)
    else:
        await _withdraw(session, draft, "The map was changed again before this was answered.")
    draft.shape, draft.rev = kept, draft.rev + 1
    draft.side, draft.by_user_id, draft.by_name = who.side, who.user_id, who.name[:120]
    await session.flush()
    return draft


async def start_from(session: AsyncSession, business_id: uuid.UUID, piece: str, who: Editor) -> None:
    """Add a ready-made piece to the draft."""
    await lock(session, business_id)
    _, live = await current(session, business_id)
    draft = await _draft(session, business_id)
    now = Shape.model_validate(draft.shape) if draft is not None else live
    await _keep(session, business_id, draft, shape.settle(starters.add(now, piece), live), who)


async def throw_away(session: AsyncSession, business_id: uuid.UUID) -> None:
    await lock(session, business_id)
    draft = await _draft(session, business_id)
    if draft is not None:
        await _withdraw(session, draft, "The change to the map was thrown away.")
        await session.delete(draft)
        await session.flush()


# ---------------------------------------------------------------- publishing


async def publish(session: AsyncSession, business_id: uuid.UUID, who: Editor, note: str = "") -> dict[str, Any]:
    await lock(session, business_id)
    draft = await _draft(session, business_id)
    if draft is None:
        raise ValidationFailed("There is nothing to publish.")
    return await _publish(session, business_id, Shape.model_validate(draft.shape), draft, who, note)


async def go_back(session: AsyncSession, business_id: uuid.UUID, number: int, who: Editor) -> dict[str, Any]:
    """An older version again, as a new one. What came since is hidden with its records, like anything taken out."""
    await lock(session, business_id)
    now, live = await current(session, business_id)
    if number == now:
        raise ValidationFailed("That is the version in use.")
    draft = await _draft(session, business_id)
    if draft is not None and draft.decision_id is None:
        raise ValidationFailed("There are changes that aren't published yet. Publish them or throw them away first.")
    old = await session.scalar(
        select(MapVersion).where(MapVersion.business_id == business_id, MapVersion.number == number)
    )
    if old is None and number != 0:
        raise NotFound("There is no such version.")
    before = Shape.model_validate(old.shape) if old is not None else Shape()
    note = f"Back to version {number}" if number else "Back to how it was before the first change"
    return await _publish(session, business_id, shape.settle(before, live), draft, who, note, back_to=number)


async def _publish(
    session: AsyncSession,
    business_id: uuid.UUID,
    new: Shape,
    draft: MapDraft | None,
    who: Editor,
    note: str,
    *,
    back_to: int | None = None,
    approved: bool = False,
) -> dict[str, Any]:
    number, live = await current(session, business_id)
    found = await changes.compare(session, business_id, live, new)
    if not found:
        raise ValidationFailed("Nothing is different from the version in use.")
    if stop := next((c for c in found if c.level == "stop"), None):
        raise ValidationFailed(stop.text)
    if who.side == "projectx" and not approved and any(c.owner for c in found):
        draft = await _keep(session, business_id, draft, new, who)
        return await _ask(session, business_id, draft, found, who, note, back_to)
    await changes.convert(session, business_id, live, new)
    version = MapVersion(
        business_id=business_id,
        number=number + 1,
        shape=new.model_dump(mode="json"),
        note=note.strip()[:300],
        changes=[c.text for c in found],
        side=who.side,
        by_user_id=who.user_id,
        by_name=who.name[:120],
        back_to=back_to,
    )
    session.add(version)
    if draft is not None:
        if not approved:
            await _withdraw(session, draft, "The map was published without it.")
        await session.delete(draft)
    await session.flush()
    await append(
        session,
        business_id=business_id,
        type="spine.map.published",
        actor=Actor.user(who.user_id),
        subject=("map", version.id),
        data={"version": version.number, "changes": len(found), "side": who.side, "back_to": back_to},
    )
    if who.side == "projectx":
        await _tell(session, business_id, version, found)
    return {"published": version.number, "asked": None}


async def _tell(session: AsyncSession, business_id: uuid.UUID, version: MapVersion, found: list[Change]) -> None:
    """A notice for each person who may change the map themselves. Not for everybody: it can name what only they see."""
    from projectx.spine.tenancy.models import Membership

    said = " ".join(c.text for c in found[:4])
    more = f" And {len(found) - 4} more." if len(found) > 4 else ""
    admins = await session.scalars(
        select(Membership.user_id).where(Membership.business_id == business_id, Membership.role.in_(("owner", "admin")))
    )
    for user_id in admins:
        await notify(
            session,
            business_id,
            kind="spine.map.published",
            title=f"{version.by_name or 'The Project X team'} from Project X changed your map",
            body=f"{said}{more} You can go back to how it was with one press.",
            link=PAGE,
            user_id=user_id,
        )


async def _ask(
    session: AsyncSession,
    business_id: uuid.UUID,
    draft: MapDraft,
    found: list[Change],
    who: Editor,
    note: str,
    back_to: int | None,
) -> dict[str, Any]:
    outcome = await decisions.propose(
        session,
        business_id,
        decisions.Proposal(
            action_type=PUBLISH,
            title="A change to your map, prepared by the Project X team",
            summary="\n".join(c.text for c in found),
            why_now="It takes something with records out of sight, or lets more people see something, so it is yours "
            "to decide. Nothing is deleted.",
            if_no="The map stays as it is.",
            payload={
                "rev": draft.rev,
                "note": note,
                "by_name": who.name,
                "by_user_id": str(who.user_id),
                "back_to": back_to,
            },
            requested_by="projectx",
        ),
    )
    if outcome.decision_id is None:
        raise ValidationFailed("This business's rules don't let anybody but the owner change the map this way.")
    draft.decision_id = outcome.decision_id
    await session.flush()
    return {"published": None, "asked": str(outcome.decision_id)}


@executor(PUBLISH)
async def _approved(ctx: ExecutionContext) -> ExecutionResult:
    p = ctx.payload
    who = Editor("projectx", uuid.UUID(p["by_user_id"]), str(p["by_name"]))
    async with ctx.services.db.tenant(ctx.business_id) as session:
        await lock(session, ctx.business_id)
        draft = await _draft(session, ctx.business_id)
        if draft is None or draft.decision_id != ctx.decision_id or draft.rev != p["rev"]:
            raise PermanentFailure("The change was edited after this was asked, so it has to be asked again.")
        before, _ = await current(session, ctx.business_id)
        try:
            out = await _publish(
                session,
                ctx.business_id,
                Shape.model_validate(draft.shape),
                draft,
                who,
                str(p.get("note") or ""),
                back_to=p.get("back_to"),
                approved=True,
            )
        except ValidationFailed as exc:
            raise PermanentFailure(exc.detail) from exc
    return ExecutionResult(data={"version": out["published"]}, undo_payload={"to": before})


@undoer(PUBLISH)
async def _back(ctx: ExecutionContext) -> dict[str, Any]:
    from projectx.spine.tenancy.models import Membership

    async with ctx.services.db.tenant(ctx.business_id) as session:
        owner = await session.scalar(
            select(Membership.user_id)
            .where(Membership.business_id == ctx.business_id, Membership.role == "owner")
            .limit(1)
        )
        assert owner is not None
        out = await go_back(
            session, ctx.business_id, int((ctx.undo_payload or {}).get("to", 0)), Editor("client", owner, "")
        )
    return {"version": out["published"]}
