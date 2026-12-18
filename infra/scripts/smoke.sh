#!/bin/bash
# The live smoke run: the API (port 8010) and the worker against the `projectx` database (not the tests'), a local
# mail catcher on port 1025, and infra/smoke/run.py driving a new business through HTTP only: practice channels, brand
# book, cockpit, help, the whole cash loop with GST, the invoice PDF in the email, payment, balanced books.
# Usage: infra/scripts/smoke.sh   (PX_PG_PORT for another database port; ports 8010 and 1025 must be free)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$(mktemp -d)"
export PX_ENV=dev PX_BASE_URL=http://localhost:8010 PX_SMTP_HOST=127.0.0.1 PX_SMTP_PORT=1025
export PX_DATABASE_URL="postgresql+asyncpg://projectx:projectx@localhost:${PX_PG_PORT:-5433}/projectx"
export PX_BLOB_DIR="$WORK/blobs" SMOKE_MAIL="$WORK/mail"
cd "$ROOT/backend"
while read -r line; do export "${line%%=*}=${line#*=}"; done < <(uv run projectx generate-keys | grep '^PX_')
cleanup() { kill $(jobs -p) 2>/dev/null || true; wait 2>/dev/null || true; }
trap cleanup EXIT
uv run projectx migrate > "$WORK/migrate.log" 2>&1
python3 "$ROOT/infra/smoke/catcher.py" "$SMOKE_MAIL" > "$WORK/catcher.log" 2>&1 &
uv run projectx api --port 8010 > "$WORK/api.log" 2>&1 &
uv run projectx worker > "$WORK/worker.log" 2>&1 &
up=""
for _ in $(seq 60); do curl -sf http://127.0.0.1:8010/healthz > /dev/null && up=1 && break; sleep 1; done
[ -n "$up" ] || { tail -20 "$WORK/api.log"; echo "The API didn't start. Logs: $WORK"; exit 1; }
if uv run python "$ROOT/infra/smoke/run.py"; then rm -rf "$WORK"; else echo "Logs and caught mail: $WORK"; exit 1; fi
