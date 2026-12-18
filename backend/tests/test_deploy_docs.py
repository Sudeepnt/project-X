"""Every sign-in callback and webhook the server answers is in docs/DEPLOY.md, so whoever installs it registers it."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

DEPLOY = Path(__file__).resolve().parents[2] / "docs" / "DEPLOY.md"


def _paths(routes: list[Any], prefix: str = "") -> set[str]:
    """Route paths, looking inside routers that are included lazily."""
    found: set[str] = set()
    for r in routes:
        if hasattr(r, "original_router"):
            found |= _paths(r.original_router.routes, prefix + r.include_context.prefix)
        elif getattr(r, "path", None):
            found.add(prefix + r.path)
    return found


def test_every_callback_and_webhook_is_in_the_deploy_guide(app: Any) -> None:
    documented = re.findall(r"\{BASE\}(/[^\s`|;,)]+)", DEPLOY.read_text())
    paths = _paths(app.routes)
    public = {p for p in paths if p.startswith("/webhooks/") or (p.startswith("/oauth/") and p.endswith("/callback"))}
    assert len(public) >= 15
    missing = []
    for path in sorted(public):
        pattern = re.compile("^" + re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(path)) + "$")
        if not any(pattern.match(d) for d in documented):
            missing.append(path)
    assert not missing, f"add these to docs/DEPLOY.md: {missing}"
