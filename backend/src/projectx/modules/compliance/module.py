"""Registers Tax and compliance with the spine."""

from __future__ import annotations

from projectx.modules.compliance import service
from projectx.modules.compliance.api import router
from projectx.modules.compliance.at_work import at_work
from projectx.spine.modules import Module, register_module

MODULE = register_module(
    Module(
        key="compliance",
        title="Tax and compliance",
        description="The compliance calendar, licences and registrations, year-end forms and audit support.",
        at_work=at_work,
        routers=[router],
        daily_cycle=service.daily,
        on_manual_task_done=service.filed,
        numbers=service.numbers,
    )
)
