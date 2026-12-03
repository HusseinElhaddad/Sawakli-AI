# Release and Demo Checklist

Run this checklist before any supervisor demo or release cut. It is maintained by System QA and was
introduced by [QA-00](QA-00-contract-validators-and-integration-harness.md). Every item has a
command, an expected result and an owner. Record each result as `PASS`, `FAIL` or
`NOT RUN — <reason>`; never mark an item from memory or from the GitHub web UI alone.

Commands assume a clone of the repository root, Node 24, Docker, and a Python 3.12 environment with
the backend installed (`pip install -e "apps/backend[dev]"`). Shell examples use bash; on Windows
PowerShell set variables with `$env:NAME = "value"` instead of `export`.

## 1. Preconditions

| # | Check | Command | Expected | Owner |
|---|---|---|---|---|
| 1.1 | Release commit identified | `git fetch origin && git rev-parse origin/main` | SHA recorded in the sign-off table | System QA |
| 1.2 | Working tree clean | `git status --porcelain` | No output | System QA |
| 1.3 | Open PRs reviewed | `gh pr list --state open` | Each open PR is either merged, or recorded as excluded from this release | Project lead |
| 1.4 | No real secrets in the tree | `git ls-files \| grep -E '(^\|/)\.env$'` | No output (only `.env.example` is tracked) | System QA |

## 2. CI on the exact commit

| # | Check | Command | Expected | Owner |
|---|---|---|---|---|
| 2.1 | All check runs green on the release SHA | `gh api repos/HusseinElhaddad/Sawakli-AI/commits/<sha>/check-runs --jq '.check_runs[] \| [.name, .conclusion] \| @tsv'` | `Contracts`, `Backend`, `Frontend`, `Integration` all `success`; `Documentation governance` `success` on the PR that produced the commit | System QA |
| 2.2 | No skipped real-database tests | Open the `Backend` job log, `Tests` step | The step prints `skipped tests: 0` (the job fails on any skip) and the pytest summary has no `skipped` count | System QA |

## 3. Contract checks

| # | Check | Command | Expected | Owner |
|---|---|---|---|---|
| 3.1 | All contract validators and negative tests | `node scripts/run-contracts.mjs` | `7/7 PASS` (five validators, the UI union-parser test added by UI-05, and the deliberate-mismatch suite); the negative suite reports every injected mismatch caught and `canonical.json` unchanged | System QA |
| 3.2 | Known deviations reviewed | Read `tests/contracts/known-deviations.json` | Every entry still has an owner and an open follow-up; any `breaking-mismatch` entry is either fixed or explicitly accepted for this demo by its owner | System QA + entry owners |

## 4. Integration harness

Uses the Compose `postgres-test` service (host port 5434, synthetic password from
`docker-compose.yml`). Never point these commands at the team's `postgres` service. As a hard guard, `fresh-db`
refuses (before connecting) any database whose name is not plain `a-z0-9_` ending in `_test`, and
`roundtrip` any name not ending in `_roundtrip`; both refuse URLs with query parameters and check
`SELECT current_database()` after connecting, before any migration.

| # | Check | Command | Expected | Owner |
|---|---|---|---|---|
| 4.1 | Start the test database | `docker compose up -d postgres-test` | Container `sawakli-test-postgres` healthy | System QA |
| 4.2 | Fresh, migrated test databases | `export DATABASE_URL=postgresql+psycopg://postgres:change-me@localhost:5434/sawakli_test TEST_DATABASE_URL=postgresql+psycopg://postgres:change-me@localhost:5434/sawakli_integration_test` then `python scripts/integration_harness.py fresh-db DATABASE_URL TEST_DATABASE_URL` | Two `PASS fresh-db` lines | System QA |
| 4.3 | Backend suite against real PostgreSQL | `(cd apps/backend && pytest -rs)` (returns to the repository root) | All passed, no `skipped` count in the summary line (QA-05 baseline, 3 Dec 2026: 631 passed on `main` `1e7b696`; 983 passed with the QA-05 suite) | System QA |
| 4.5 | QA-05 security, isolation and concurrency suite | `(cd apps/backend && pytest tests/qa05 -rA)` | All passed; the "QA-05 known findings" section lists exactly the `KNOWN FAIL F<n>` entries in `tests/qa05/known-findings.json` and no `UNCHECKED` line. Every listed finding is a known open defect: state it during the demo | System QA |
| 4.6 | QA-05 performance (indicative) | `QA05_PERF_DATABASE_URL=<…>_perf_test`, then `python scripts/integration_harness.py fresh-db QA05_PERF_DATABASE_URL` and `python scripts/qa05_measure.py --out <folder outside the repo>` | P1–P5 recorded against the thresholds in [QA-05](QA-05-security-isolation-reliability-performance.md) §14; a value over its threshold is reported as a finding, not a release blocker | System QA |
| 4.4 | Migration round-trip on a fresh server | `docker run -d --rm --name sawakli-roundtrip -e POSTGRES_PASSWORD=<synthetic> -e POSTGRES_DB=sawakli_roundtrip -p 5435:5432 postgres:18`, then `ROUNDTRIP_DATABASE_URL=postgresql+psycopg://postgres:<synthetic>@localhost:5435/sawakli_roundtrip python scripts/integration_harness.py roundtrip`, then `docker rm -f sawakli-roundtrip` | `PASS roundtrip: 24 tables at head, 0 after downgrade base, 24 after re-upgrade` (head `0015`, re-checked by QA-05 on 3 Dec 2026) | System QA |

