"""Reading what an outside service answered: its JSON, or its own words for what went wrong."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from projectx.kernel.errors import ExternalServiceError


def answer(title: str, res: httpx.Response, problem: Callable[[dict[str, Any]], str | None]) -> dict[str, Any]:
    try:
        body = res.json() if res.content else {}
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {"items": body}
    if res.status_code >= 400:
        raise ExternalServiceError(
            f"{title}: {problem(body) or f'answered {res.status_code}'}", extra={"status": res.status_code}
        )
    return body
