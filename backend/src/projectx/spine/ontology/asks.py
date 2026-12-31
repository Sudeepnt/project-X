"""Actions: what a program may ask to have done, and what it is told.

A program does nothing by itself here. Each action goes to the very function behind the button on our own screen, so
the same checks run, the same rules decide, and the same card is made. Sending an invoice, crediting money, putting
words in public, a contract, a job offer: a person says yes first, and the answer says it is waiting. An answer never
says "done" for something that waits.

Saying yes to a card is not an action, on purpose: that is what a person is for.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, or_, select

from projectx.api.deps import NEEDS, BusinessContext
from projectx.kernel.errors import AppError, Forbidden, ValidationFailed
from projectx.spine.decisions.models import Decision
from projectx.spine.ledger.events import EventData, register_event
from projectx.spine.ledger.service import Actor, append
from projectx.spine.ontology import own, reads
from projectx.spine.ontology.errors import SdkError, unknown
from projectx.spine.ontology.schema import Property, Sight
from projectx.spine.ontology.sets import value_of
from projectx.spine.tenancy import areas
from projectx.spine.tenancy.service import role_at_least


class SdkAsked(EventData):
    action: str
    decision_id: str | None
    key_id: str | None


register_event("spine.sdk.asked", "A program asked for something to be done", SdkAsked)


@dataclass(frozen=True)
class Input:
    name: str
    kind: str  # object, objects (several), string, long, double, boolean, date, timestamp, people
    title: str
    about: str = ""
    of: str = ""  # for an object: its type
    required: bool = True


Given = dict[str, Any]
Do = Callable[[BusinessContext, Given], Awaitable[Any]]


@dataclass(frozen=True)
class Ask:
    name: str
    key: str  # our own action (spine/policy/actions.py)
    title: str
    about: str
    inputs: tuple[Input, ...]
    do: Do
    role: str = "editor"
    does: tuple[str, str] = ("createObject", "Decision")  # what it comes down to, and to which type


_ASKS: dict[str, Ask] = {}
MOST = 100  # things given to one input
MONEY = "In the currency's smallest unit (cents, paise)."


def _ask(name: str, key: str, title: str, about: str, *inputs: Input, role: str = "editor") -> Callable[[Do], Do]:
    def add(do: Do) -> Do:
        _ASKS[name] = Ask(name, key, title, about, inputs, do, role)
        return do

    return add


def _of(name: str, kind: str, title: str) -> Input:
    return Input(name, "object", title, of=kind)


# ---------------------------------------------------------------- the actions


@_ask("sendInvoice", "finance.send_invoice", "Send an invoice", "Email a draft invoice to its client.",
      _of("invoice", "Invoice", "Invoice"))  # fmt: skip
async def _send_invoice(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.finance.api import send_invoice

    return (await send_invoice(given["invoice"].id, ctx))["decision_id"]


@_ask("creditInvoice", "finance.issue_credit_note", "Credit an invoice", "Take an amount off an invoice.",
      _of("invoice", "Invoice", "Invoice"), Input("amountMinor", "long", "Amount", MONEY),
      Input("reason", "string", "Why"))  # fmt: skip
async def _credit(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.finance.more_api import CreditIn, credit

    body = CreditIn(amount_minor=given["amountMinor"], reason=given["reason"])
    return (await credit(given["invoice"].id, body, ctx))["decision_id"]


@_ask("sendQuote", "finance.send_quote", "Send a quote", "Send a quote that hasn't gone out yet.",
      _of("quote", "Quote", "Quote"))  # fmt: skip
async def _send_quote(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.finance.money_api import send_quote_again

    await send_quote_again(given["quote"].id, ctx)
    return None


@_ask("publishContent", "gtm.publish_post", "Publish a post", "Check a draft post and ask to put it out.",
      _of("content", "ContentItem", "Post"))  # fmt: skip
async def _publish_content(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.gtm.models.content import ContentItem
    from projectx.modules.gtm.publishing_api import check_content

    await check_content(given["content"].id, ctx)
    item = await ctx.session.get(ContentItem, given["content"].id)
    if item is not None and item.decision_id is None:
        raise ValidationFailed("The checks found something to put right first. Open the post to see what.")
    return item.decision_id if item is not None else None


@_ask("publishEpisode", "gtm.publish_episode", "Publish a podcast episode", "Put a recorded episode on the feed.",
      _of("episode", "Episode", "Episode"))  # fmt: skip
async def _publish_episode(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.gtm.reputation_api import publish

    await publish(given["episode"].id, ctx)
    return None


@_ask("askForReview", "gtm.ask_for_review", "Ask for a review", "Ask a client to say publicly how it went.",
      _of("client", "Client", "Client"),
      Input("reason", "string", "What they just finished", required=False))  # fmt: skip
async def _ask_for_review(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.gtm.reputation_api import AskIn, ask_review

    out = await ask_review(AskIn(contact_id=given["client"].id, reason=given["reason"] or "working with us"), ctx)
    if not out["asked"]:
        raise ValidationFailed(out["why_not"])
    return out["decision_id"]


@_ask("writeToPerson", "gtm.send_outreach", "Write to someone for the first time", "Prepare a first email.",
      _of("person", "Person", "Person"))  # fmt: skip
async def _write_to(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.gtm.sales_api import outreach

    await outreach(given["person"].id, ctx)
    return None


@_ask("raiseAdBudget", "gtm.increase_ad_budget", "Raise an ad's daily budget", "Ask to spend more a day on an ad.",
      _of("adCampaign", "AdCampaign", "Ad"),
      Input("dailyBudgetMinor", "long", "New budget a day", MONEY))  # fmt: skip
async def _raise_budget(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.gtm.ads.api import BudgetIn, change_budget

    if given["dailyBudgetMinor"] <= given["adCampaign"].daily_budget_minor:
        raise ValidationFailed("That isn't more than it is now. A budget is lowered on the Ads page, and at once.")
    return (await change_budget(given["adCampaign"].id, BudgetIn(daily_budget_minor=given["dailyBudgetMinor"]), ctx))[
        "decision_id"
    ]


@_ask("pauseAd", "gtm.pause_ad", "Pause an ad", "Ask for an ad to stop spending.",
      _of("adCampaign", "AdCampaign", "Ad"), Input("reason", "string", "Why"))  # fmt: skip
async def _pause_ad(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.gtm.ads import service as ads

    ad = given["adCampaign"]
    if ad.status not in ads.ACTIVE:
        raise ValidationFailed("This ad isn't running")
    out = await ads.propose_pause(
        ctx.session, ctx.business, ad, reason=given["reason"][:500], requested_by=f"user:{ctx.user.id}"
    )
    return out.decision_id


@_ask("sendContractForSignature", "legal.send_for_signature", "Send a contract to sign",
      "Send a draft contract to the people who sign it.", _of("contract", "Contract", "Contract"),
      Input("signers", "people", "Who signs", "Each with a name and an email address."))  # fmt: skip
async def _for_signature(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.legal.drafting_api import SignIn, signatures

    body = SignIn.model_validate({"signers": given["signers"]})
    return (await signatures(given["contract"].id, body, ctx))["decision_id"]


@_ask("orderFromVendor", "ops.send_purchase_order", "Order from a vendor", "Write an order and ask to send it.",
      _of("vendor", "Vendor", "Vendor"), Input("description", "string", "What is ordered"),
      Input("amountMinor", "long", "Amount", MONEY), Input("dueOn", "date", "Needed by"),
      Input("project", "object", "For which job", of="Project", required=False))  # fmt: skip
async def _order(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.ops.delivery_api import OrderIn, order

    body = OrderIn(
        vendor_id=given["vendor"].id,
        project_id=given["project"].id if given["project"] else None,
        description=given["description"],
        amount_minor=given["amountMinor"],
        due_on=given["dueOn"],
    )
    out = await order(body, ctx)
    from projectx.modules.ops.delivery import PurchaseOrder

    po = await ctx.session.get(PurchaseOrder, uuid.UUID(out["id"]))
    return po.decision_id if po is not None else None


@_ask("changePrice", "strategy.change_price", "Change a price", "Ask for a new price for a line in the price book.",
      Input("line", "string", "Line in the price book"), Input("newPriceMinor", "long", "New price", MONEY),
      Input("why", "string", "Why"))  # fmt: skip
async def _change_price(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.strategy.steering_api import ChangeIn, change

    out = await change(ChangeIn(line=given["line"], new_minor=given["newPriceMinor"], why=given["why"]), ctx)
    return out["decision_id"]


@_ask("publishWebsite", "product.publish_site", "Publish the website", "Ask to put the website's pages online.",
      _of("site", "Site", "Website"))  # fmt: skip
async def _publish_site(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.product.website_api import publish

    return (await publish(given["site"].id, ctx))["decision_id"]


@_ask("sendBoardReport", "strategy.send_board_pack", "Send the board report", "Ask to email a quarter's report.",
      _of("boardPack", "BoardPack", "Board report"), role="owner")  # fmt: skip
async def _board(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.strategy.steering_api import send

    await send(given["boardPack"].period, ctx)
    return None


@_ask("offerJob", "people.send_offer", "Offer someone the job", "Ask to send a job offer after an interview.",
      _of("candidate", "Candidate", "Candidate"), Input("salaryMinor", "long", "Pay a month", MONEY),
      Input("startDate", "date", "First day"), role="admin")  # fmt: skip
async def _offer(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.people.hr_api import OfferIn, offer

    body = OfferIn(salary_minor=given["salaryMinor"], start_date=given["startDate"])
    return (await offer(given["candidate"].id, body, ctx))["decision_id"]


@_ask("removeAccess", "admin.revoke_access", "Take away access", "Ask for someone's access to a system to be removed.",
      _of("access", "Access", "Access"), role="admin")  # fmt: skip
async def _remove_access(ctx: BusinessContext, given: Given) -> Any:
    from projectx.modules.legal.admin_api import remove_access

    await remove_access(given["access"].id, ctx)
    return None


# ---------------------------------------------------------------- which of them, for whom


def every() -> tuple[Ask, ...]:
    return tuple(_ASKS.values())


def offered(sight: Sight) -> dict[str, Ask]:
    """The actions of the departments this person sees, about things they see. Whether their role is high enough is
    said when they try, as on our screens, where the button is there and explains itself. The business's own come from
    its map, which is cut down to this person already."""
    out = {
        a.name: a
        for a in _ASKS.values()
        if areas.may_decide(list(sight.areas), a.key, sight.role)
        and all(i.of in sight.types for i in a.inputs if i.of and i.required)
    }
    for a in own.asks(sight):
        out.setdefault(a.name, a)
    return out


def find(sight: Sight, name: str) -> Ask:
    found = offered(sight).get(name)
    if found is None:
        raise unknown("ActionTypeNotFound", f"action called {name!r}", actionType=name)
    return found


# ---------------------------------------------------------------- asking


async def _inputs(ctx: BusinessContext, sight: Sight, ask: Ask, values: Any) -> tuple[Given, dict[str, str]]:
    """What was given, looked up and checked, and what is wrong with it by input."""
    if not isinstance(values, dict):
        raise SdkError("InvalidParameterValue", "The parameters are a list of names with their values.")
    for name in values:
        if name not in {i.name for i in ask.inputs}:
            raise SdkError("UnknownParameter", f"{ask.name} takes no input called {name!r}.", parameter=name)
    given: Given = {own.EMPTIED: {name for name, value in values.items() if value is None}}
    wrong: dict[str, str] = {}
    for i in ask.inputs:
        value = values.get(i.name)
        given[i.name] = None
        if value is None or value == "":
            if i.required:
                wrong[i.name] = f"{i.title}: this is needed."
            continue
        try:
            if i.kind in ("object", "objects"):
                several = value if isinstance(value, list) else [value]
                if (i.kind == "object" and isinstance(value, list)) or len(several) > MOST:
                    raise SdkError("InvalidParameterValue", "Give one." if i.kind == "object" else "Give fewer.")
                keys = [v.get("primaryKeyValue") if isinstance(v, dict) else v for v in several]
                found = [await reads.one(ctx.session, sight, sight.types[i.of], str(k)) for k in keys]
                given[i.name] = found if i.kind == "objects" else found[0]
            elif i.kind == "people":
                if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
                    raise SdkError("InvalidParameterValue", "Give a list, each with a name and an email address.")
                given[i.name] = value
            else:
                given[i.name] = value_of(Property(i.name, i.name, i.kind, i.title), value)
        except SdkError as exc:
            wrong[i.name] = f"{i.title}: {exc.detail}"
    return given, wrong


async def _card(ctx: BusinessContext, ask: Ask, found: Any, about: uuid.UUID | None) -> Decision | None:
    """The card this asking led to: the one named, else one made just now, else the one that already waited."""
    if found is not None:
        return await ctx.session.get(Decision, uuid.UUID(str(found)))
    if about is None:
        return None
    card: Decision | None = await ctx.session.scalar(
        select(Decision)
        .where(
            Decision.business_id == ctx.business_id,
            Decision.action_type == ask.key,
            Decision.subject_id == about,
            or_(Decision.created_at >= func.now(), Decision.status == "pending"),
        )
        .order_by(Decision.created_at.desc())
        .limit(1)
    )
    return card


def _said(card: Decision | None) -> dict[str, Any]:
    if card is None:
        return {
            "status": "stopped",
            "message": "Your rules don't allow this, or the skill that does it is switched off. Nothing will be done.",
        }
    if card.status == "pending" and card.kind == "manual_task":
        told = ("waiting", "It is on the list for a person to do. Nothing has been done yet.")
    elif card.status == "pending":
        told = ("waiting", "It waits for a person to say yes. Nothing has been done yet.")
    elif card.status == "shadow":
        told = ("stopped", "The skill that does this is only being tried out, so it was written down and not done.")
    elif card.status in ("approved", "executing", "executed", "done"):
        told = ("running", "Your rules let this run without asking. It is being done now.")
    else:
        told = ("stopped", "It was turned down or withdrawn. Nothing will be done.")
    return {"status": told[0], "message": told[1], "decisionId": str(card.id)}


def _validation(ask: Ask, wrong: dict[str, str], refused: str | None) -> dict[str, Any]:
    messages = [*wrong.values(), *([refused] if refused else [])]
    return {
        "result": "INVALID" if messages else "VALID",
        "submissionCriteria": [{"configuredFailureMessage": m, "result": "INVALID"} for m in messages],
        "parameters": {
            i.name: {
                "result": "INVALID" if i.name in wrong else "VALID",
                "evaluatedConstraints": [],
                "required": i.required,
            }
            for i in ask.inputs
        },
    }


def _first(exc: ValidationError) -> str:
    error = exc.errors()[0]
    where = str(error["loc"][-1]).replace("_", " ") if error["loc"] else "input"
    return f"{where[:1].upper()}{where[1:]}: {error['msg']}"


async def apply(ctx: BusinessContext, sight: Sight, name: str, body: dict[str, Any], key_id: str | None) -> Any:
    """Ask for an action, or only find out whether it could be asked for (`VALIDATE_ONLY`). Finding out does the
    whole thing and then takes it back, so it can't say yes to something the real asking would refuse."""
    ask = find(sight, name)
    if not role_at_least(ctx.role, ask.role):
        raise Forbidden(NEEDS[ask.role])
    options = body.get("options") or {}
    mode = options.get("mode") or "VALIDATE_AND_EXECUTE"
    if mode not in ("VALIDATE_ONLY", "VALIDATE_AND_EXECUTE"):
        raise SdkError("InvalidApplyActionOptionCombination", f"There is no mode called {mode!r}.")
    given, wrong = await _inputs(ctx, sight, ask, body.get("parameters") or {})
    if wrong:
        return {"validation": _validation(ask, wrong, None)}
    about = next((getattr(given[i.name], "id", None) for i in ask.inputs if i.kind == "object"), None)
    refused: str | None = None
    card: Decision | None = None
    done: own.Made | None = None
    step = await ctx.session.begin_nested()
    try:
        result = await ask.do(ctx, given)
        if isinstance(result, own.Made):
            done = result
            card = await ctx.session.get(Decision, uuid.UUID(done.decision_id)) if done.decision_id else None
        else:
            card = await _card(ctx, ask, result, about)
    except ValidationError as exc:
        refused = _first(exc)
    except AppError as exc:
        if isinstance(exc, Forbidden) or exc.status >= 500:
            raise
        refused = exc.detail
    if refused is not None or mode == "VALIDATE_ONLY":
        await step.rollback()
        return {"validation": _validation(ask, {}, refused)}
    await step.commit()
    if done is not None and card is None:
        answer = {"status": "done", "message": "Done.", "objectId": str(done.record_id)}
    else:
        answer = _said(card) | ({"objectId": str(done.record_id)} if done is not None else {})
    await append(
        ctx.session,
        business_id=ctx.business_id,
        type="spine.sdk.asked",
        actor=Actor.user(ctx.user.id),
        subject=("decision", card.id) if card else None,
        data={"action": ask.key, "decision_id": str(card.id) if card else None, "key_id": key_id},
    )
    out: dict[str, Any] = {"validation": _validation(ask, {}, None), "returnValue": answer}
    if str(options.get("returnEdits") or "NONE") != "NONE":
        made = [{"type": "addObject", "objectType": "Decision", "primaryKey": str(card.id)}] if card else []
        if done is not None and card is None:
            kind = {"createObject": "addObject", "deleteObject": "deleteObject"}.get(ask.does[0], "modifyObject")
            made = [{"type": kind, "objectType": ask.does[1], "primaryKey": str(done.record_id)}]
        out["edits"] = {
            "type": "edits",
            "edits": made,
            "addedObjectCount": sum(e["type"] == "addObject" for e in made),
            "modifiedObjectsCount": sum(e["type"] == "modifyObject" for e in made),
            "deletedObjectsCount": sum(e["type"] == "deleteObject" for e in made),
            "addedLinksCount": 0,
            "deletedLinksCount": 0,
        }
    return out
