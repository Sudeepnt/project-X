"""When an owner keeps an action at "draft only", its card is a task: a person does the work and marks it done. This
notes what that means here: the answer is on the review site, the journalist or customer was written to, or (as only
we can put an episode on the feed) the episode goes out on that person's word."""

from __future__ import annotations

import uuid
from typing import Any

from projectx.kernel.time import utcnow
from projectx.modules.gtm import media, reputation
from projectx.modules.gtm.reputation import Journalist, Pitch, Review, ReviewAsk
from projectx.spine.bus import BusContext, on
from projectx.spine.decisions.models import Decision

ACTIONS = {
    media.PUBLISH_EPISODE.key,
    reputation.REPLY_REVIEW.key,
    reputation.SEND_PITCH.key,
    reputation.ASK_FOR_REVIEW.key,
}


@on("spine.decision.completed", "gtm.reputation_by_hand", when=lambda d: d.get("action_type") in ACTIONS)
async def on_done_by_hand(ctx: BusContext) -> dict[str, Any] | None:
    async with ctx.services.db.tenant(ctx.business_id) as session:
        card = await session.get(Decision, uuid.UUID(ctx.data["decision_id"]))
        if card is None or card.status != "done":
            return None
        p = card.payload
        if card.action_type == media.PUBLISH_EPISODE.key:
            e = await session.get(media.Episode, uuid.UUID(p["episode_id"]), with_for_update=True)
            if e is not None and e.status != "published":
                await media.put_out(session, ctx.business_id, e)
        elif card.action_type == reputation.REPLY_REVIEW.key:
            r = await session.get(Review, uuid.UUID(p["review_id"]), with_for_update=True)
            if r is not None and r.replied_at is None:
                r.reply = str(p.get("text") or "")[:2000]
                await reputation.answer_pasted(session, ctx.business_id, r.id)
        elif card.action_type == reputation.SEND_PITCH.key:
            pitch = await session.get(Pitch, uuid.UUID(p["pitch_id"]), with_for_update=True)
            if pitch is not None and pitch.status == "draft":
                pitch.status = "sent"
                person = await session.get(Journalist, pitch.journalist_id, with_for_update=True)
                if person is not None:
                    person.last_pitched_at = utcnow()
                await reputation._emit(session, ctx.business_id, "gtm.pitch.sent", "pitch", pitch.id, "sent")
        else:
            ask = await session.get(ReviewAsk, uuid.UUID(p["ask_id"]), with_for_update=True)
            if ask is not None and ask.status != "sent":
                ask.status = "sent"
                await reputation._emit(session, ctx.business_id, "gtm.review.asked", "review_ask", ask.id, "sent")
        return {"done": card.action_type}
