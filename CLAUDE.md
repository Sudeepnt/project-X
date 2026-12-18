# Project X: instructions for any agent working in this repo

**Read `docs/HANDOFF.md` first**: the owner's rules, the source the build follows, where the work stands and the
next steps, in order. Then the top of the status log in `docs/PLAN.md`. Production-grade quality is the bar.

## Loop for each run
1. `git pull`, read `docs/HANDOFF.md` and the top of the status log in `docs/PLAN.md`.
2. Take the first unfinished item under "Next, in order" in `docs/HANDOFF.md`.
3. Build it end to end with tests. **Backend only**: never build, suggest or list UI or screens; the owner builds the
   UI elsewhere. Don't stop to ask mid-task: take the sensible default and write it down in the handoff.
4. Run the checks below (`infra/scripts/check-backend.sh`). Fix failures. Never commit red.
5. Update the `docs/PLAN.md` status log (newest first) and `docs/HANDOFF.md`, commit, push to `main`. One focused
   commit per item. In a cloud session, if a push to `main` is refused, push the session branch and open a pull
   request to `main`.

## Checks
- Backend: `infra/scripts/check-backend.sh` (ruff check, ruff format --check, mypy, pytest, as CI runs them).
  Needs Postgres 18 + pgvector and the non-superuser role: in a cloud session `infra/scripts/cloud-start.sh` (the
  SessionStart hook in `.claude/settings.json`) sets it up; locally see `infra/scripts/dev-db.sh`; CI see
  `.github/workflows/ci.yml`. If Postgres is unavailable, still run ruff + mypy and rely on CI for tests
  (`gh run list`).
- Web (`web/`): only if the owner asks for web work: `pnpm install && pnpm run check && pnpm run build`.

## Hard rules
- Tenant tables get RLS (migration + `db/rls.py`); no PII in ledger events; registered event types only.
- Money-moving or public actions go through the policy engine and decisions (never act directly).
- No secrets in the repo. Dev API port is 8010. Don't touch other projects on the machine.
- Don't recreate existing games or products; names/brands are placeholders ("Project X").

## The nine design laws (blueprint section 2): they govern the released product, not the build
They decide how the software behaves for customers after release and how we run it then. During building they are
not gates: don't skip, trim or block a feature, setting or experiment because of them. Keep in mind for later:
1. Work backwards from the founder: `docs/LAUNCH.md` is the draft launch page; finalise it at release.
2. One-way doors: in the product, money out, contracts, filings, firing and public statements always stop for a
   human (`ActionType` validation, `public_statement` cap in `spine/policy/engine.py`, `tests/test_design_laws.py`).
   This is product behaviour, so it stays.
3. Steer by inputs: the cockpit shows revenue, profit, churn and their inputs (`spine/brain/steer.py`).
4. Your cost is the moat / 9. First principles on cost: AI cost tracked per closed loop, under 20% of plan price.
5-8. One cockpit; few settings; the founder's morning first; delete before automating: release-time product
   reviews, not build rules.
Also: every need has a free default way (`spine/ways.py`); paid ways only after the founder confirms the cost.
