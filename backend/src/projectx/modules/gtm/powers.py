"""GTM powers: everything the go-to-market (and business development) department can do, as switchable parts.

Each power says what it does, whether it is on, its settings (with type and limits, so any client can render and
validate them), and what it needs connected, with the endpoint that connects or changes each one. Turning a power
off stops its scheduled work; the records it made stay. Settings live in ``businesses.settings["gtm"]``, so every
existing reader of those settings sees the same values.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from projectx.kernel.errors import NotFound, ValidationFailed
from projectx.modules.gtm.config import gtm_settings, update_gtm_settings
from projectx.spine.tenancy.models import Business

if TYPE_CHECKING:
    from projectx.services import Services

SettingType = Literal["bool", "int", "float", "choice", "hours", "text"]
NeedKind = Literal["integration", "app", "channel", "ad_account"]


@dataclass(frozen=True)
class Setting:
    path: str  # where it lives in the GTM settings, e.g. "newsletter.send_hour"
    label: str
    type: SettingType
    hint: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class Need:
    """Something the power uses from outside. `keys` are alternatives: any one of them connected is enough."""

    kind: NeedKind
    keys: tuple[str, ...]
    label: str
    required: bool = True
    why: str = ""


@dataclass(frozen=True)
class Power:
    key: str
    title: str
    summary: str
    does: tuple[str, ...]
    settings: tuple[Setting, ...] = ()
    needs: tuple[Need, ...] = ()
    can_turn_off: bool = True
    endpoints: tuple[str, ...] = ()  # where its own work is managed (paths under /api/v1/b/{business_id})
    extra: dict[str, Any] = field(default_factory=dict)


SOCIAL = (
    "instagram",
    "facebook",
    "threads",
    "tiktok",
    "youtube",
    "linkedin",
    "x",
    "bluesky",
    "pinterest",
    "reddit",
    "telegram",
)
MODEL = Need(
    "integration",
    ("openai_compat", "anthropic"),
    "Your own AI models",
    required=False,
    why="Uses the platform's models unless you connect your own.",
)
EMAIL = Need(
    "integration",
    ("smtp",),
    "Your own email domain",
    required=False,
    why="Sends from the platform's address with your name unless you connect your own mail server.",
)

POWERS: dict[str, Power] = {
    p.key: p
    for p in (
        Power(
            "goals",
            "Goals and strategy",
            "One main goal with a deadline and budget; the plan to reach it and the daily pace check.",
            (
                "Turns a goal into a plan and campaigns",
                "Checks pace every morning and says when it's off track",
                "Diagnoses why a goal is behind",
            ),
            can_turn_off=False,
            endpoints=("/gtm/goals",),
        ),
        Power(
            "content",
            "Content studio",
            "Plans, writes and checks posts for every place you post, from one idea.",
            (
                "Plans a week of content for each active campaign",
                "Writes a version for each place it goes",
                "Checks your brand, any claims and repeats before you see it",
                "Brings in stories from your blog or news feed",
            ),
            settings=(
                Setting(
                    "ai_label",
                    "Saying a post was made with AI",
                    "choice",
                    "The platform's own label, words in the post, or nothing",
                    choices=("platform", "text", "off"),
                ),
            ),
            needs=(
                MODEL,
                Need(
                    "app",
                    ("google_drive", "notion", "dropbox", "onedrive"),
                    "Your documents",
                    required=False,
                    why="Lets the AI draw on your own briefs, notes and decks.",
                ),
            ),
            endpoints=("/gtm/content", "/gtm/campaigns"),
        ),
        Power(
            "publishing",
            "Social publishing",
            "Publishes approved posts at the best hours and reads them back to confirm.",
            (
                "Schedules posts at your posting hours",
                "Posts to each of your accounts",
                "Verifies every post went live",
                "Collects reach and engagement",
            ),
            settings=(Setting("posting_hours.default", "Posting hours", "hours", "Hours of the day, 0 to 23"),),
            needs=(Need("channel", SOCIAL, "A social account", why="Connect at least one account to publish."),),
            endpoints=("/gtm/channels",),
        ),
        Power(
            "ads",
            "Paid ads",
            "Runs ad campaigns within caps you set, pausing what doesn't pay.",
            ("Launches campaigns after your approval", "Moves budget to what brings leads", "Stops at your caps"),
            needs=(Need("ad_account", ("meta", "google"), "An ad account"),),
            endpoints=("/gtm/ads",),
        ),
        Power(
            "crm",
            "Customers and deals",
            "Every contact and deal in one place, moved along by what people do.",
            (
                "Gives new people points and says when they look ready to buy",
                "Keeps separate lists of deals for customers, advertisers and partners",
                "Runs your automations when contacts change stage",
            ),
            settings=(
                Setting("mql_threshold", "Points before someone counts as ready to buy", "int", "0 to 100", 0, 100),
                Setting(
                    "score_half_life_days",
                    "Days until old activity counts half",
                    "int",
                    "How fast old activity fades",
                    1,
                    365,
                ),
            ),
            needs=(
                Need(
                    "app",
                    ("hubspot", "salesforce", "pipedrive", "zoho_crm"),
                    "The customer list you already keep elsewhere",
                    required=False,
                    why="Lets the AI read contacts and deals you keep there.",
                ),
            ),
            can_turn_off=False,
            endpoints=("/gtm/contacts", "/gtm/deals", "/gtm/pipelines"),
        ),
        Power(
            "sequences",
            "Email and WhatsApp follow-ups",
            "Welcomes new people, keeps in touch and wins back quiet ones, only with their consent.",
            (
                "Starts when someone reaches a stage, such as a new lead",
                "Sends each step at the right time",
                "Stops on reply, unsubscribe or purchase",
            ),
            needs=(EMAIL, Need("channel", ("whatsapp",), "WhatsApp Business", required=False)),
            endpoints=("/gtm/sequences",),
        ),
        Power(
            "newsletter",
            "Newsletter",
            "Builds an issue from your approved content and sends it to people who signed up for it.",
            ("Collects the week's best content", "Sends after your approval", "Archives every issue"),
            settings=(
                Setting("newsletter.send_hour", "Send hour", "int", "Local hour, 0 to 23", 0, 23),
                Setting("newsletter.double_opt_in", "Confirm sign-ups by email", "bool"),
            ),
            needs=(EMAIL,),
            endpoints=("/gtm/newsletter",),
            extra={"enabled_path": "newsletter.enabled"},
        ),
        Power(
            "inbox",
            "Replies and inbox",
            "Reads comments and messages, answers common questions, and passes the rest to you.",
            (
                "Sorts what arrives",
                "Answers common questions from your help articles",
                "Hands anything uncertain to a person",
            ),
            settings=(
                Setting(
                    "inbox.auto_reply_confidence",
                    "Answer alone when at least this sure",
                    "float",
                    "0.5 to 1; higher means it asks you more often",
                    0.5,
                    1.0,
                ),
            ),
            needs=(MODEL,),
            endpoints=("/gtm/inbox",),
        ),
        Power(
            "community",
            "Community",
            "Runs your Discord: welcomes members and tracks who is active.",
            ("Welcomes new members", "Tracks activity", "Adds members to your contacts"),
            needs=(Need("channel", ("discord",), "A Discord server"),),
            endpoints=("/gtm/discord",),
        ),
        Power(
            "growth",
            "Growth pages and links",
            "Sign-up pages, short links that count clicks, referrals and an optional public page of your numbers.",
            ("Publishes sign-up pages", "Tracks every link", "Runs referral rewards"),
            settings=(
                Setting("public_dashboard.enabled", "Show a public dashboard", "bool"),
                Setting("require_consent_cookies", "Ask for cookie consent", "bool"),
            ),
            endpoints=("/gtm/landing-pages", "/gtm/links"),
        ),
        Power(
            "payments",
            "Checkout and payments",
            "Payment and subscription links that move a contact to customer when they pay.",
            ("Creates pay and subscribe links", "Marks deals won when payment lands"),
            needs=(Need("integration", ("razorpay", "stripe", "paypal"), "A payment provider"),),
            endpoints=("/gtm/payments",),
        ),
        Power(
            "analytics",
            "Reports",
            "A weekly report in plain words and, if you choose, anonymous benchmarks against similar businesses.",
            ("Writes the weekly report", "Compares you with similar businesses if you share"),
            settings=(Setting("benchmarks.share", "Share anonymous numbers for benchmarks", "bool"),),
            needs=(Need("app", ("google_analytics", "google_search_console"), "Website analytics", required=False),),
            endpoints=("/gtm/analytics",),
        ),
        Power(
            "learning",
            "Experiments and learning",
            "Tests openings, formats and times against each other and keeps what works.",
            ("Runs experiments", "Picks winners with enough evidence", "Feeds what it learns into planning"),
            endpoints=("/gtm/experiments",),
        ),
        Power(
            "compliance",
            "Consent and privacy",
            "Keeps track of who said yes, who left and who asked about their data.",
            ("Records consent with evidence", "Honours unsubscribes at once", "Handles access and deletion requests"),
            can_turn_off=False,
            endpoints=("/gtm/compliance",),
        ),
    )
}


# ---------------------------------------------------------------- reading and writing


def _get(tree: dict[str, Any], path: str) -> Any:
    node: Any = tree
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def power_on(business: Business, key: str) -> bool:
    """Whether a power may do its work for this business. Unknown keys and unset ones are on (the old behaviour)."""
    power = POWERS.get(key)
    if power is None or not power.can_turn_off:
        return True
    settings = gtm_settings(business)
    if "enabled_path" in power.extra:
        return bool(_get(settings, power.extra["enabled_path"]))
    return bool((settings.get("powers") or {}).get(key, True))


def _coerce(s: Setting, value: Any) -> Any:
    if s.type == "bool":
        if not isinstance(value, bool):
            raise ValidationFailed(f"{s.label} must be true or false")
        return value
    if s.type in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValidationFailed(f"{s.label} must be a number")
        if s.type == "int" and int(value) != value:
            raise ValidationFailed(f"{s.label} must be a whole number")
        number = int(value) if s.type == "int" else float(value)
        if (s.minimum is not None and number < s.minimum) or (s.maximum is not None and number > s.maximum):
            raise ValidationFailed(f"{s.label} must be between {s.minimum:g} and {s.maximum:g}")
        return number
    if s.type == "choice":
        if value not in s.choices:
            raise ValidationFailed(f"{s.label} must be one of: {', '.join(s.choices)}")
        return value
    if s.type == "hours":
        if not isinstance(value, list) or not value or len(value) > 12:
            raise ValidationFailed(f"{s.label} must be a list of 1 to 12 hours")
        if any(isinstance(h, bool) or not isinstance(h, int) or not 0 <= h <= 23 for h in value):
            raise ValidationFailed(f"{s.label}: each hour must be a whole number from 0 to 23")
        return sorted(set(value))
    if not isinstance(value, str) or len(value) > 500:
        raise ValidationFailed(f"{s.label} must be text up to 500 characters")
    return value.strip()


def get_power(key: str) -> Power:
    power = POWERS.get(key)
    if power is None:
        raise NotFound(f"Unknown power {key!r}")
    return power


def change(business: Business, key: str, *, enabled: bool | None, settings: dict[str, Any]) -> None:
    """Validate every value first, then write them together, so a bad value changes nothing."""
    power = get_power(key)
    known = {s.path: s for s in power.settings}
    unknown = set(settings) - set(known)
    if unknown:
        raise ValidationFailed(f"{power.title} has no setting {', '.join(sorted(unknown))}")
    if enabled is False and not power.can_turn_off:
        raise ValidationFailed(f"{power.title} is always on")
    values = {path: _coerce(known[path], v) for path, v in settings.items()}
    current = gtm_settings(business)
    patch: dict[str, Any] = {}
    for path, value in values.items():
        top, *rest = path.split(".")
        if not rest:
            patch[top] = value
            continue
        branch = copy.deepcopy(patch.get(top, current.get(top) or {}))
        node = branch
        for part in rest[:-1]:
            node = node.setdefault(part, {})
        node[rest[-1]] = value
        patch[top] = branch
    if enabled is not None and power.can_turn_off:
        if "enabled_path" in power.extra:
            top, leaf = power.extra["enabled_path"].split(".")
            patch[top] = {**copy.deepcopy(patch.get(top, current.get(top) or {})), leaf: enabled}
        else:
            patch["powers"] = {**(current.get("powers") or {}), key: enabled}
    if patch:
        update_gtm_settings(business, patch)


async def _connected(session: AsyncSession, services: Services, business: Business, need: Need) -> list[str]:
    """Which of the need's alternatives this business has ready."""
    from projectx.modules.gtm.models import AdAccount, ChannelAccount
    from projectx.spine.apps.models import AppConnection
    from projectx.spine.integrations.service import is_ready

    if need.kind == "integration":
        return [k for k in need.keys if await is_ready(services, business.id, k)]
    model: Any = {"channel": ChannelAccount, "ad_account": AdAccount, "app": AppConnection}[need.kind]
    column = model.app if need.kind == "app" else model.platform
    ok_status = ("connected",) if need.kind == "app" else ("connected", "practice")
    rows = await session.execute(
        select(column, func.count()).where(column.in_(need.keys), model.status.in_(ok_status)).group_by(column)
    )
    return [k for k, n in rows.all() if n]


