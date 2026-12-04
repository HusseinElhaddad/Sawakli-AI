# QA-05 — Run Security, Org-Isolation, Reliability and Performance Suite

**Status:** QA-05 suite delivered on branch `test/QA-05-security-isolation-reliability-perf`;
**card completion gate still open** — QA-03 has not been delivered (see §3). QA-05 is not
complete or accepted while QA-03 is missing.

## 1. Overview

QA-05 is the System QA check that the integrated MVP keeps organizations apart, keeps secret and
Backend-owned tables away from layers that must not touch them, stays correct when many
organizations and Worker loops act at the same time, and meets the agreed demo-load thresholds.

It **tests and reports**; it does not build or fix features. Real defects are recorded as findings
with owners in a reviewed registry (`apps/backend/tests/qa05/known-findings.json`) and are not
patched here.

Plain-language terms used below:

| Term | Meaning |
|---|---|
| Org isolation | One organization's login can never read or change another organization's data. |
| Row-level security (RLS) | PostgreSQL itself filters rows by organization, a second lock behind the app's own `WHERE` filters. |
| Least privilege | Each part of the system gets only the database access it needs. |
| Bundle vs login | A `NOLOGIN` role (for example `backend_role`) is a group of permissions; a login is an account a program connects with. |
| FU-09 fallback | [ADR 0001](../adr/0001-runtime-boundaries-and-database-roles.md): the app still connects as the superuser, so grants and RLS are proven by creating disposable test logins in a test database. |
| Positive control | Proof inside the same test that the owner *can* see its own data, so "the other org sees nothing" is not vacuous. |
| Latent finding | A defect with no effect today (the app runs as the superuser, which ignores grants and RLS) that becomes real when ADR 0001 runtime logins are switched on. |
| Known finding | A deviation the test detects and the registry records with an owner; the test prints `KNOWN FAIL F<n>` and the DoD line is reported `FAIL`. |

## 2. Scope

### In Scope

- API-level cross-organization isolation for every organization-scoped route, through the real
  register/login/JWT path, both directions, reads and writes.
- Authentication rejections on a protected route of every router.
- A route classification guard that fails CI when a route is added without being classified.
- Database-level RLS and grant checks for the 0007 bundles through FU-09 restricted logins.
- A real Worker run under the Worker's least-privilege bundles.
- Leak canaries for password hashes and encrypted tokens across every GET route and the export.
- Retry and dedup concurrency across many organizations and two Worker loops.
- Measured (not gated) performance and coverage against the agreed thresholds.
- QA-05 rows in the [release checklist](release-checklist.md) and its stale-fact corrections.

### Out of Scope

- Application code, migrations, grants, CI workflow files, other people's tests and docs.
- QA-03's Worker → AI → Backend end-to-end suite and `tests/e2e/` (El-Farouk Omar). Where QA-05
  drives the full loop it is named for what it proves (for example "3-org concurrent refresh").
- Fixing any finding. Each is recorded with owners in this document (§16).
- CI performance or coverage gates (CI is the DevOps CODEOWNERS area); gates are proposed as
  follow-ups only.
- Browser/UI verification.

## 3. Prerequisites

The Notion card's dependency list (export of 3 Dec 2026). The card's older prerequisite field
listed only four of these (AI-07, API-01, WORK-02, DATA-01).

