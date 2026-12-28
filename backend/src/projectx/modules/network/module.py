"""Registers the Network department with the spine."""

from __future__ import annotations

from projectx.modules.network import a2a, referrals, service, village  # noqa: F401 - a2a registers its actions
from projectx.modules.network.api import router
from projectx.modules.network.at_work import at_work
from projectx.modules.network.village_api import router as village_router
from projectx.modules.network.village_api import staff_router as village_staff_router
from projectx.spine.modules import Module, register_module

assert village.SIGN  # registers the village's action, events and delivery schedule

MODULE = register_module(
    Module(
        key="network",
        title="Network",
        description="Partners, handshakes with other businesses' assistants, and the village where agents find deals.",
        at_work=at_work,
        routers=[router, village_router],
        public_routers=[village_staff_router],
        daily_cycle=service.daily,
    )
)