def _connect_hint(need: Need, key: str) -> dict[str, str]:
    """The call that connects or changes this tool (paths under /api/v1/b/{business_id})."""
    if need.kind == "integration":
        return {"method": "PUT", "path": f"/integrations/{key}", "alt": f"POST /integrations/{key}/platform"}
    if need.kind == "app":
        return {"method": "POST", "path": f"/apps/{key}/connect"}
    if need.kind == "ad_account":
        return {"method": "POST", "path": "/gtm/ads/accounts"}
    if key == "discord":
        return {"method": "GET", "path": "/gtm/discord/install"}
    return {"method": "GET", "path": f"/gtm/channels/oauth/{key}/start", "alt": "POST /gtm/channels/token"}


async def view(session: AsyncSession, services: Services, business: Business, power: Power) -> dict[str, Any]:
    settings = gtm_settings(business)
    needs, missing = [], []
    for need in power.needs:
        have = await _connected(session, services, business, need)
        if need.required and not have:
            missing.append(need.label)
        needs.append(
            {
                "kind": need.kind,
                "label": need.label,
                "required": need.required,
                "why": need.why,
                "connected": have,
                "options": [{"key": k, **_connect_hint(need, k)} for k in need.keys],
            }
        )
    on = power_on(business, power.key)
    return {
        "key": power.key,
        "title": power.title,
        "summary": power.summary,
        "does": list(power.does),
        "enabled": on,
        "can_turn_off": power.can_turn_off,
        "status": "off" if not on else "needs_setup" if missing else "ready",
        "missing": missing,
        "settings": [
            {
                "path": s.path,
                "label": s.label,
                "type": s.type,
                "hint": s.hint,
                "minimum": s.minimum,
                "maximum": s.maximum,
                "choices": list(s.choices),
                "value": _get(settings, s.path),
            }
            for s in power.settings
        ],
        "needs": needs,
        "endpoints": list(power.endpoints),
    }
