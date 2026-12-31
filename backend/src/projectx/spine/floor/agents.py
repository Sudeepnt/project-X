"""Which agent did it, and how to say it.

An agent is one pack ("Help desk", "Payment reminders"). The records name their work in their own ways: a ledger event
type, a job kind, a model task, an action type. This is the one place that turns each of those into an agent and a few
plain words. A new event, job or task nobody lists here still shows, under its department's head; a test names what is
unlisted, so nobody forgets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from typing import Any

from projectx.spine.packs.registry import PACKS

ASSISTANT = "assistant"  # the owner's own assistant, which belongs to no department
OWN = "spine"  # the department key under which the assistant and its helpers are shown: next to the owner

# The start of a ledger event's name -> the agent. The longest match wins.
EVENTS = {
    "finance.invoice": "finance.billing",
    "finance.invoice.overdue": "finance.collections",
    "finance.invoice.escalated": "finance.collections",
    "finance.bill": "finance.payables",
    "finance.bank": "finance.books",
    "finance.month": "finance.books",
    "finance.quote": "finance.quotes",
    "finance.credit_note": "finance.credits",
    "finance.tax": "finance.tax",
    "finance.forecast": "finance.forecast",
    "finance.report": "finance.reports",
    "finance.data_room": "finance.reports",
    "finance.investor_update": "finance.investors",
    "finance.usage": "finance.usage",
    "finance.subscription": "finance.usage",
    "ops.ticket": "ops.support",
    "ops.feedback": "ops.support",
    "ops.project": "ops.delivery",
    "ops.milestone": "ops.delivery",
    "ops.quality": "ops.quality",
    "ops.po": "ops.vendors",
    "ops.job": "ops.capacity",
    "ops.capacity": "ops.capacity",
    "success.health": "success.health",
    "success.customer": "success.health",
    "success.renewal": "success.renewals",
    "success.upsell": "success.renewals",
    "success.onboarding": "success.onboarding",
    "success.article_gap": "success.knowledge",
    "legal.contract": "legal.contracts",
    "legal.redline": "legal.contracts",
    "legal.version": "legal.contracts",
    "legal.signature": "legal.esign",
    "legal.ip": "legal.ip",
    "legal.policy": "legal.privacy",
    "admin.asset": "admin.subscriptions",
    "admin.seats": "admin.subscriptions",
    "admin.purchase": "admin.procurement",
    "admin.travel": "admin.travel",
    "admin.document": "admin.records",
    "admin.backup": "admin.records",
    "admin.access": "admin.tasks",
    "people.payroll": "people.payroll",
    "people.leave": "people.leave",
    "people.candidate": "people.hiring",
    "people.opening": "people.hiring",
    "people.checklist": "people.onboarding",
    "people.employee": "people.onboarding",
    "people.employee.leaving": "people.offboarding",
    "people.employee.left": "people.offboarding",
    "people.review": "people.reviews",
    "people.learning": "people.learning",
    "people.policy": "people.learning",
    "people.claim": "people.claims",
    "people.contractor": "people.contractors",
    "compliance.item": "compliance.calendar",
    "compliance.audit_bundle": "compliance.audit",
    "product.monitor": "product.monitoring",
    "product.bug": "product.bugs",
    "product.analytics": "product.analytics",
    "product.site": "product.website",
    "product.domain": "product.website",
    "gtm.content": "gtm.publisher",
    "gtm.post": "gtm.publisher",
    "gtm.brand_book": "gtm.brand",
    "gtm.campaign": "gtm.campaigns",
    "gtm.ad": "gtm.ads",
    "gtm.mail": "gtm.inbox",
    "gtm.meeting": "gtm.meetings",
    "gtm.message": "gtm.nurture",
    "gtm.newsletter": "gtm.newsletter",
    "gtm.pitch": "gtm.pr",
    "gtm.coverage": "gtm.pr",
    "gtm.outreach": "gtm.outreach",
    "gtm.lead": "gtm.lead_research",
    "gtm.pipeline": "gtm.pipeline",
    "gtm.deal": "gtm.pipeline",
    "gtm.proposal": "gtm.proposals",
    "gtm.partner": "gtm.partners",
    "gtm.podcast": "gtm.podcast",
    "gtm.event": "gtm.events",
    "gtm.talk": "gtm.speaking",
    "gtm.review": "gtm.reviews",
    "gtm.visibility": "gtm.visibility",
    "gtm.experiment": "gtm.experiments",
    "gtm.goal": "gtm.goals",
    "gtm.crisis": "gtm.safety",
    "gtm.rule": "gtm.safety",
    "gtm.report": "gtm.learning",
    "strategy.simulation": "strategy.scenarios",
    "strategy.question": "strategy.scenarios",
    "strategy.opinion": "strategy.scenarios",
    "strategy.opinions": "strategy.scenarios",
    "strategy.outside": "strategy.scenarios",
    "strategy.risk": "strategy.risks",
    "strategy.demand": "strategy.demand",
    "strategy.price": "strategy.pricing",
    "strategy.price_test": "strategy.pricing",
    "strategy.board_pack": "strategy.board",
    "strategy.objective": "strategy.review",
    "network.meeting": "network.handshake",
    "network.handshake": "network.handshake",
    "network.referral": "network.referrals",
    "network.village": "network.village",
    "spine.browser": "spine.browser",
    "spine.calendar": "spine.calendar",
    "spine.app": "spine.apps",
    "spine.assistant": ASSISTANT,
    "spine.agenda": ASSISTANT,
    "spine.reminder": ASSISTANT,
    "spine.toolbox": ASSISTANT,
}
# Written by the platform about itself, or about a card that already shows as a card: not work of its own.
NOT_WORK = (
    "spine.action",
    "spine.decision",
    "spine.help",
    "spine.wallet",
    "spine.autonomy",
    "spine.policy",
    "spine.incident",
    "spine.playbook",
    "spine.coordinator",
    "spine.conditions",
    "spine.contract",
    "spine.billing",
    "spine.business",
    "spine.assistant.woke",
    "spine.context",
    "spine.forecast",
    "spine.integration",
    "spine.mail",
    "spine.mailbox",
    "spine.map",
    "spine.history",
    "spine.reminder.sent",
    "spine.sdk",
    "spine.shadow",
    "gtm.goal.paced",
    "gtm.pipeline.checked",
)


@dataclass(frozen=True)
class Doing:
    agent: str
    now: str  # while it runs
    after: str  # once it has run


# Background jobs a person would recognise as work, in words. Plumbing (passing news between departments, sending an
# email that belongs to a card) is left out on purpose.
JOBS = {
    "finance.books_run": Doing("finance.books", "Copying to your books", "Copied to your books"),
    "gtm.ads_daily": Doing("gtm.ads", "Checking what the ads cost", "Checked what the ads cost"),
    "gtm.build_newsletter": Doing("gtm.newsletter", "Putting the newsletter together", "Put the newsletter together"),
    "gtm.draft_brand_book": Doing("gtm.brand", "Writing your brand book", "Wrote a draft of your brand book"),
    "gtm.generate_content": Doing("gtm.publisher", "Writing a post", "Wrote a post"),
    "gtm.plan_content": Doing("gtm.publisher", "Planning the coming posts", "Planned the coming posts"),
    "gtm.publish": Doing("gtm.publisher", "Putting a post online", "Put a post online"),
    "gtm.repurpose": Doing("gtm.publisher", "Turning one piece into several", "Turned one piece into several"),
    "gtm.send_issue_batch": Doing("gtm.newsletter", "Sending the newsletter", "Sent part of the newsletter"),
    "gtm.send_message": Doing("gtm.nurture", "Sending a message", "Sent a message"),
    "gtm.sync_metrics": Doing("gtm.publisher", "Reading how the posts did", "Read how the posts did"),
    "gtm.take_down": Doing("gtm.publisher", "Taking a post down", "Took a post down"),
    "gtm.triage_inbox": Doing("gtm.inbox", "Reading a new message", "Read a new message"),
    "gtm.verify_post": Doing("gtm.publisher", "Checking a post is really online", "Checked a post is really online"),
    "gtm.weekly_report": Doing("gtm.learning", "Writing the weekly report", "Wrote the weekly report"),
    "gtm.weekly_report_finish": Doing("gtm.learning", "Finishing the weekly report", "Finished the weekly report"),
    "legal.extract_obligations": Doing("legal.contracts", "Reading a contract", "Read a contract"),
    "ops.check_customers": Doing("success.health", "Checking on your customers", "Checked on your customers"),
    "ops.triage_ticket": Doing("ops.support", "Reading a customer's question", "Read a customer's question"),
    "product.check_monitors": Doing("product.monitoring", "Checking your website is up", "Checked your website is up"),
    "product.site_visitor_returned": Doing(
        "product.website", "Noticing a visitor who came back", "Noticed a visitor who came back"
    ),
    "product.write_spec": Doing("product", "Writing down what to build", "Wrote down what to build"),
    "spine.assistant.wake": Doing(ASSISTANT, "Looking at your day", "Looked at your day"),
    "spine.calendar.push_event": Doing("spine.calendar", "Updating your calendar", "Updated your calendar"),
    "spine.calendar.sync": Doing("spine.calendar", "Reading your calendar", "Read your calendar"),
    "spine.context.learn": Doing(ASSISTANT, "Noting something to remember", "Noted something to remember"),
    "toolbox.run": Doing(ASSISTANT, "Working on a file with a built-in tool", "Worked on a file with a built-in tool"),
    "strategy.opinions.refresh": Doing(
        "strategy.scenarios", "Looking at your numbers for an opinion", "Looked at your numbers"
    ),
    "strategy.outside.look": Doing(
        "strategy.scenarios", "Checking what changed in the world outside", "Checked what changed in the world outside"
    ),
    "strategy.whatif.answer": Doing("strategy.scenarios", "Running a simulation", "Ran a simulation"),
}
# Jobs that are part of the engine: nobody would call them work.
PLUMBING = frozenset(
    {
        "finance.refresh_subscription", "finance.settle_checkout", "gtm.ads_share", "gtm.benchmarks_contribute",
        "gtm.import_feeds", "gtm.process_sequences", "gtm.run_automations", "spine.after_manual_task",
        "spine.brain.coach", "spine.brain.detect", "spine.bus.deliver", "spine.daily_cycle", "spine.execute_decision",
        "spine.founder_message", "spine.founder_prompt", "spine.history.run", "spine.mail.sync",
        "spine.own_models.evaluate", "spine.playbooks.update", "spine.send_email", "spine.undo_decision",
        "spine.weekly_cycle", "spine.world.feeds", "spine.world.figures", "spine.world.look",
    }
)  # fmt: skip

# Events whose name says only "changed": what changed is in the event, and these are its words.
SAID: dict[str, tuple[str, dict[str, str]]] = {
    "gtm.post.changed": ("status", {"published": "Posted", "verified": "Checked that the post is really online"}),
    "gtm.content.changed": (
        "status",
        {"draft": "Wrote a draft", "needs_review": "Wrote it, ready to be checked", "published": "Posted"},
    ),
    "gtm.deal.changed": (
        "status",
        {"open": "Moved a deal along", "won": "A deal was won", "lost": "Closed a deal that went quiet"},
    ),
    "gtm.campaign.changed": (
        "status",
        {"active": "Started a campaign", "running": "Started a campaign", "completed": "A campaign ran to its end"},
    ),
    "gtm.ad.changed": ("status", {"active": "Started an ad", "paused": "Paused an ad"}),
    "gtm.experiment.changed": (
        "status",
        {"running": "Started testing two versions", "concluded": "Found which version works better"},
    ),
    "gtm.goal.changed": ("status", {"achieved": "A goal was reached", "active": "Set a goal"}),
    "ops.feedback.received": (
        "kind",
        {"bug": "Noted a problem a customer reported", "feature": "Noted something a customer asked for"},
    ),
    "people.checklist.completed": (
        "kind",
        {"onboarding": "Finished settling someone in", "offboarding": "Finished someone's last steps"},
    ),
    "people.opening.changed": ("status", {"open": "Opened a job", "filled": "Filled a job", "closed": "Closed a job"}),
    "product.site.changed": ("change", {"edited": "Changed the website", "built": "Built the website"}),
    "strategy.objective.changed": ("status", {"met": "A goal was reached", "missed": "A goal's date passed"}),
    "strategy.risk.registered": ("status", {"open": "Wrote down a risk", "closed": "Closed a risk"}),
}
# What an event may say happened that isn't a finished piece of work.
NOT_FINISHED = ("queued", "scheduled", "pending", "cancelled", "failed", "deleted", "archived")


def said(event: str, data: Any, words: dict[str, str]) -> str:
    """What happened, in a few plain words."""
    known = SAID.get(event)
    if known and isinstance(data, dict):
        found = known[1].get(str(data.get(known[0])))
        if found:
            return found
    return words.get(event, "Did a piece of work")


@cache
def of_event(event: str) -> str | None:
    """The agent an event belongs to; None when it isn't work of its own. An event nobody listed goes to the head of
    its department."""
    if any(event == n or event.startswith(f"{n}.") for n in NOT_WORK):
        return None
    parts = event.split(".")
    for n in range(len(parts), 1, -1):
        found = EVENTS.get(".".join(parts[:n]))
        if found:
            return found
    return None if parts[0] in ("spine", "marketplace") else parts[0]


def of_actor(actor_id: str | None) -> str | None:
    """A pack that signed its own work ("pack:ops.support")."""
    key = (actor_id or "").removeprefix("pack:")
    return key if key in PACKS else None


def of_action(action_type: str) -> str | None:
    """The agent that carries out an action: its pack, or the head of the department."""
    from projectx.spine.executives import owner_of
    from projectx.spine.policy.actions import get_action

    action = get_action(action_type)
    if action is not None and action.pack in PACKS:
        return action.pack
    return owner_of(action_type)


def department_of(agent: str) -> str:
    """The department an agent works in. The assistant and what helps it (browser, calendar, apps) sit with the
    owner."""
    if agent == ASSISTANT:
        return OWN
    pack = PACKS.get(agent)
    return pack.module if pack is not None else agent


# A card has room for a word or two. Always words from the agent's own title, so nobody meets two names for one thing.
SHORT = {
    "admin.subscriptions": "Software subscriptions",
    "admin.records": "Filing and backups",
    "compliance.calendar": "Compliance calendar",
    "finance.payables": "Bills",
    "finance.books": "Bookkeeping",
    "finance.tax": "Sales tax",
    "finance.credits": "Credit notes",
    "finance.forecast": "Cash forecast",
    "finance.reports": "Management reports",
    "gtm.nurture": "Lead nurture",
    "gtm.landing": "Landing pages",
    "gtm.pr": "Press list",
    "gtm.safety": "Crisis watch",
    "gtm.speaking": "Speaking",
    "gtm.visibility": "Visibility in search",
    "gtm.style_guide": "Style guide",
    "gtm.outreach": "First emails",
    "gtm.meetings": "Meeting prep",
    "gtm.pipeline": "Pipeline",
    "gtm.proposals": "Proposals",
    "gtm.learning": "Weekly update",
    "gtm.goals": "Goals",
    "legal.contracts": "Templates",
    "legal.ip": "Trademarks",
    "legal.privacy": "Privacy",
    "network.handshake": "Meetings",
    "network.referrals": "Referrals",
    "ops.capacity": "Time and capacity",
    "ops.vendors": "Contractor and vendor",
    "people.claims": "Expense claims",
    "product.monitoring": "Monitoring",
    "product.website": "Website",
    "spine.browser": "Browser",
    "strategy.review": "Weekly review",
    "strategy.demand": "Demand check",
    "strategy.scenarios": "Scenarios",
    "success.health": "Customer warnings",
    "success.renewals": "Renewals",
}


def title(agent: str) -> str:
    from projectx.spine.executives import role

    if agent == ASSISTANT:
        return "Your assistant"
    pack = PACKS.get(agent)
    return SHORT.get(agent, pack.title) if pack is not None else role(agent)


THEIRS = {"your": "their", "Your": "Their", "you": "them"}


SPOKEN = ("line", "step", "title", "note", "text", "agent_title")


def theirs(value: Any) -> Any:
    """The same words when one of our own people reads them about a client ("Looked at your day")."""
    if isinstance(value, str):
        return re.sub(r"\b(your|Your|you)\b", lambda m: THEIRS[m[0]], value)
    if isinstance(value, list):
        return [theirs(v) for v in value]
    if isinstance(value, dict):
        return {k: theirs(v) if isinstance(v, dict | list) or k in SPOKEN else v for k, v in value.items()}
    return value


def in_department(module: str) -> list[str]:
    """The agents of a department, in the order the registry has them."""
    keys = [p.key for p in PACKS.values() if p.module == module]
    return [ASSISTANT, *keys] if module == OWN else keys
