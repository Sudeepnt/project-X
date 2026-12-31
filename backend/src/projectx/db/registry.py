"""Imports every model module so `Base.metadata` is complete (Alembic, tests, RLS checks)."""

from __future__ import annotations

import importlib

from projectx.db.base import Base

MODEL_MODULES = (
    "projectx.spine.identity.models",
    "projectx.spine.tenancy.models",
    "projectx.spine.routing.models",
    "projectx.spine.ledger.models",
    "projectx.spine.jobs.models",
    "projectx.spine.policy.models",
    "projectx.spine.decisions.models",
    "projectx.spine.activation.models",
    "projectx.spine.vault.models",
    "projectx.spine.gateway.models",
    "projectx.spine.notifications.models",
    "projectx.spine.mailbox.models",
    "projectx.spine.mailbox.platform_bounces",
    "projectx.spine.memory.models",
    "projectx.spine.twin.models",
    "projectx.spine.billing.models",
    "projectx.spine.calendar.models",
    "projectx.spine.assistant.models",
    "projectx.spine.context.models",
    "projectx.spine.bus",
    "projectx.spine.integrations.models",
    "projectx.spine.apps.models",
    "projectx.spine.brain.models",
    "projectx.spine.desk.models",
    "projectx.spine.bench.models",
    "projectx.spine.browser.models",
    "projectx.spine.dashboard",
    "projectx.spine.incidents",
    "projectx.spine.batch",
    "projectx.spine.playbooks",
    "projectx.spine.sops",
    "projectx.spine.support.models",
    "projectx.spine.toolbox.models",
    "projectx.spine.map.models",
    "projectx.spine.ontology.models",
    "projectx.spine.history_import",
    "projectx.spine.billing.pricing_test",
    "projectx.spine.marketplace.service",
    "projectx.spine.brain.review",
    "projectx.spine.stages",
    "projectx.spine.gateway.own_models",
    "projectx.spine.mandates",
    "projectx.modules.network.a2a",
    "projectx.modules.finance.bank",
    "projectx.modules.finance.books_sync",
    "projectx.modules.finance.collect",
    "projectx.modules.compliance.service",
    "projectx.modules.people.hr",
    "projectx.modules.finance.selling",
    "projectx.modules.finance.planning",
    "projectx.modules.ops.success",
    "projectx.modules.ops.delivery",
    "projectx.modules.product.reliability",
    "projectx.modules.legal.drafting",
    "projectx.modules.legal.admin",
    "projectx.modules.gtm.reputation",
    "projectx.modules.gtm.media",
    "projectx.modules.gtm.sales",
    "projectx.modules.strategy.steering",
    "projectx.modules.network.referrals",
)


DEPARTMENT_MODELS = (
    "projectx.modules.finance.models",
    "projectx.modules.finance.payments",
    "projectx.modules.ops.models",
    "projectx.modules.people.models",
    "projectx.modules.legal.models",
    "projectx.modules.product.models",
    "projectx.modules.strategy.models",
    "projectx.modules.people.hiring",
    "projectx.spine.founder_channels",
    "projectx.spine.executives",
    "projectx.spine.open_questions",
    "projectx.spine.world.models",
    "projectx.modules.network.models",
    "projectx.modules.network.village_models",
)


def load_all_models() -> None:
    for name in MODEL_MODULES:
        importlib.import_module(name)
    for name in DEPARTMENT_MODELS:
        importlib.import_module(name)
    try:
        importlib.import_module("projectx.modules.gtm.models")
    except ModuleNotFoundError as exc:
        if exc.name != "projectx.modules.gtm.models":
            raise


load_all_models()
metadata = Base.metadata
