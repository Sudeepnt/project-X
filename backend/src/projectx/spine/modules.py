"""How a department module plugs into the spine.

A module is one object that tells the spine about its API routes, the defaults it seeds for a
new business, its part of the daily cycle, and what it contributes to the founder's cockpit.
Action types, ledger events and job handlers register themselves when the module is imported.
GTM is the first module; finance, legal, people and the rest plug in the same way.
"""

from __future__ import annotations

import importlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal

import structlog
from fastapi import APIRouter
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from projectx.services import Services
    from projectx.spine.decisions.models import Decision
    from projectx.spine.tenancy.models import Business

log = structlog.get_logger("modules")

MODULE_PACKAGES = (
    "projectx.modules.gtm",
    "projectx.modules.finance",
    "projectx.modules.ops",
    "projectx.modules.people",
    "projectx.modules.legal",
    "projectx.modules.product",
    "projectx.modules.strategy",
    "projectx.modules.network",
    "projectx.modules.compliance",
)


@dataclass
class BriefingItem:
    kind: str  # e.g. "goal_pace", "published", "alert"
    title: str
    body: str = ""
    level: str = "info"  # info | success | warning | critical
    link: str | None = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkItem:
    """One piece of work a department has going on or has planned, for the live view (`spine.floor`).

    Say only what a record says: a piece of work that is waiting is waiting, and `done`/`of` are filled in only where
    the steps can be counted."""

    key: str  # "<kind>:<id>": the same while the work moves on, so a screen can show it moving
    agent: str  # the pack whose work it is, or the department's own key when its head does it
    title: str  # as the business knows it; may name a customer, so only the business itself reads it
    plain: str  # the same without any name: what our own people read
    step: str = ""  # what is happening to it now, in a few words
    column: Literal["next", "working", "needs_you"] = "working"
    at: datetime | date | None = None
    when: Literal["since", "due", "starts"] = "since"  # what `at` is
    done: int | None = None
    of: int | None = None
    person_id: uuid.UUID | None = None  # the member of the business who has it in hand
    late: bool = False
    private_step: bool = False  # the step's words quote the record itself (a clause, a plan): the business's only
    waits: bool = False  # the next step is someone else's, outside: a customer, a supplier, a date


@dataclass
class Module:
    key: str
    title: str
    description: str = ""
    routers: list[APIRouter] = field(default_factory=list)  # under /api/v1/b/{business_id}
    public_routers: list[APIRouter] = field(default_factory=list)  # links, pages, webhooks
    on_business_created: Callable[[AsyncSession, Business], Awaitable[None]] | None = None
    daily_cycle: Callable[[Services, uuid.UUID], Awaitable[None]] | None = None
    weekly_cycle: Callable[[Services, uuid.UUID], Awaitable[None]] | None = None
    on_manual_task_done: Callable[[Services, uuid.UUID, Decision], Awaitable[None]] | None = None
    briefing: Callable[[AsyncSession, uuid.UUID], Awaitable[list[BriefingItem]]] | None = None
    numbers: Callable[[AsyncSession, uuid.UUID], Awaitable[dict[str, Any]]] | None = None
    # What is going on and what comes next, from the department's own records. The last argument: whether the reader may
    # see what only the owner and admins do (pay, candidates, reviews).
    at_work: Callable[[AsyncSession, uuid.UUID, datetime, bool], Awaitable[list[WorkItem]]] | None = None
    # Live counts of things a plan limits ("contacts", "platforms", …), for quotas and the usage page.
    usage_counts: Callable[[AsyncSession, uuid.UUID], Awaitable[dict[str, int]]] | None = None


_MODULES: dict[str, Module] = {}
_loaded = False


def register_module(module: Module) -> Module:
    _MODULES[module.key] = module
    return module


def load_modules() -> list[Module]:
    """Import every module package once. Importing registers actions, events, jobs and routes."""
    global _loaded
    if not _loaded:
        import projectx.spine.activation.service  # the activation contract: shadow mode ends, work is handed on
        import projectx.spine.apps.actions  # writing to connected apps: the action and its executor, for the worker
        import projectx.spine.assistant.service
        import projectx.spine.batch  # the overnight batch queue
        import projectx.spine.bench.service  # human help: founder, team, Project X operators; the wallet
        import projectx.spine.billing.share  # the success share on payments through the platform
        import projectx.spine.brain.api  # change-detector schedule
        import projectx.spine.brain.forecasts  # forecast checks
        import projectx.spine.browser.service  # browser agent actions and executors
        import projectx.spine.calendar.service
        import projectx.spine.calendar.sync
        import projectx.spine.context.proactive
        import projectx.spine.context.store
        import projectx.spine.coordinator  # ties and deadlocks between departments
        import projectx.spine.decisions.jobs
        import projectx.spine.desk.service
        import projectx.spine.events
        import projectx.spine.founder_channels  # approvals by WhatsApp and push
        import projectx.spine.gateway.own_models  # checking our own small models
        import projectx.spine.history_import  # onboarding import of history
        import projectx.spine.integrations.paypal
        import projectx.spine.integrations.stripe
        import projectx.spine.integrations.tools
        import projectx.spine.lifecycle
        import projectx.spine.mailbox.platform_bounces  # delivery reports for mail sent from the platform address
        import projectx.spine.mailbox.service
        import projectx.spine.mandates  # signed mandates (events)
        import projectx.spine.map.acts  # own actions and publishing the map (actions, events)
        import projectx.spine.marketplace.service  # partner packs: runtime, charges, signals
        import projectx.spine.ontology.asks  # what a program may ask for (events)
        import projectx.spine.ontology.keys  # keys for programs (events)
        import projectx.spine.platform_health  # our own engine: heartbeat, checks, mail to our staff
        import projectx.spine.playbooks  # weekly playbook update for every pack
        import projectx.spine.sops  # how the work is done: steps per pack (events)
        import projectx.spine.toolbox.service  # the built-in tools: the job that runs the heavy ones
        import projectx.spine.tracing
        import projectx.spine.world.figures  # what happens outside: the schedule, the sources, public figures  # noqa: F401

        for package in MODULE_PACKAGES:
            importlib.import_module(f"{package}.module")
        _loaded = True
    return list(_MODULES.values())


def modules() -> list[Module]:
    return list(_MODULES.values())


async def run_manual_task_hooks(services: Services, business_id: uuid.UUID, decision_id: uuid.UUID) -> None:
    from projectx.spine.decisions.models import Decision

    async with services.db.tenant(business_id) as session:
        decision = await session.get(Decision, decision_id)
    if decision is None:
        return
    for module in modules():
        if module.on_manual_task_done is not None:
            await module.on_manual_task_done(services, business_id, decision)
