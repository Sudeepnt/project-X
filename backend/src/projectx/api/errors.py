"""Every error leaves the API as RFC 9457 problem+json, with a stable machine-readable code."""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from projectx.kernel.errors import AppError, RateLimited
from projectx.spine.look import dead_link, message_page
from projectx.spine.ontology import errors as sdk

log = structlog.get_logger("api")

PROBLEM_JSON = "application/problem+json"


def problem(status: int, code: str, title: str, detail: str | None = None, **extra: Any) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://projectx.dev/problems/{code}",
        "title": title,
        "status": status,
        "code": code,
    }
    if detail:
        body["detail"] = detail
    body.update({k: v for k, v in extra.items() if v is not None})
    headers = {}
    if "retry_after" in extra and extra["retry_after"] is not None:
        headers["Retry-After"] = str(extra["retry_after"])
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def _page(request: Request, status: int, retry_after: int | None = None) -> Response | None:
    """The same answer as a page, for a person who opened a public address in a browser. None for the API and for
    anything that didn't ask for a page."""
    if request.url.path.startswith("/api/") or "text/html" not in request.headers.get("accept", ""):
        return None
    if status in (404, 410):
        return dead_link(request, status_code=status)
    if status == 429:
        headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
        return message_page(
            request,
            title="Too many tries",
            body="Please wait a minute, then try again.",
            status_code=429,
            headers=headers,
        )
    if status >= 500:
        return message_page(
            request, title="Something went wrong on our side", body="Please try again in a minute.", status_code=status
        )
    return None


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> Response:
        if exc.status >= 500:
            log.error("app_error", code=exc.code, detail=exc.detail, path=request.url.path)
        if sdk.is_ours(request.url.path):
            return sdk.of_app_error(exc)
        extra = dict(exc.extra)
        if isinstance(exc, RateLimited):
            extra["retry_after"] = exc.retry_after
        return _page(request, exc.status, extra.get("retry_after")) or problem(
            exc.status, exc.code, exc.title, exc.detail, **extra
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in err.get("loc", ())[1:]) or None, "message": err.get("msg", "invalid")}
            for err in exc.errors()
        ]
        first = errors[0]["message"] if errors else None
        if sdk.is_ours(request.url.path):
            return sdk.answer(400, "InvalidRequest", str(first or "The request can't be read"))
        return problem(422, "validation_failed", "Validation failed", first, errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> Response:
        code = {404: "not_found", 405: "method_not_allowed", 401: "unauthorized", 403: "forbidden"}.get(
            exc.status_code, "http_error"
        )
        title = str(exc.detail) if exc.detail else code.replace("_", " ").capitalize()
        if sdk.is_ours(request.url.path):
            return sdk.answer(exc.status_code, "NotSupported" if exc.status_code in (404, 405) else code, title)
        return _page(request, exc.status_code) or problem(exc.status_code, code, title)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> Response:
        log.exception("unhandled_error", path=request.url.path)
        if sdk.is_ours(request.url.path):
            return sdk.answer(500, "Internal", "Something went wrong on our side. The error was logged.")
        return _page(request, 500) or problem(
            500, "internal_error", "Something went wrong on our side", "The error was logged. Please try again."
        )
