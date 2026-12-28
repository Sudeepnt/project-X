#!/usr/bin/env bash
# The whole of Project X on this computer, at one address, filled with practice businesses to look around in.
#
#   infra/scripts/look.sh          start it (or bring it up to date), print the address and the sign-ins
#   infra/scripts/look.sh stop     stop it; what is in it stays
#   infra/scripts/look.sh reset    stop it and throw its practice data away
#
# It has its own database server, its own port and its own folder (.look, never committed), so it touches no other
# database on the computer. It does not read your .env: no real key is used, nothing is posted, sent or paid.
# Needs uv, Node 22+ and PostgreSQL 18 with pgvector. macOS: brew install postgresql@18 pgvector uv node pnpm
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"
HERE="$ROOT/.look"
PG_PORT="${LOOK_PG_PORT:-55433}"
MAIL_PORT="${LOOK_MAIL_PORT:-55025}"
if [ "$(uname)" = Darwin ]; then export LC_ALL=en_US.UTF-8; fi # PostgreSQL on a Mac does not start without it
say() { printf '%s\n' "$*"; }
fail() { say "$*" >&2; exit 1; }

find_postgres() {
  local d
  for d in "${PG_BIN:-}" /opt/homebrew/opt/postgresql@18/bin /usr/local/opt/postgresql@18/bin \
    /usr/lib/postgresql/18/bin $(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -rV); do
    if [ -n "$d" ] && [ -x "$d/initdb" ]; then PG="$d"; return 0; fi
  done
  return 1
}

# Stop only what this script started: the number must still belong to a program of ours.
stop_one() { # stop_one name "words in its command line"
  local file="$HERE/$1.pid" pid
  [ -f "$file" ] || return 0
  pid="$(cat "$file")"
  if ps -o command= -p "$pid" 2>/dev/null | grep -qF "$2"; then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 40); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
  fi
  rm -f "$file"
}

stop_app() {
  stop_one api "projectx api"
  stop_one worker "projectx worker"
  stop_one mail "catcher.py"
}

stop_all() {
  stop_app
  if [ -f "$HERE/pg/postmaster.pid" ] && find_postgres; then "$PG/pg_ctl" -D "$HERE/pg" -m fast -w stop > /dev/null || true; fi
}

case "${1:-start}" in
  start) ;;
  stop) stop_all; say "Stopped. Start it again with: infra/scripts/look.sh"; exit 0 ;;
  reset) stop_all; rm -rf "$HERE"; say "Stopped, and its practice data is gone."; exit 0 ;;
  *) fail "Use: infra/scripts/look.sh [start|stop|reset]" ;;
esac

# ------------------------------------------------------------------ what it needs
[ "$(id -u)" != 0 ] || fail "Run this as yourself, not as root: the database refuses to run as root."
BREW="macOS: brew install postgresql@18 pgvector uv node pnpm"
command -v uv > /dev/null || fail "uv is missing. $BREW"
command -v node > /dev/null || fail "Node is missing. $BREW"
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 22 ] || fail "Node 22 or newer is needed; this is $(node -v)."
find_postgres || fail "PostgreSQL 18 is missing. $BREW"
[ -f "$("$PG/pg_config" --sharedir)/extension/vector.control" ] || fail "pgvector is missing. $BREW"
PNPM=(pnpm)
command -v pnpm > /dev/null || PNPM=(npx --yes "pnpm@$(node -p "require('./web/package.json').packageManager.split('@')[1]")")
mkdir -p "$HERE/run"
chmod 700 "$HERE"

# ------------------------------------------------------------------ install and build
step() { # step "what it does" log-name command...
  local name="$1" log="$HERE/$2.log"
  shift 2
  [ -z "$name" ] || say "$name"
  "$@" > "$log" 2>&1 || { tail -25 "$log" >&2; fail "That did not work. All of it is in $log"; }
}
step "1 of 4  Installing what the server needs" install uv sync --frozen --project backend
web() { (cd web && "${PNPM[@]}" "$@"); } # from its own folder, so the pnpm version named there is the one used
step "2 of 4  Building the screens" web-install web install --frozen-lockfile
step "" web-build web run build

# ------------------------------------------------------------------ its own database
say "3 of 4  Starting its own database"
if [ ! -f "$HERE/pg/PG_VERSION" ]; then
  "$PG/initdb" -D "$HERE/pg" -U postgres --auth=trust -E UTF8 > "$HERE/initdb.log" 2>&1 || { cat "$HERE/initdb.log" >&2; exit 1; }
fi
"$PG/pg_ctl" -D "$HERE/pg" status > /dev/null 2>&1 \
  || "$PG/pg_ctl" -D "$HERE/pg" -l "$HERE/pg.log" -w \
    -o "-p $PG_PORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=''" start > /dev/null \
  || { tail -5 "$HERE/pg.log" >&2; fail "The database did not start. If port $PG_PORT is taken: LOOK_PG_PORT=55434 $0"; }
sql() { "$PG/psql" -X -q -v ON_ERROR_STOP=1 -h 127.0.0.1 -p "$PG_PORT" -U postgres "$@"; }
if [ "$(sql -d postgres -tAc "SELECT count(*) FROM pg_database WHERE datname = 'projectx'")" = 0 ]; then
  # The app signs in as a role that is not a superuser: superusers walk past the walls between businesses.
  sql -d postgres -c "CREATE ROLE projectx LOGIN PASSWORD 'projectx' NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS"
  sql -d postgres -c "CREATE DATABASE projectx OWNER projectx"
