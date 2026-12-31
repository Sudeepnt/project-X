#!/bin/bash
# Every backend check, in the order CI runs them; exits non-zero on the first that fails. Never commit red.
# Usage: infra/scripts/check-backend.sh [pytest args]   (needs PX_TEST_DATABASE_URL; the cloud start hook sets it)
set -euo pipefail
cd "$(dirname "$0")/../../backend"
export PX_TEST_DATABASE_URL="${PX_TEST_DATABASE_URL:-postgresql+asyncpg://projectx:projectx@localhost:5433/projectx_test}"
unset PX_DATABASE_URL || true
uv run ruff check src tests migrations
uv run ruff format --check src tests migrations
uv run mypy src
# The Ontology SDK is tried for real where Node is there; without it that one test is skipped (CI never skips it).
if command -v npm >/dev/null && [ ! -d tests/sdk/node_modules ]; then npm ci --no-audit --no-fund --prefix tests/sdk; fi
uv run pytest -q "$@" < /dev/null
