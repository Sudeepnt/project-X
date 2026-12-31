"""What went wrong, in the shape the SDK reads."""

from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi.responses import JSONResponse

from projectx.kernel.errors import AppError

_ADDRESS = re.compile(r"^/api/v1/b/[^/]+/sdk(/|$)")

# Our status -> the family of error the SDK knows.
_FAMILY = {
    401: "UNAUTHORIZED",
    402: "PERMISSION_DENIED",
    403: "PERMISSION_DENIED",
    404: "NOT_FOUND",
    405: "NOT_FOUND",
    409: "CONFLICT",
    429: "RATE_LIMIT",
    504: "TIMEOUT",
}


class SdkError(AppError):
    """A refusal with the name a program can act on, and what it was about."""

    status, code, title = 400, "ontology_request", "The request can't be answered"

    def __init__(self, name: str, detail: str, *, status: int = 400, **about: Any) -> None:
        super().__init__(detail)
        self.name = name
        self.status = status
        self.about = {k: str(v) for k, v in about.items() if v is not None}


def not_supported(what: str, **about: Any) -> SdkError:
    return SdkError("NotSupported", what, **about)


def unknown(what: str, name: str, **about: Any) -> SdkError:
    """The same words whether it doesn't exist or this person may not see it."""
    return SdkError(what, f"There is no {name} here that you can see.", status=404, **about)


def is_ours(path: str) -> bool:
    return _ADDRESS.match(path) is not None


def answer(
    status: int, name: str, detail: str, about: dict[str, str] | None = None, retry_after: int | None = None
) -> JSONResponse:
    family = _FAMILY.get(status, "INTERNAL" if status >= 500 else "INVALID_ARGUMENT")
    return JSONResponse(
        {
            "errorCode": family,
            "errorName": name,
            "errorDescription": detail,
            "errorInstanceId": str(uuid.uuid4()),
            "parameters": about or {},
        },
        status_code=status,
        headers={"Retry-After": str(retry_after)} if retry_after is not None else None,
    )


def of_app_error(exc: AppError) -> JSONResponse:
    if isinstance(exc, SdkError):
        return answer(exc.status, exc.name, exc.detail, exc.about)
    name = "".join(part.capitalize() for part in exc.code.split("_"))
    return answer(exc.status, name, exc.detail, retry_after=exc.extra.get("retry_after"))
