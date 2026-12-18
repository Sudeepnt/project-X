#!/bin/bash
# Runs when a Claude Code session starts (.claude/settings.json) and does something only in a cloud session
# (CLAUDE_CODE_REMOTE=true), or with --force: installs uv and the backend's packages, then starts a PostgreSQL 18 with
# pgvector on port 5433 (PX_PG_PORT to use another) holding the non-superuser role `projectx` and the databases
# projectx and projectx_test. It never stops the session from starting: it always ends with exit 0 and says what did
# not work.
[ "$CLAUDE_CODE_REMOTE" = "true" ] || [ "$1" = "--force" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 0
ROOT="$PWD"
say() { echo "[project-x] $*"; }
LOGS=/tmp/projectx-start
mkdir -p "$LOGS"
PORT="${PX_PG_PORT:-5433}"
keep() { [ -n "$CLAUDE_ENV_FILE" ] && echo "$1" >> "$CLAUDE_ENV_FILE"; eval "$1"; }
export DEBIAN_FRONTEND=noninteractive

# ---------------------------------------------------------------- Python: uv and the backend's packages
if ! command -v uv >/dev/null 2>&1; then
  pip install -q uv > "$LOGS/uv.log" 2>&1 || pip3 install -q --user uv >> "$LOGS/uv.log" 2>&1 \
    || (curl -LsSf https://astral.sh/uv/install.sh | sh) >> "$LOGS/uv.log" 2>&1
  for d in "$HOME/.local/bin" "$HOME/.cargo/bin"; do
    [ -x "$d/uv" ] && keep "export PATH=\"$d:\$PATH\""
  done
fi
if command -v uv >/dev/null 2>&1; then
  if (cd backend && uv sync --frozen) > "$LOGS/uv-sync.log" 2>&1; then say "Backend packages installed (uv $(uv --version | cut -d' ' -f2))"
  else say "uv sync failed, see $LOGS/uv-sync.log"; fi
else
  say "uv could not be installed, see $LOGS/uv.log"
fi

# ---------------------------------------------------------------- PostgreSQL 18 + pgvector
# The migrations use uuidv7(), which is built into PostgreSQL 18. Try 18 first, from the PostgreSQL apt repository.
PGBIN=""
STANDIN=""
[ -x /usr/lib/postgresql/18/bin/initdb ] && PGBIN=/usr/lib/postgresql/18/bin
if [ -z "$PGBIN" ] && command -v apt-get >/dev/null 2>&1; then
  {
    apt-get update
    apt-get install -y postgresql-common ca-certificates curl gnupg
    /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y
    apt-get install -y postgresql-18 postgresql-18-pgvector
  } > "$LOGS/apt.log" 2>&1
  [ -x /usr/lib/postgresql/18/bin/initdb ] && PGBIN=/usr/lib/postgresql/18/bin
fi
if [ -n "$PGBIN" ] && [ ! -f "$PGBIN/../share/extension/vector.control" ] \
  && [ ! -f /usr/share/postgresql/18/extension/vector.control ]; then
  apt-get install -y postgresql-18-pgvector >> "$LOGS/apt.log" 2>&1
fi
if [ -z "$PGBIN" ]; then
  # Fallback: the newest Postgres there is, its pgvector, and a stand-in uuidv7() (CI still runs the real 18).
  newest="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)"
  if [ -z "$newest" ] && command -v apt-get >/dev/null 2>&1; then
    apt-get install -y postgresql >> "$LOGS/apt.log" 2>&1
    newest="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)"
  fi
  if [ -n "$newest" ]; then
    PGBIN="$newest"
    ver="$(basename "$(dirname "$newest")")"
    apt-get install -y "postgresql-$ver-pgvector" >> "$LOGS/apt.log" 2>&1
    STANDIN="$ver"
  fi
fi

if [ -z "$PGBIN" ]; then
  say "No PostgreSQL could be installed (see $LOGS/apt.log). Run ruff + mypy and rely on CI for the tests."
else
  # Postgres will not run as root (cloud machines usually are): then it runs as the "postgres" user.
  if [ "$(id -u)" = 0 ]; then
    DIR=/var/lib/postgresql/projectx
    as_pg() { runuser -u postgres -- "$@"; }
  else
    DIR="$ROOT/.pgdata"
    as_pg() { "$@"; }
  fi
  # pg_ctl runs as that user and must be able to write its log in the root-owned log folder.
  touch "$LOGS/postgres.log"
  [ "$(id -u)" = 0 ] && chown postgres "$LOGS/postgres.log"
  if [ ! -f "$DIR/PG_VERSION" ]; then
    mkdir -p "$DIR"
    [ "$(id -u)" = 0 ] && chown postgres "$DIR"
    as_pg "$PGBIN/initdb" -D "$DIR" -U postgres --auth=trust -E UTF8 > "$LOGS/initdb.log" 2>&1
  fi
  as_pg "$PGBIN/pg_ctl" -D "$DIR" status > /dev/null 2>&1 \
    || as_pg "$PGBIN/pg_ctl" -D "$DIR" -o "-p $PORT -k /tmp" -l "$LOGS/postgres.log" -w start > /dev/null 2>&1
  PSQL="$PGBIN/psql -X -q -h /tmp -p $PORT -U postgres -v ON_ERROR_STOP=1"
  if $PSQL -d postgres -c "SELECT 1" > /dev/null 2>&1; then
    # The app connects as a NON-superuser role: superusers bypass row-level security.
    $PSQL -d postgres > "$LOGS/setup.log" 2>&1 <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'projectx') THEN
    CREATE ROLE projectx LOGIN PASSWORD 'projectx' NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS;
  END IF;
END $$;
SQL
    for db in projectx projectx_test; do
      $PSQL -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'" | grep -q 1 \
        || $PSQL -d postgres -c "CREATE DATABASE $db OWNER projectx" >> "$LOGS/setup.log" 2>&1
      $PSQL -d "$db" -c "CREATE EXTENSION IF NOT EXISTS citext; CREATE EXTENSION IF NOT EXISTS pgcrypto;
                         CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;" \
        >> "$LOGS/setup.log" 2>&1 || say "Extensions failed in $db (is pgvector installed?), see $LOGS/setup.log"
      if [ -n "$STANDIN" ]; then
        $PSQL -d "$db" >> "$LOGS/setup.log" 2>&1 <<'SQL'
CREATE OR REPLACE FUNCTION public.uuidv7() RETURNS uuid LANGUAGE sql VOLATILE AS $$
  SELECT encode(set_bit(set_bit(overlay(uuid_send(gen_random_uuid()) PLACING
    substring(int8send(floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint) FROM 3) FROM 1 FOR 6),
    52, 1), 53, 1), 'hex')::uuid
$$;
SQL
      fi
    done
    keep "export PX_TEST_DATABASE_URL=postgresql+asyncpg://projectx:projectx@localhost:$PORT/projectx_test"
    if [ -n "$STANDIN" ]; then
      say "PostgreSQL $STANDIN on port $PORT with a stand-in uuidv7() (18 could not be installed, see $LOGS/apt.log)."
      say "Tests run here, but CI on GitHub (PostgreSQL 18) is the real check."
    else
      say "PostgreSQL 18 on port $PORT, databases projectx and projectx_test, PX_TEST_DATABASE_URL is set."
    fi
  else
    say "PostgreSQL did not start, see $LOGS/postgres.log and $LOGS/initdb.log"
  fi
fi

say "Read docs/HANDOFF.md before anything else. Checks: infra/scripts/check-backend.sh"
exit 0