| Task / Contract | Why Required | State on `main` `1e7b696` |
|---|---|---|
| QA-00 | Runnable suite, integration harness and its disposable-database guards | Merged (#26) |
| AI-07 | AI restricted-login tests and the `ai_layer_role` RLS evidence QA-05 cites | Merged (#37) |
| API-01 | Auth, session and organization scoping under test | Merged (#5) |
| WORK-02 | Claim, dedup, retry, timeout tests reused as evidence | Merged (#7) |
| DATA-01 | Migrations `0001`–`0009`, bundles and RLS in `0007` | On `main` (commit `75d41e0`) |
| WORK-04 | Real Worker → AI-06 execution driven by QA-05 | Merged (#41) |
| API-06 | Decision workflow and audit log under test | Merged (#44) |
| API-08 | Export under test | Merged (#42) |
| QA-03 | Worker → AI → Backend E2E evidence | **NOT RUN — QA-03 not delivered (El-Farouk Omar)**: no PR, no branch, `tests/e2e/` is empty |

Governing documents: [ADR 0001](../adr/0001-runtime-boundaries-and-database-roles.md) (runtime
superuser, FU-09, R1/R2 deferred by the project lead on 14 Oct 2026),
[ARCH-01](../architecture/ARCH-01-runtime-boundaries-and-database-roles.md),
[AI-07](../ai/AI-07-security-isolation-and-model-tests.md),
[AI pipeline and persistence contract](../contracts/ai-pipeline-and-persistence.md), and INT-01
v1.1 §3 "Ownership & Access Matrix" (Notion PDF; the latest version — no v1.2 exists).

The card's completion gate **stays open** until QA-03 lands or the project lead accepts closing
without it.

## 4. Architecture

```text
tests/qa05 (pytest, collected by CI from apps/backend/tests)
 ├─ API/Worker tests ── DATABASE_URL ──► FastAPI app (TestClient) ─► real JWT, routes, services
 │                                     └► real Worker loop (run_once) ─► AI-06 run_pipeline
 └─ DB-role tests ── TEST_DATABASE_URL (QA-00 guards) ──► disposable LOGIN NOSUPERUSER NOBYPASSRLS
                                                          roles inheriting exactly one 0007 bundle
known-findings.json ◄── every check asserts the CORRECT behaviour; deviations must match exactly
scripts/qa05_measure.py ── QA05_PERF_DATABASE_URL (*_test) ──► uvicorn + Worker processes (local)
```

QA-05 owns only its tests, the measurement script and this document. It reads the code of every
layer and writes only rows for organizations it creates itself, which it deletes afterwards.

## 5. Step-by-Step Implementation Walkthrough

### Practical Outcome

A reviewer can run one command and see, for each Definition-of-Done line, whether the protection
works, with a positive control proving the test is not vacuous. Where the system does not yet meet
the line, the run prints `KNOWN FAIL F<n>` with the owner, and this document records it as `FAIL`.
Removing any of the protections makes the relevant tests fail (§14, guard-removal proofs).

### Acceptance Criteria → Steps and Evidence

| Acceptance Criterion (card DoD) | Implementation Step(s) | Verification Evidence / Status |
|---|---|---|
| DoD-1 Cross-org reads are blocked | 2, 3, 4, 6 | **API: PASS** — 24 read-route, 6 write, 64 authentication and 3 route-guard tests, both directions, no leaks. **Database (RLS): FAIL (F2)** — RLS isolates all 14 `0007` tables (PASS) but the API-06 audit table has none. See §14 |
| DoD-2 Secret tables are inaccessible to unauthorized layers | 5, 6, 7 | **FAIL (F1, F4, F5, F6, F7, F8, F9, F10)** — `connector_tokens` exclusive to Connector (PASS); no secret in any response (PASS); grant deviations and the Worker least-privilege run recorded as findings. All are **latent**. F3 was settled by INT-01 v1.2 ledger #17 |
| DoD-3 Retry/dedup concurrency tests pass | 8 | **PASS** — new concurrency tests 5/5 consecutive runs green; existing API-04, WORK-02, WORK-03, WORK-04, API-06, AI-06 tests re-run green |
| DoD-4 Agreed coverage/performance thresholds are recorded | 9 | **PASS** — the line asks for thresholds to be *recorded*: agreed by Mohamed Hassan on 3 Dec 2026 and measured in §14. Measured values: P2, P3, P5, P6 and C1–C3 meet their thresholds; **P1 does not (F11)**; P4 recorded for Mohamed to set a threshold. |
| Completion gate: QA-03 evidence | — | **NOT RUN — QA-03 not delivered (El-Farouk Omar)** |

### Step 1 — Inventory routes, jobs, grants and existing tests (CP0)

- **What:** establish what exists before testing it.
- **Where:** routes from `app.openapi()` (19 operations: 16 protected, 3 public); Worker job types
  `ANALYSIS` and `SYNC` (`worker/scheduler/loop.py`); grant/RLS matrix read from the PostgreSQL
  catalog at migration head `0015`; existing security and concurrency tests.
- **How it works:** the inventory decided what QA-05 reuses (API-01/02/04/05/06/08, WORK-02/03/04,
  AI-06, AI-07 tests are cited and re-run) and what it adds (the gaps listed in Step 3–8).
- **Testing:** baseline suite on `main` `1e7b696`: PASS, 631 passed, 0 skipped (§14).

### Step 2 — Shared fixtures and the known-findings registry

- **What:** real multi-organization worlds and an exact-match register of known defects.
- **Where:** `apps/backend/tests/qa05/conftest.py`, `known_findings.py`, `known-findings.json`,
  `test_known_findings_registry.py`.
- **How it works:** API worlds are built only through real routes — register, login, CSV setup,
  CSV upload, analysis refresh — and the real Worker loop, so every organization has campaigns,
  daily metrics, a finished AI run with forecasts, anomalies, recommendations and simulations, and
  a job. Organizations use different values (×1 and ×7) so a leak is detectable. They never use the
  shared `client` fixture, whose teardown deletes every organization, and delete only their own
  organizations. Database-role tests run in `TEST_DATABASE_URL` behind the QA-00 guards and create
  `LOGIN NOSUPERUSER NOBYPASSRLS` logins inheriting exactly one bundle, dropped afterwards. The
  registry pattern (agreed at CP0, Q1) replaces `xfail`, which CI's zero-skip gate rejects: a check
  asserts the correct behaviour; a deviation passes only if a registered scope matches exactly and
  the observed text is identical, printing `KNOWN FAIL F<n>`; a fixed deviation fails as **stale**;
  malformed, duplicate or wildcard entries fail.
  `api` and `two_orgs` are built once per QA-05 run and shared by the isolation, mutation and
  leak-canary modules; each test undoes its own writes (it cancels its refresh job, picks a
  still-decidable card with `decidable_card`, and removes the planted canary rows).
- **Testing:** registry self-tests (14) — PASS.

### Step 3 — API isolation for every organization-scoped read route

- **What:** DoD-1 at the API.
- **Where:** `tests/qa05/test_api_isolation.py`.
- **How it works:** for each of the 12 read routes, as organization A then as B: the owner's
  request returns exactly its own ids and hand-calculable values (positive control); for the 9
  routes that take an id or organization in the URL or query, the other organization's value
  returns the documented `404`; `?organization_id=<other>` on `/api/jobs` and `/api/auth/me`
  changes nothing; `/api/ai/status` takes no id and is covered by the positive control and the
  leak scan; and no identifier or name of the other organization appears in any body (only an
  error response may echo an id the caller itself sent).
- **Testing:** 24 cases — PASS.

### Step 4 — API writes aimed at another organization

- **What:** DoD-1 for mutations.
- **Where:** `tests/qa05/test_api_mutations.py`.
- **How it works:** refresh with another organization's campaign (`422`), CSV upload to its data
  source (`404`), a decision on its recommendation (`404`), and connector setup naming it in the
  body. Each first succeeds on the caller's own resource (positive control), then the foreign
  attempt is rejected and a row-count footprint of the other organization (jobs, sources, raw
  responses, campaigns, metrics, audit rows, pending cards, source state) is unchanged. A foreign
  campaign id and a random id get byte-identical `422` messages (no existence oracle).
- **Testing:** 6 tests — PASS, plus the decision-audit contract check: since INT-01 v1.2 ledger #17
  it asserts one `recommendation_audit_log` row and no `execution_logs` row per decision — PASS
  (formerly KNOWN FAIL F3).

### Step 5 — Authentication and the route guard

- **What:** every router rejects bad credentials; every route is classified.
- **Where:** `tests/qa05/test_auth_rejections.py`, `tests/qa05/test_route_inventory.py`.
- **How it works:** eight bad-credential cases (missing, malformed, `Basic` scheme, wrong signature,
  expired, `alg: none`, correctly signed for an unknown user, and correctly signed for a real user
  with another real organization's id, which only the membership check can reject) on one
  protected route of each of the
  8 routers → `401 {"detail": "Not authenticated"}`, each after a valid-token positive control. The
  route guard compares `app.openapi()` with a reviewed classification (`tested` or
  `public: <reason>`), fails on unclassified, stale or hidden routes, and requires every `tested`
  route to be in a QA-05 isolation test. **Effect on other PRs:** a PR adding a route must add one
  line to `ROUTES` (agreed at CP0, Q2); open PR #38 (API-03) will need this once QA-05 merges.
- **Testing:** 64 + 3 tests — PASS.

### Step 6 — Database RLS (FU-09)

- **What:** DoD-1 in PostgreSQL.
- **Where:** `tests/qa05/test_db_rls.py`.
- **How it works:** for every RLS table `backend_role` (14) and `worker_role` (3) can read, a
  restricted login sees 0 rows without context, exactly A's rows with A's context (equal to the
  superuser's count, non-zero), 0 again after `COMMIT`, exactly B's rows with B's context, and 0
  for an unknown organization. Writes tagged with the other organization are rejected with
  `42501 … row-level security` after the same write for the own organization succeeds.
  `ai_layer_role` is AI-07's (`tests/integration/ai/test_security_isolation.py`, re-run here).
- **Testing:** 38 tests — PASS except KNOWN FAIL F2.

### Step 7 — Least privilege, secrets and the Worker run (FU-09)

- **What:** DoD-2.
- **Where:** `tests/qa05/test_db_privileges.py`, `test_leak_canary.py`,
  `test_worker_least_privilege.py`.
- **How it works:** every bundle × sensitive table × `SELECT/INSERT/UPDATE/DELETE` is executed as a
  restricted login and compared with the expected-access table (§8). `connector_tokens` is
  checked for every bundle including `readonly_role`. The audit table's triggers are proven to hold
  for the superuser. A known bcrypt-shaped hash and a known token ciphertext are planted and every
  GET route plus the export is scanned. One real analysis job is driven through the real Worker
  loop with every Worker connection replaced by a login holding `worker_role + ai_layer_role`
  (ADR 0001 §5), after a superuser control run of the same job shape succeeds.
- **Testing:** 194 privilege tests (180 matrix probes, 5 Worker job-column probes, 4
  `connector_tokens` exclusivity checks, 3 audit append-only checks, 1 positive-control check),
  1 `readonly_role` observation check, 3 leak tests and 1 Worker run — PASS with KNOWN FAIL F1, F4–F10.

### Step 8 — Concurrency across organizations and Worker loops

- **What:** DoD-3.
- **Where:** `tests/qa05/test_concurrency.py`; the shared scenario `tests/qa05/scenarios.py`
  (`run_fleet_stress`); the 10-organization stress is P6 in `scripts/qa05_measure.py`.
- **How it works:** threads start on a barrier with hard timeouts (a deadlock shows as a timeout).
  (1) N organizations × 3 simultaneous refresh clicks → all `202`, one job per organization; older
  LOW jobs are added; two real Worker loops drain everything with the real pipeline: each job is
  claimed exactly once and finished exactly once (a spy wraps the Worker's transition function
  without changing it), at most one HIGH job is claimed after the first LOW claim, every job ends
  `SUCCESS`, one model run per organization, and each run's output counts equal a solo reference
  run. **CI runs it with 3 organizations + 2 LOW jobs** (agreed at CP1 to limit CI time); the same
  scenario with **10 organizations + 3 LOW jobs** is the P6 stress run in the measurement script,
  and its recorded evidence is the 5/5 consecutive runs made in CI form on the final code before
  the move (§14). (2) One organization's first pipeline load fails (test-only fault) while three drain
  concurrently → it retries once and publishes once. (3) Approve and reject sent simultaneously on
  every card of two organizations → one `200` and one `409` per card, exactly one audit row.
  (4) A job inserted directly with another organization's campaign → `FAILED`, not retried, no
  outputs, the other organization's run untouched.
- **Testing:** 4 tests; 5 consecutive runs — PASS — 5/5 consecutive runs on the final code (4/4 tests each; drain 58.0–77.3 s); also 5/5 before the review fixes.

### Step 9 — Thresholds, measurement and coverage

- **What:** DoD-4, measured not gated.
- **Where:** `scripts/qa05_measure.py`; coverage via CLI options only.
- **How it works:** a disposable `*_test` database (QA-00 guards) with the Nour 90-day seed; the
  API and Worker run as local processes (`docker compose -p` is unsafe because the compose file
  fixes container names). The script generates a one-run JWT secret and demo password, never
  prints them, discards warm-up calls, and writes raw JSON and a markdown summary outside the
  repository.
- **Testing:** §14.

### Flow Diagram

```mermaid
flowchart LR
    A["Register + login (real JWT)"] --> B["CSV setup + upload"]
    B --> C["POST /api/analysis/refresh"]
    C --> D["Worker run_once x N (real AI-06)"]
    D --> E["Org world: campaigns, metrics, AI outputs, job"]
    E --> F["Isolation / mutation / leak checks"]
    G["Restricted login per 0007 bundle"] --> H["RLS + privilege probes"]
    F --> R["known-findings.json exact match"]
    H --> R
```

## 6. Inputs

| Field / Input | Type | Required | Source | Description |
|---|---|---|---|---|
| `DATABASE_URL` | PostgreSQL URL | Yes | Environment (CI: `sawakli`) | App database for API/Worker tests; QA-05 creates and deletes its own organizations only |
| `TEST_DATABASE_URL` | PostgreSQL URL | Yes | Environment (CI: `sawakli_integration_test`) | Must pass the QA-00 guards; used for role tests |
| `JWT_SECRET` | String | Yes | Environment | The app's signing secret; QA-05 signs wrong-key and expired tokens from it |
| `known-findings.json` | JSON | Yes | Repository | Reviewed registry; schema enforced by `known_findings.validate` |
| `QA05_PERF_DATABASE_URL` | PostgreSQL URL | Measurement only | Environment | Disposable `*_test` database for `qa05_measure.py` |

## 7. Outputs

| Field / Output | Type | Nullable | Consumer | Description |
|---|---|---|---|---|
| pytest results | JUnit / console | No | CI Backend job, reviewers | Pass/fail per check; `KNOWN FAIL F<n>` lines in captured output |
| `qa05-perf-<UTC>.json` / `.md` | Files outside the repo | No | This document, CP1 report | Raw samples and summary with environment |

QA-05 adds no API fields, tables, statuses or contracts.

## 8. Rules and Semantics

**Expected access (DoD-2),** from INT-01 v1.1 §3 and ADR 0001 §5, applying least privilege.
`S I U D` = SELECT INSERT UPDATE DELETE; "—" = no access. Actual values from the catalog at `0015`.

| Table | Expected | Actual where different | Finding |
|---|---|---|---|
| `users` | backend S I (registration only, ADR 0001 §8); no other bundle | backend also U D; worker S | F5, F8 (known, deferred) |
| `organizations` | backend S I; no other bundle | backend also U D; worker S | F5, F8 (known, deferred) |
| `organization_members` | backend S I U D | — | — |
| `oauth_connections` | backend S I U D | — | — |
| `connector_tokens` | connector S I U D only (INT-01 §1.4: no other layer, any circumstance) | — | PASS for all six bundles |
| `raw_api_responses` | data_layer S I U D | backend S | F6 (known, deferred) |
| `execution_logs` | backend S I (append-only, INT-01 §1.1) | backend also U D | F7 (known, deferred) |
| `recommendation_audit_log` | INT-01 v1.2 ledger #17: the official decision record. From API-06 + least privilege: backend S I; RLS like `execution_logs` | nothing granted; no RLS | F1, F2 (new, latent) |
| `jobs` | backend S I U D; worker S I U on `status, model_run_id, claimed_at, retry_count, next_retry_at` (INT-01 §2.3 Worker cron inserts; WORK-02 writes) | worker no I; no U on the last three columns | F4 (new), F9 (known, deferred) |
| `readonly_role` (all tables) | not an INT-01 layer; no process uses it | S on `users` (incl. `hashed_password`) and `raw_api_responses` | **Observation — latent: unused role; would expose password hashes if ever given a login** |

**Tables without RLS** (reviewed list, asserted by `test_tables_without_rls_are_exactly_the_reviewed_list`):
`organizations`, `users`, `organization_members` (Backend-only by grant), `connector_tokens`
(Connector-only by grant; no `organization_id`), `ad_groups`, `ads`, `creatives` (no
`organization_id`; not populated by the CSV path, INT-01 §1.2), migration bookkeeping tables, and
`recommendation_audit_log` (F2). `connector_tokens` without RLS is an **observation, not a
finding**: INT-01 requires exclusivity, which the grants enforce.

**Leak rule:** a response leaks if it contains any identifier or name of another organization
that the caller did not itself send. Echoing the caller's own input reveals nothing new.

**Determinism:** fixtures use fixed shapes and values relative to "today" in UTC; concurrency
checks assert invariants (exactly once, one row, ordering bound), not timing. The pipeline's
`as_of` is the job's UTC creation date, so the drain scenario's older LOW jobs stay on the current
UTC day (before this, a run between 00:00 and 01:00 UTC dated them yesterday and failed), and a
run that crosses 00:00 UTC can still fail its output comparison.

## 9. Public Interfaces

None. QA-05 adds tests, a measurement script and documentation. The route guard is a test that
other contributors interact with: add one line to `ROUTES` in
`apps/backend/tests/qa05/test_route_inventory.py` for each new route.

## 10. Data Ownership

### Reads

- All application tables, for assertions (superuser test sessions and restricted test logins).

### Writes

- Only rows of organizations, users and jobs QA-05 creates in test databases, removed afterwards.
- To delete its own API-06 audit rows it disables the audit table's user triggers inside one
  transaction and re-enables them before commit, the same method as API-06's own test cleanup.

### Must Never Read

- Real credentials, real `.env` content, production databases.

### Must Never Write

- The team's Compose databases or volumes, application code, migrations, grants, CI files, or
  another test's organizations.

## 11. Security

- **Runtime caveat:** the API and Worker still connect as the PostgreSQL superuser (ADR 0001), so
  grants and RLS are **not enforced at runtime today**. QA-05 proves what they *would* enforce
  using FU-09 test logins in a disposable database. It makes no production-enforcement claim.
- **Findings are latent** (F3, the only non-latent one, was settled by INT-01 v1.2 ledger #17): F1, F2, F4–F10 have no effect
  while the app is the superuser and matter when runtime logins are switched on. F1 is also a new
  instance of the known ARCH-01 gap "no default privileges for new tables".
- **Secrets:** test passwords are synthetic; restricted logins use random one-use passwords that are
  never printed; the measurement script generates its JWT secret and demo password at run time.
- **Trust boundary checked:** the organization comes only from the validated token (`/api/jobs`
  and `/api/auth/me` ignore an `organization_id` parameter; `/api/connectors/setup` ignores one in
  the body).

## 12. Error and Edge-Case Behavior

| Case | Expected Behavior |
|---|---|
| Missing input | Missing/malformed token → `401`; missing metrics/export dates → `422` (API-02/API-08 tests) |
| Malformed input | Malformed or `alg: none` token → `401` |
| Zero values | Not applicable — QA-05 asserts isolation and counts, not formulas |
| Insufficient data | An organization with no rows under a valid RLS context sees 0 rows |
| Duplicate records | 30 simultaneous refresh clicks → one job per organization; no duplicate model runs or AI rows |
| Database failure | Injected transient pipeline failure → retried once, published once |
| Provider or API failure | Not applicable — no external provider is called |
| Timeout | Every thread wait has a hard timeout; a deadlock fails the test |
| Cancellation | Covered by WORK-04/AI-06 tests (re-run, cited) |
| Foreign ids | `404` (or `422` for refresh campaign ids), identical to a nonexistent id |

## 13. Testing

### Unit Tests

- `test_known_findings_registry.py` — the registry schema and every rule of the pattern (stale,
  unregistered, different-observed, duplicate, wildcard, missing field) fail as specified.

### Integration Tests

- `test_api_isolation.py`, `test_api_mutations.py`, `test_auth_rejections.py`,
  `test_route_inventory.py`, `test_leak_canary.py` (API, `DATABASE_URL`).
- `test_db_rls.py`, `test_db_privileges.py`, `test_worker_least_privilege.py` (FU-09 logins,
  `TEST_DATABASE_URL`).
- `test_concurrency.py` (API + two Worker loops + AI-06).

Reused and re-run as evidence (full backend suite): API-01 `test_org_isolation.py`, `test_auth.py`;
API-02 `test_dashboard_endpoints.py`; API-04 `test_analysis_refresh.py`, `test_job_status.py`;
API-05 `test_ai_outputs_isolation.py`; API-06 `test_recommendation_decisions_api.py`; API-08
`test_export_endpoint.py`; WORK-02/03/04 `tests/worker/`; AI-06 `tests/integration/ai/test_pipeline.py`;
AI-07 `tests/integration/ai/test_security_isolation.py` (ST.1–ST.7 mapping is AI-07's, cited not
redone); CONN-02 `test_postgres_repository.py`.

### E2E Impact

- None on `tests/e2e/` (QA-03). Overlap: `test_concurrency.py` drives refresh → Worker → AI-06 for
  many organizations at once; QA-03 owns the single happy-path end-to-end flow.

## 14. Verification

Environment: Windows 10 laptop (Intel Core, 8 logical CPUs, 7.7 GB RAM), Docker 29.8.1, PostgreSQL
18.6 in a throwaway container (`127.0.0.1:5436`, trust auth, no password in any URL), Python
3.12 venv. Branch `test/QA-05-security-isolation-reliability-perf` on `main` `1e7b696`,
uncommitted at the time of these runs. Dates: 3–4 Dec 2026.

Commands executed (from `apps/backend` unless noted):

```bash
python ../../scripts/integration_harness.py fresh-db DATABASE_URL TEST_DATABASE_URL
ruff check . && ruff format --check . && mypy src
python ../../scripts/check_ai_security.py
python -m coverage run --source=src/sawakli -m pytest -rs --junitxml=<evidence>/final-pytest.xml
python -m coverage report --include="src/sawakli/ai/*" --fail-under=0   # likewise worker/*, all
python -m pytest tests/qa05/test_concurrency.py   # 5 consecutive runs
node scripts/run-contracts.mjs                     # repository root
bash .github/scripts/check-documentation-governance.sh origin/main <working tree>   # see below
python scripts/qa05_measure.py --out <evidence>   # repository root
git diff --check
```

### Results

| Check | Result |
|---|---|
| Baseline: full backend suite on `main` `1e7b696` before QA-05 (fresh databases) | PASS — 631 passed, 0 skipped, 501.6 s |
| QA-00 harness `fresh-db` for both test databases (final run) | PASS — two `PASS fresh-db` lines |
| Full backend suite with QA-05 (final code, fresh databases, coverage on) | PASS — **983 passed, 0 failed, 0 skipped, 0 xfailed**, 871.3 s |
| CI zero-skip gate (same command as `ci.yml`) on that run | PASS — `skipped tests: 0` |
| `tests/qa05` alone | PASS — 352 passed; "QA-05 known findings" lists 18 `KNOWN FAIL` scopes (F1–F10); no `UNCHECKED` |
| Full `tests/qa05` package after the CP1 change, 5 consecutive runs | PASS — 5/5 (352 passed each, 18 KNOWN FAIL lines, no UNCHECKED; 120–137 s per run) |
| Full backend suite after the CP1 change | PASS — 983 passed, 0 skipped, coverage unchanged (94.25 / 87.08 / 93.88%) |
| CI-time follow-up (shared fixtures, LOW jobs on the current UTC day): affected guard-removal proofs | PASS — 14 of 15 bite again (isolation 4, mutations 3, canary 1, concurrency 6; the two drain-test proofs re-run after the UTC-day fix); the 15th, `ai_ownership_off`, still passes as noted below; control 352 passed |
| CI-time follow-up: full `tests/qa05` package, 5 consecutive runs | PASS — 5/5 (352 passed each, 18 KNOWN FAIL lines, no UNCHECKED; 100–121 s per run) |
| CI-time follow-up: full backend suite (fresh databases, coverage on) | PASS — 983 passed, 0 skipped, coverage unchanged (94.25 / 87.08 / 93.88%) |
| New concurrency tests (10-org form), 5 consecutive runs before the CP1 change | PASS — 5/5 consecutive runs on the final code (4/4 tests each; drain 58.0–77.3 s); also 5/5 before the review fixes |
| Guard-removal proofs (below) | PASS — every protection removed made its tests fail, except AI-06's multi-layer ownership check (see note) |
| `ruff check .`, `ruff format --check .`, `mypy src` (strict) | PASS — ruff: all checks passed; format: 230 files already formatted (plus `scripts/qa05_measure.py`); mypy strict: no issues in 113 source files |
| `python scripts/check_ai_security.py` | PASS — `AI source boundary: 0 violation(s)` |
| `node scripts/run-contracts.mjs` | PASS — `6/6 PASS` on `1e7b696` (23 injected mismatches caught); on `main` `7ed35af` (after UI-05, PR #43, added a seventh check) `7/7 PASS` |
| Migration round-trip on a separate throwaway server | PASS — `24 tables at head, 0 after downgrade base, 24 after re-upgrade` |
| `git diff --check` and whitespace check of new files | PASS — no whitespace errors; new files have LF endings and a final newline |
| Documentation-governance script | NOT RUN — it compares two commits and nothing is committed before approval; the same rules (filename pattern, 17 headings in order, no other `##` headings) were checked on the working tree: PASS |
| Frontend checks | NOT RUN — no frontend changes |
| CI on the pull request | NOT RUN — no commit or PR before Mohamed's approval |

### Guard-removal proofs

Each protection was removed in memory (a scratch copy of the function, or a module attribute
replaced, in the test process only) or in the throwaway database, the QA-05 tests were run, and
the protection was restored. No repository file was edited; database changes were reverted and
checked from the catalog. At least one proof per protection mechanism and per router.

Final run on the final code, 3–4 Dec 2026. Control (plugin loaded, nothing removed): **352 passed**.

| Proof | Protection removed | Router / layer | Result | Why it failed |
|---|---|---|---|---|
| `org_match_off` | `require_org_match` (URL org must equal token org) | campaigns, export | PASS — 4 of 24 failed | other org's URL returned 200 |
| `campaigns_scope_off` | `apply_org_scope` in campaign routes | campaigns | PASS — 6 of 24 failed | other org's campaign/metrics returned |
| `jobs_scope_off` | `apply_org_scope` in job routes | jobs | PASS — 4 of 24 failed | other org's job listed/served |
| `ai_outputs_scope_off` | org filters in API-05 service lookups | ai_outputs | PASS — 8 of 24 failed | foreign campaign/card no longer 404 |
| `decisions_org_off` | org filters in API-06 `decide` and `get_card` | recommendation_decisions | PASS — 1 of 7 failed | foreign decision no longer 404 |
| `connectors_scope_off` | org filter in `_owned_source` | connectors | PASS — 1 of 7 failed | upload to other org's source returned 200 |
| `analysis_ownership_off` | `find_missing_campaign_ids` | analysis | PASS — 2 of 7 failed | refresh with foreign campaign returned 202 |
| `jwt_signature_off` | JWT signature and expiry verification | all 8 routers | PASS — 24 of 64 failed | wrong-signature, expired and `alg: none` tokens accepted |
| `membership_off` | membership check in `get_auth_context` | all 8 routers | PASS — 8 of 64 failed | real user + other real org accepted |
| `route_unclassified` | (adds an unclassified route) | route guard | PASS — 1 of 3 failed | "Unclassified route(s): GET /api/qa05-mutant-route" |
| `route_hidden_router` | (includes a router with `include_in_schema=False`) | route guard | PASS — 1 of 3 failed | hidden route flagged |
| `leak_export` | export appends stored password hashes | export / secrets | PASS — 1 of 3 failed | hash canary found in the export |
| `rls_policy_off` | `org_isolation_campaigns` policy dropped | PostgreSQL RLS | PASS — 3 of 38 failed | positive control saw 0 rows; table lacks a policy |
| `rls_disabled` | RLS disabled on `campaigns` | PostgreSQL RLS | PASS — 3 of 38 failed | A's context saw B's campaigns |
| `grant_leak` | `GRANT SELECT ON connector_tokens TO worker_role` | PostgreSQL grants | PASS — 2 of 194 failed | worker could read tokens |
| `trigger_off` | audit-log triggers disabled | PostgreSQL triggers | PASS — 3 of 3 failed | UPDATE/DELETE/TRUNCATE succeeded |
| `f1_fixed_goes_stale` | F1 "fixed" (`GRANT SELECT, INSERT` on the audit log) | registry | PASS — 2 of 180 failed | `STALE F1` |
| `deselect_f1_scope` | F1's scopes never checked | registry | PASS — exit code 1 (control 0) | `UNCHECKED F1 …` |
| `decision_race_off` | `WHERE status = <old>` in the decision update | recommendation_decisions (concurrency) | PASS — 1 of 1 failed | `[200, 200]` instead of `[200, 409]` |
| `claim_lock_off` | `FOR UPDATE SKIP LOCKED` in the claim query | Worker (concurrency) | PASS — 1 of 1 failed | a job was claimed twice |
| `dedup_index_off` | `uq_jobs_analysis_inflight_per_org` dropped | PostgreSQL / analysis (concurrency) | PASS — 1 of 1 failed | two jobs for one organization |
| `retry_new_run` | retry reuses the reserved model run | Worker (concurrency) | PASS — 1 of 1 failed | two model runs for one organization |
| `worker_retries_invalid_input` | WORK-04: AI `invalid_input` is non-retryable | Worker | PASS — 1 of 1 failed | rogue job kept retrying instead of FAILED |
| `worker_outcome_forced_success` | (sensitivity: Worker reports SUCCESS) | Worker | PASS — 1 of 1 failed | `'SUCCESS' == 'FAILED'` |

After the CP1 change the concurrency proofs were re-run on the 3-organization CI test: `claim_lock_off` (failed: a job claimed twice), `dedup_index_off` (failed: several jobs per organization), `retry_new_run`, `decision_race_off`, `worker_retries_invalid_input` and `worker_outcome_forced_success` all failed as expected; `ai_ownership_off` still passed (see below). Control: 4 passed.

**Not provable by removing one guard:** AI-06 enforces tenant ownership of the campaign selection
in at least seven independent places (registration ownership check `persistence.py:134-140`,
`_load` organization filter, both loader organization filters, `_validate_records`,
`pipeline.py:123`, and the output-identity checks at `pipeline.py:145`, `:179` and `:217`).
Removing the three loader-level checks (`ai_ownership_off`) left the foreign-campaign test
**passing**: the remaining checks still rejected the job. Removing all of them would mean
rewriting much of the pipeline, so the test's sensitivity is shown at the Worker boundary
instead (the last two rows). Evidence: `mutation-final_ai_ownership_off.txt`.

### Performance and coverage (DoD-4; measured, not gated; indicative laptop numbers)

Run `qa05-perf-20261203T215436Z` (3 Dec 2026, 21:54 UTC), commit `1e7b696` + QA-05 working tree,
fresh `qa05_perf_test` database with the Nour 90-day seed, API and Worker as local processes.
Warm-up calls (3 per measurement) discarded; p95 is nearest-rank.

| ID | Measurement | N | Median | p95 | Max | Agreed threshold | Result |
|---|---|---|---|---|---|---|---|
| P1 | AI-06 `run_pipeline`, Nour, all 4 campaigns (as of 2026-08-20; every outcome `SUCCESS`) | 30 | 8.91 s | 12.28 s | 13.67 s | p95 < 10 s | **FAIL (F11)** — 14 of 30 runs above 10 s; times alternate between ~6.5–8.6 s and ~11–13.7 s |
| P2 | `GET` campaign list | 30 | 9 ms | 11 ms | 18 ms | p95 < 500 ms | PASS |
| P2 | `GET` campaign detail | 30 | 9 ms | 9 ms | 9 ms | p95 < 500 ms | PASS |
| P2 | `GET` campaign metrics (90 days) | 30 | 12 ms | 13 ms | 15 ms | p95 < 500 ms | PASS |
| P3 | `POST /api/analysis/refresh` → `job_id` | 30 | 56 ms | 79 ms | 167 ms | p95 < 200 ms | PASS |
| P4 | refresh → Worker → `SUCCESS` → `/api/recommendations` serves the run (10/10 completed) | 10 | 17.5 s | 18.2 s | 18.2 s | p95 ≤ 30 s (agreed by Mohamed Hassan at CP1, 4 Dec 2026) | PASS — p95 18.2 s. The Worker sleeps 5 s between cycles and needs a claim tick and an execute tick, so ~5–10 s of each round trip is polling |
| P5 | 5 concurrent users × 20 requests, dashboard + AI-output + export routes | 100 | 35 ms | 48 ms | 73 ms | 0 errors, p95 < 500 ms | PASS — 0 errors |
| P6 | 10 orgs × 3 clicks + 3 LOW jobs, two Worker loops, real pipeline (stress; outside CI since CP1) | 5 runs | 60.7 s | — | 77.3 s | no deadlock, no duplicate runs or rows | PASS — 5/5 runs on the final code, every job claimed and finished exactly once (before the review fixes also 5/5: median 78.7 s, max 85.1 s). After the move, one verification run of `qa05_measure.py --only P6`: PASS, 1/1, drain 76.2 s |
| C1 | Statement coverage `src/sawakli/ai` (final full suite, 983 tests) | — | 94.25% (1601 statements, 92 missing) | — | — | ≥ 70% (already CI-gated by AI-07) | PASS |
| C2 | Statement coverage `src/sawakli/worker` | — | 87.08% (356 statements, 46 missing) | — | — | ≥ 70% (not CI-gated) | PASS |
| C3 | Statement coverage `src/sawakli` (whole backend) | — | 93.88% (3807 statements, 233 missing) | — | — | ≥ 60% (not CI-gated) | PASS |

Coverage was measured with command-line options only (`coverage run --source=src/sawakli`,
`coverage report --include=… --fail-under=0`, data file outside the repository); `pyproject.toml`
and CI are unchanged. On `main` before QA-05 the figures were 94.25%, 87.08% and 93.75%.

Numbers are indicative: a Windows 10 laptop running Docker Desktop, not a benchmark server.
Raw samples: `qa05-perf-20261203T215436Z.json` (kept outside the repository).

### Findings

| ID | Severity | DoD | Evidence (test) | Owner | Task / PR | New or known | Recommended fix (not applied) |
|---|---|---|---|---|---|---|---|
| F1 | Medium, latent | DoD-2 | `test_db_privileges.py::test_bundle_table_operation_matches_int01[recommendation_audit_log-backend_role-SELECT/INSERT]` → `denied` | Ahmed Ibrahem | API-06, PR #44 (migration 0015) | New; instance of the known "no default privileges" gap | Successor migration: `GRANT SELECT, INSERT ON recommendation_audit_log TO backend_role` |
| F2 | Low, latent | DoD-1 | `test_db_rls.py::test_org_owned_table_has_rls_and_a_policy[recommendation_audit_log]` → `rls=off, policies=0` | Ahmed Ibrahem | API-06, PR #44 | New | Enable RLS with an `organization_id` policy |
| F3 | Settled | DoD-2 | `test_api_mutations.py::test_decision_is_recorded_in_audit_log_not_execution_logs` → PASS (one `recommendation_audit_log` row, no `execution_logs` row) | Ahmed Ibrahem; INT-01 update: Mohamed Hassan | API-06, PR #44 | Contract drift (CP0 O-3) | Settled by INT-01 v1.2 ledger #17, check updated in this PR; entry removed from `known-findings.json` |
| F4 | Low, latent | DoD-2 | `…matches_int01[jobs-worker_role-INSERT]` → `denied` | ADR 0001 deferred clean-up — owner to be assigned by the project lead (Hussein Elhaddad) | WORK-03, PR #39 | New (post-dates ADR 0001 §8) | Add `INSERT` on `jobs` for `worker_role` |
| F5 | Low, latent | DoD-2 | backend `UPDATE/DELETE` on `users`, `organizations` → `allowed` | ADR 0001 deferred clean-up — owner to be assigned by the project lead (Hussein Elhaddad) | DATA-01 `0007`; ADR 0001 §8 | Known, deferred by project-lead decision | Reconcile in the successor migration |
| F6 | Low, latent | DoD-2 | backend `SELECT raw_api_responses` → `allowed` | ADR 0001 deferred clean-up — owner to be assigned by the project lead (Hussein Elhaddad) | DATA-01 `0007`; ADR 0001 §8 | Known, deferred | Revoke |
| F7 | Low, latent | DoD-2 | backend `UPDATE/DELETE execution_logs` → `allowed` | ADR 0001 deferred clean-up — owner to be assigned by the project lead (Hussein Elhaddad) | DATA-01 `0007`; ADR 0001 §8 | Known, deferred | Revoke |
| F8 | Low, latent | DoD-2 | worker `SELECT users, organizations` → `allowed` | ADR 0001 deferred clean-up — owner to be assigned by the project lead (Hussein Elhaddad); ARCH-05 decides whether the Worker needs `organizations` (El-Farouk Omar) | DATA-01 `0007`; ADR 0001 §7 B5 | Known, deferred | Revoke unless ARCH-05 needs `organizations` |
| F9 | Low, latent | DoD-2 | worker `UPDATE(claimed_at, retry_count, next_retry_at)` → `denied` | ADR 0001 deferred clean-up — owner to be assigned by the project lead (Hussein Elhaddad) | DATA-01 `0007`; ADR 0001 §5/§8 | Known, deferred | Grant the columns |
| F10 | Medium, latent (blocks runtime logins) | DoD-2 | `test_worker_least_privilege.py` → `status=PENDING; forecasts=0; error=none` (superuser control: `SUCCESS`, 9 forecasts) | El-Farouk Omar (ARCH-05/WORK-04); grant part: ADR 0001 deferred clean-up | ADR 0001 R2 | Known, deferred by project-lead decision (14 Oct 2026) | `worker_role` policy on `jobs` and per-job organization context |

| F11 | Low — indicative laptop measurement, bimodal (14/30 runs over 10 s); please confirm on your setup | DoD-4 | `scripts/qa05_measure.py` P1: median 8.91 s, p95 12.28 s, max 13.67 s; 14 of 30 runs > 10 s; times alternate between two bands | Hussein Elhaddad | AI-06 (`run_pipeline`) | New (measured, not a test) | Profile the alternating slow runs and re-measure on representative hardware; threshold p95 < 10 s from PROD-01 §4.2. Not a CI gate |

F11 is a measurement, not a registered test finding: thresholds are recorded, not gated (agreed
at CP0). The end-to-end refresh (P4) still completes in about 18 s on the same machine.

Observations (no test failure):

- `readonly_role` — latent: unused role; would expose password hashes if ever given a login
  (inventory check `test_readonly_role_sensitive_reads_match_the_recorded_observation`).
- scikit-learn thread warnings — see §15 (owner: AI, Hussein Elhaddad).

Process note: the GitHub reviews API returned 0 reviews for each of PRs #39, #40, #41, #42 and #44
(`gh api repos/HusseinElhaddad/Sawakli-AI/pulls/<n>/reviews`, 3 Dec 2026), each merged by its
author; QA-05 is the
first independent check of their security behaviour.

## 15. Known Limitations

- **Superuser at runtime:** database isolation is proven only in tests with FU-09 logins, not in
  the running app (ADR 0001).
- **QA-03 missing:** no single-flow E2E evidence; the card gate stays open.
- **Laptop numbers:** performance figures are indicative (Windows, Docker Desktop), not a
  benchmark; thresholds are recorded, not CI-gated.
- **Co-located modules:** inside one process the database cannot tell Backend code from Connector
  or Data code (ADR 0001 accepted limitation); QA-05 checks bundles, not modules.
- **Concurrency is bounded:** two Worker loops in one process (threads); 3 organizations + 2 LOW
  jobs in CI, 10 + 3 in the P6 stress run; not a load test of multiple Worker containers.
- **Hidden routes:** the route guard reads the OpenAPI schema and separately flags routes hidden
  from it (per route or per included router); a hidden route must be classified by hand.
- **Leak canary reach:** no GET route reads `connector_tokens` or lists members, so the token and
  colleague-hash canaries guard against future regressions more than present paths; the bcrypt
  pattern scan and the OpenAPI field scan carry most of the evidence.
- **Shared database:** the Worker claims any pending job, so QA-05 refuses to drive it when jobs it
  did not create are in flight; run QA-05 on a fresh test database (QA-00 harness `fresh-db`).
- **CI cost:** QA-05 adds 352 tests to the Backend job. Measured on CI: the Tests step took
  246 s on `main` (`1e7b696`) and 461 s on this PR's first head `aa5f326` (+215 s), but QA-05's
  own testcases were only 119 s of it (75 s in `test_concurrency.py`); the other ~96 s were the
  unchanged non-QA-05 tests running slower on that runner (238 s → 330 s), i.e. runner variance.
  To cut QA-05's own time, `api` and `two_orgs` are built once per QA-05 run and shared by the
  isolation, mutation and leak-canary modules, each test undoing its own writes, and the
  concurrency module builds one analysed pair of organizations (reference outputs, decision race,
  foreign-campaign job) instead of four separate analysed fleets: QA-05's local time went from
  226 s to 140.5 s with the same 352 tests and checks. The CI Tests-step time for the new head
  is reported in the PR description.
- **Minor observation:** the final run logged one psycopg `ResourceWarning` (a pooled connection
  garbage-collected while the two-thread Worker drain ran); the source was not isolated. It is not
  a test failure.
- **Observation (AI, Hussein Elhaddad):** when AI forecasting runs on a non-main thread (two Worker
  loops in one process), scikit-learn emits many `UserWarning`s about `delayed` without
  `Parallel`; harmless here, and the production Worker runs on its main thread.
- **Browser/UI** not verified by QA-05.

## 16. Follow-Up Tasks

- `API-06` follow-up — Ahmed Ibrahem — F1, F2 (successor migration).
- `INT-01 v1.2` — Mohamed Hassan — Done: INT-01 v1.2 published 4 Dec 2026 (ledger #17 audit record; §1 jobs incl. Worker SYNC INSERT, F4 as known deviation; §5.4 ADR 0001 boundary deltas B1–B6; #22 readonly_role; F1/F2 recorded as known deviations).
- ADR 0001 deferred clean-up (successor grant migration, default privileges) — owner to be assigned by the project lead (Hussein Elhaddad) — F4–F9. History only: ADR 0001 §8 recorded a suggested owner in October 2026; that is not an assignment.
- `ARCH-05` / R2 — El-Farouk Omar — F10 Worker organization context before runtime logins.
- `QA-03` — El-Farouk Omar — deliver; then re-evaluate the QA-05 completion gate.
- `DEV-03` (hosted staging, due 17 Dec) — Ahmed Ibrahem — its gate requires QA-05 Done and
  restricted logins; F1, F4, F9, F10 block restricted logins.
- CI — DevOps owner — consider performance and `worker/` coverage gates (proposal only).

## 17. References and Evidence

- Notion task: QA-05 (export of 3 Dec 2026).
- Pull request: to be opened after review (see CP1).
- Canonical contracts: [AI pipeline and persistence](../contracts/ai-pipeline-and-persistence.md);
  INT-01 v1.1 §1, §2.3, §3 (Notion PDF).
- ADRs: [ADR 0001](../adr/0001-runtime-boundaries-and-database-roles.md).
- Related documentation: [ARCH-01](../architecture/ARCH-01-runtime-boundaries-and-database-roles.md),
  [AI-07](../ai/AI-07-security-isolation-and-model-tests.md),
  [API-06](../api/API-06-recommendation-decisions.md),
  [WORK-04](../worker/WORK-04-ai-execution.md), [QA-00](QA-00-contract-validators-and-integration-harness.md),
  [release checklist](release-checklist.md).
- Test evidence: `apps/backend/tests/qa05/`; local run logs kept outside the repository.

Reproduce:

```bash
docker compose up -d postgres-test     # or any disposable PostgreSQL 18
python scripts/integration_harness.py fresh-db DATABASE_URL TEST_DATABASE_URL
(cd apps/backend && python -m pytest tests/qa05 -rA)   # look for "KNOWN FAIL F<n>" lines
python scripts/integration_harness.py fresh-db QA05_PERF_DATABASE_URL
python scripts/qa05_measure.py --out <folder outside the repo>
```
