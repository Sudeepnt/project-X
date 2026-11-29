"""Which task is running right now, so limits can follow it across every step without passing ids around.

The job worker sets it for each job; the model gateway counts every call made under it (blueprint section 7: a
step limit and a money limit on every task; when either is hit, stop and ask).
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar

current_task: ContextVar[uuid.UUID | None] = ContextVar("current_task", default=None)
