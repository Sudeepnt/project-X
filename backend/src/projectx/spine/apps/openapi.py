"""Any tool with an API description (OpenAPI 3 or Swagger 2) becomes actions the AI can use.

The description is read once: each operation becomes a tool with a name, a summary and the parameters it takes.
GET and HEAD are reads; anything else changes something in the tool, so it becomes a decision card. Calls go only to
the API's own address, with the business's key or token added by the platform (the AI never sees it).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, urljoin

import httpx

from projectx.kernel.errors import ValidationFailed

MAX_OPERATIONS = 400
READ_METHODS = ("get", "head")
METHODS = ("get", "post", "put", "patch", "delete", "head")


def _name(method: str, path: str, op: dict[str, Any]) -> str:
    raw = op.get("operationId") or f"{method}_{path}"
    return re.sub(r"[^a-zA-Z0-9_]+", "_", str(raw)).strip("_")[:80] or f"{method}_op"


def operations(spec: dict[str, Any], *, only_tags: set[str] | None = None) -> list[dict[str, Any]]:
    if not isinstance(spec.get("paths"), dict):
        raise ValidationFailed("That isn't an OpenAPI or Swagger description (no paths)")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for path, item in spec["paths"].items():
        if not isinstance(item, dict):
            continue
        shared = item.get("parameters", [])
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict) or op.get("deprecated"):
                continue
            if only_tags and not (set(op.get("tags", [])) & only_tags):
                continue
            name = _name(method, path, op)
            while name in seen:
                name += "_"
            seen.add(name)
            params = [p for p in [*shared, *op.get("parameters", [])] if isinstance(p, dict) and "name" in p]
            has_body = "requestBody" in op or any(p.get("in") == "body" for p in params)
            out.append(
                {
                    "name": name,
                    "method": method.upper(),
                    "path": path,
                    "description": str(op.get("summary") or op.get("description") or "")[:500],
                    "read_only": method in READ_METHODS,
                    "params": [
                        {"name": p["name"], "in": p.get("in", "query"), "required": bool(p.get("required"))}
                        for p in params
                        if p.get("in") in ("path", "query", "header")
                    ],
                    "body": has_body,
                }
            )
            if len(out) >= MAX_OPERATIONS:
                return out
    return out


def base_url(spec: dict[str, Any], spec_url: str | None = None) -> str | None:
    servers = spec.get("servers") or []
    if servers and isinstance(servers[0], dict) and servers[0].get("url"):
        url = str(servers[0]["url"])
        return urljoin(spec_url, url) if spec_url and not url.startswith("http") else url
    if spec.get("host"):  # Swagger 2
        scheme = (spec.get("schemes") or ["https"])[0]
        return f"{scheme}://{spec['host']}{spec.get('basePath', '')}"
    return None


def build_request(op: dict[str, Any], base: str, arguments: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    """Method, URL and httpx keyword arguments for one call. Unknown arguments are refused, not guessed."""
    known = {p["name"] for p in op["params"]} | ({"body"} if op["body"] else set())
    unknown = set(arguments) - known
    if unknown:
        raise ValidationFailed(f"{op['name']} doesn't take: {', '.join(sorted(unknown))}")
    path = op["path"]
    query: dict[str, Any] = {}
    headers: dict[str, str] = {}
    for p in op["params"]:
        value = arguments.get(p["name"])
        if value is None:
            if p["required"]:
                raise ValidationFailed(f"{op['name']} needs {p['name']}")
            continue
        if p["in"] == "path":
            path = path.replace("{" + p["name"] + "}", quote(str(value), safe=""))
        elif p["in"] == "query":
            query[p["name"]] = value
        elif p["name"].lower() not in ("authorization", "cookie", "host"):
            headers[p["name"]] = str(value)
    if "{" in path:
        raise ValidationFailed(f"{op['name']} is missing a value in its address")
    kwargs: dict[str, Any] = {"params": query, "headers": headers}
    if op["body"] and arguments.get("body") is not None:
        kwargs["json"] = arguments["body"]
    return op["method"], base.rstrip("/") + path, kwargs


def auth_headers(
    auth: dict[str, Any], secrets: dict[str, Any]
) -> tuple[dict[str, str], dict[str, str], httpx.BasicAuth | None]:
    """Headers, query parameters and basic auth for the business's key: bearer, a named header, a query
    parameter, or basic."""
    kind = auth.get("kind", "bearer")
    key = str(secrets.get("api_key") or secrets.get("access_token") or "")
    if kind == "bearer":
        return {"Authorization": f"Bearer {key}"}, {}, None
    if kind == "header":
        return {str(auth.get("name") or "X-API-Key"): key}, {}, None
    if kind == "query":
        return {}, {str(auth.get("name") or "api_key"): key}, None
    if kind == "basic":
        return {}, {}, httpx.BasicAuth(str(secrets.get("username") or key), str(secrets.get("password") or ""))
    return {}, {}, None
