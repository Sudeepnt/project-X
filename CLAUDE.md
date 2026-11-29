# Project X: instructions for any agent working in this repo

Read `docs/PLAN.md` first (milestones, status log, rules). Production-grade, Apple-level quality is the bar.

## Loop for each run
1. `git pull`, read the top of the status log and the unchecked milestones in `docs/PLAN.md`.
2. Pick the next unfinished item (order: M4 ads engine, billing (Dodo), Discord bot, asset library, WhatsApp,
   cross-business benchmarks; then M5 Docker images, compose, deploy docs, architecture docs).
3. Build it end to end with tests (backend) and a screen (web) where it has UI.
4. Run the checks below. Fix failures. Never commit red.
5. Update `docs/PLAN.md` status log (newest first), commit, push to `main`. One focused commit per item.

## Checks
- Backend (`backend/`): `uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src && uv run pytest -q`
  Needs Postgres 18 + pgvector and the non-superuser role (see `infra/scripts/dev-db.sh`, `.github/workflows/ci.yml`).
  If Postgres is unavailable in your environment, still run ruff + mypy and rely on CI for tests; check CI results with `gh run list`.
- Web (`web/`): `pnpm install && pnpm run check && pnpm run build` (pnpm's release-age policy is on: don't add exceptions).

## Hard rules
- Tenant tables get RLS (migration + `db/rls.py`); no PII in ledger events; registered event types only.
- Money-moving or public actions go through the policy engine and decisions (never act directly).
- No secrets in the repo. Dev API port is 8010. Don't touch other projects on the machine.
- Don't recreate existing games or products; names/brands are placeholders ("Project X").

## The nine design laws (blueprint section 2): check every change against them
1. Work backwards from the founder: `docs/LAUNCH.md` is the promise. Build only what it promises; change it in the
   same commit when the product changes; never let it claim something unbuilt.
2. One-way doors: money out, contracts, filings, firing and public statements always stop for a human. Enforced in
   code (`ActionType` validation, `public_statement` cap in `spine/policy/engine.py`) and tested in
   `tests/test_design_laws.py`. Never weaken it; set `content_approved` only when a person approved the exact words.
3. Steer by inputs: the cockpit leads with revenue, profit, churn, then loops closed, cost per closed loop and the
   founder override rate (`spine/brain/steer.py`).
4. Your cost is the moat: log every model call; cost per closed loop is tracked; prefer code and rules, then open
   models, and the hard model last.
5. Own the whole experience: one cockpit, one login, one bill; never ask the founder to stitch tools together.
6. Say no to almost everything: every new setting must justify itself; prefer a good default over a setting.
7. Start with the experience: design the founder's morning (briefing, short approval list) first.
8. Delete before you automate: question each step, delete it if possible, simplify, then automate.
9. First principles on cost: know what a task must cost in raw compute; keep AI under 20% of the plan price.
Also: every need has a free default way (`spine/ways.py`); paid ways only after the founder confirms the cost.