fi
sql -d projectx -c "SET client_min_messages = warning; CREATE EXTENSION IF NOT EXISTS citext;
  CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;"
if [ "$("$PG/pg_config" --version | grep -oE '[0-9]+' | head -1)" -lt 18 ]; then # uuidv7() is built into 18
  sql -d projectx <<'SQL'
CREATE OR REPLACE FUNCTION public.uuidv7() RETURNS uuid LANGUAGE sql VOLATILE AS $$
  SELECT encode(set_bit(set_bit(overlay(uuid_send(gen_random_uuid()) PLACING
    substring(int8send(floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint) FROM 3) FROM 1 FOR 6),
    52, 1), 53, 1), 'hex')::uuid
$$;
SQL
fi

# ------------------------------------------------------------------ the app
stop_app
PORT="${LOOK_PORT:-}"
if [ -z "$PORT" ]; then
  for p in 8010 8011 8012 8013 8014; do
    if ! (exec 3<> "/dev/tcp/127.0.0.1/$p") 2> /dev/null; then PORT="$p"; break; fi
  done
fi
[ -n "$PORT" ] || fail "Ports 8010 to 8014 are all taken. Pick one: LOOK_PORT=9000 $0"
URL="http://localhost:$PORT"
# Nothing from this computer's own settings or keys comes along, and the app runs in a folder with no .env near it.
for v in $(env | grep -oE '^PX_[A-Z0-9_]+' || true); do unset "$v"; done
export PX_ENV=dev PX_BASE_URL="$URL" PX_WEB_URL="$URL" PX_BLOB_DIR="$HERE/files"
export PX_SMTP_HOST=127.0.0.1 PX_SMTP_PORT="$MAIL_PORT"
export PX_DATABASE_URL="postgresql+asyncpg://projectx:projectx@127.0.0.1:$PG_PORT/projectx"
APP="$ROOT/backend/.venv/bin/projectx"
cd "$HERE/run"
step "4 of 4  Filling it with practice businesses and starting" migrate "$APP" migrate
# Every email it writes is caught here and saved in .look/mail; none leaves the computer.
nohup "$ROOT/backend/.venv/bin/python" "$ROOT/infra/smoke/catcher.py" "$HERE/mail" "$MAIL_PORT" > "$HERE/mail.log" 2>&1 &
echo $! > "$HERE/mail.pid"
SIGN_IN="$HERE/sign-in.txt"
if [ ! -f "$SIGN_IN" ]; then
  : > "$HERE/seed.log"
  "$APP" seed-demo >> "$HERE/seed.log" 2>&1 || { tail -15 "$HERE/seed.log" >&2; fail "The practice company could not be made."; }
  "$APP" seed-village >> "$HERE/seed.log" 2>&1 || { tail -15 "$HERE/seed.log" >&2; fail "The village could not be filled. Try: $0 reset"; }
  pass() { grep -F "$1" -A1 "$HERE/seed.log" | grep -oE 'password: +[^ ]+' | head -1 | awk '{print $2}'; }
  umask 077
  {
    printf '  %-44s %-26s %s\n' "A client, with posts and campaigns" demo@example.com "$(pass demo@example.com)"
    printf '  %-44s %-26s %s\n' "A client, in the village" founder@village.example "$(pass founder@village.example)"
    printf '  %-44s %-26s %s\n' "Our employee (goes to the desk)" operator@village.example "$(pass operator@village.example)"
    printf '  %-44s %-26s %s\n' "Our staff (the whole desk)" staff@village.example "$(pass staff@village.example)"
  } > "$SIGN_IN"
fi
# Practice clients that came later, so a copy that is already filled gets them too.
if ! grep -qF data@village.example "$SIGN_IN"; then
  "$APP" seed-data-client > "$HERE/seed-data.log" 2>&1 || { tail -15 "$HERE/seed-data.log" >&2; fail "The client who sells data could not be made."; }
  if grep -qF 'password:' "$HERE/seed-data.log"; then
    printf '  %-44s %-26s %s\n' "A client who sells data (see World outside)" data@village.example \
      "$(grep -oE 'password: +[^ ]+' "$HERE/seed-data.log" | head -1 | awk '{print $2}')" >> "$SIGN_IN"
  fi
fi
# Questions from practice customers, and from clients to us. Adds nothing when they are there.
"$APP" seed-support > "$HERE/seed-support.log" 2>&1 || { tail -15 "$HERE/seed-support.log" >&2; fail "The practice questions could not be made."; }
nohup "$APP" api --port "$PORT" > "$HERE/api.log" 2>&1 &
echo $! > "$HERE/api.pid"
nohup "$APP" worker > "$HERE/worker.log" 2>&1 &
echo $! > "$HERE/worker.pid"
for _ in $(seq 60); do
  curl -sf "$URL/healthz" > /dev/null 2>&1 && break
  sleep 0.5
done
curl -sf "$URL/healthz" > /dev/null || { tail -20 "$HERE/api.log" >&2; fail "It did not come up. All of it is in $HERE/api.log"; }

say ""
say "Project X is running:  $URL"
say ""
say "  who                                          email                      password"
cat "$SIGN_IN"
say ""
say "It is all practice: no real key is used, nothing is posted, sent or paid. It does read public news and figures."
say "The emails it writes are kept in .look/mail."
say "Stop it: infra/scripts/look.sh stop     Start over: infra/scripts/look.sh reset"
if [ -t 1 ] && [ -z "${LOOK_NO_OPEN:-}" ]; then { command -v open > /dev/null && open "$URL"; } || { command -v xdg-open > /dev/null && xdg-open "$URL"; } || true; fi