## 5. Demo login (API level)

| # | Check | Command | Expected | Owner |
|---|---|---|---|---|
| 5.1 | Seed the demo login on the demo database (never on a non-demo deployment: the seed has no environment guard) | With `DATABASE_URL` pointing at the demo database and `SAWAKLI_DEMO_PASSWORD` set (no leading/trailing spaces): `(cd apps/backend && python -m tests.fixtures.seed)` (run twice) | First run `created/updated`, second run `already up to date` | System QA |
| 5.2 | Login and organization | `POST /api/auth/login` with `demo@nourfashion.example`, then `GET /api/auth/me` | `200`; organization `Nour Fashion Co.` (`550e8400-e29b-41d4-a716-446655440000`) | System QA |
| 5.3 | Org-scoped action on seeded data | `POST /api/analysis/refresh` with campaign `770e8400-e29b-41d4-a716-44665544000a` | `202` with a `PENDING` job; a campaign from another organization returns `422` | System QA |
| 5.4 | Demo password handling | Inspect the terminal and any shared logs | The password appears nowhere; it was typed only into the environment variable | Presenter |

## 6. Supervisor demo flow (QA-04 story)

Status as of `main` `1e7b696` (3 Dec 2026), updated by [QA-05](QA-05-security-isolation-reliability-performance.md).
"API" rows were exercised by automated tests on that commit; browser (UI) rows were **not**
re-verified by QA-05. Re-check each row against the current board before the demo.

| Step | Runnable today? | Evidence / owning task |
|---|---|---|
| Login (API) | Yes | Section 5; QA-05 auth tests |
| Login (browser) | Yes (UI not re-verified by QA-05) | PR #22 (UI-02/UI-03, Abdulrahman Ehab) merged 13 Nov 2026 with UI-04 (#31); browser login last verified on UI-04 (21 Oct 2026) |
| Data source / demo data | Yes (API, by tests) | `POST /api/connectors/setup` and CSV upload exercised by `test_connectors_api.py` and QA-05 `test_api_mutations.py`; seeded 90-day Nour dataset from migration 0009 |
| Dashboard | Yes (UI not re-verified by QA-05) | UI-04 (#31) merged; see [UI-04](../ui/UI-04-dashboard-kpis-and-campaign-table.md) §14. Campaign history and forecast views are UI-05, PR #43 (merged 3 Dec 2026, 22:18 UTC, after QA-05's checks; not verified by QA-05) |
| Analysis refresh queued and executed | Yes (API + Worker, by tests) | Section 5.3; WORK-04 (#41, El-Farouk Omar) runs the AI-06 pipeline; QA-05 drains real jobs with two Worker loops |
| Anomaly / forecast | Yes (API, by tests) | AI-06 (#35, Hussein Elhaddad); API-05 (#40, Ahmed Ibrahem) |
| Recommendation | Yes (API, by tests) | AI-04/AI-06 (Hussein Elhaddad); API-05 (#40, Ahmed Ibrahem) |
| Simulation | Yes (API, by tests) | AI-05 (#33, Hussein Elhaddad); `GET /api/recommendations/{id}/simulations` (API-05) |
| Human decision | Yes (API, by tests) | API-06 (#44, Ahmed Ibrahem); see QA-05 finding F3 on where decisions are audited |
| Export | Yes (API, by tests) | API-08 (#42, Ahmed Ibrahem) |
| End-to-end Worker → AI → Backend (QA-03) | Not delivered | QA-03 (El-Farouk Omar): no PR or branch on 3 Dec 2026 |

## 7. Known issues to state during the demo

- `forecasts.value` is optional in the AI output but `NOT NULL` in the database
  (`breaking-mismatch` in `known-deviations.json`); forecast persistence (AI-06) must handle it.
- `job_status_enum` includes `ERROR` in the database and Backend but not in `canonical.json` or the
  UI type (`contract-stale`); INT-01 decision pending.
- passlib logs `(trapped) error reading bcrypt version` on first hash; hashing works. Dependency
  pinning is a recorded follow-up.
- The app and Worker connect to PostgreSQL as the superuser (ADR 0001), so database grants and
  row-level security are not enforced at runtime. QA-05 findings F1–F11 (most latent) are listed
  in the [QA-05 document](QA-05-security-isolation-reliability-performance.md) §14.

## 8. Sign-off

| Role | Name | Date | Release SHA | Result |
|---|---|---|---|---|
| System QA | | | | |
| Project lead | | | | |
| Presenter | | | | |
