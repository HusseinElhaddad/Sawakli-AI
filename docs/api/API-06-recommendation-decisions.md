# API-06 — Recommendation Decisions and Audit Log

**Status (2026-12-03): code written, not yet verified.** The application tests, migration, and
strict type check have not been run against the repository.

## 1. Overview

API-06 lets a signed-in person **approve**, **reject**, or mark **done** an AI recommendation card.

- **What it does:** changes the card's status and writes one audit record of who did what.
- **Why it exists:** a human decides on AI suggestions, and each decision stays traceable.
- **Where it fits:** it is part of the API layer, between the UI and PostgreSQL. The AI pipeline
  creates recommendations; API-06 only records the human decision.

The official task: "Implement atomic approve/reject/done state transitions and immutable audit
logging without live external ad writes."

- **Atomic:** the status change and the audit record are both saved, or neither is.
- **Immutable:** audit records cannot be edited or deleted in normal database use.

## 2. Scope

### In Scope

- `POST /api/recommendations/{recommendation_id}/decision`
- Status transition rules
- The `recommendation_audit_log` table and its protection triggers (migration 0015)
- Organization isolation and handling of concurrent changes

### Out of Scope

- Creating recommendations, forecasts, anomalies, simulations, or model runs (AI layer, AI-06)
- Reading AI outputs (API-05)
- Login and token issuing (API-01)
- Any write to a live external ad platform (Month-One safety rule)
- An endpoint to read audit history (not written)
- UI buttons or screens

## 3. Prerequisites

| Task / Contract | Why Required |
|---|---|
| API-01 (authentication) | Supplies the user and organization from the token |
| API-05 (AI output read API) | Supplies `RecommendationOut`, the table handles in `services/ai_tables.py`, and the error style |
| Migration `0004_ai_layer_tables` | Creates `recommendations`; allows the backend to update `status` only |
| Migration `0014_jobs_job_type_and_source` | Direct parent of migration 0015 |
| INT-01 (referenced by migration 0004) | Defines AI-layer table ownership and column names |
| ADRs | N/A — none were identified for this task |

## 4. Architecture

```text
UI
↓  POST decision + token
Route        routes/recommendation_decisions.py
↓
Service      services/recommendation_decisions.py
↓  one transaction
PostgreSQL   recommendations (update status) + recommendation_audit_log (insert)
```

Ownership: the AI layer owns `recommendations` and inserts its rows. The backend may update only
`recommendations.status`. API-06 owns `recommendation_audit_log`.

## 5. Step-by-Step Implementation Walkthrough

### Practical Outcome

A user viewing a pending card such as "CPA is rising" can approve it. The card becomes `approved`,
and the audit log records the user, action, old status, new status, optional note, and time. Later
the user can mark it done. Nothing is sent to Google, Meta, or any other ad platform.

This describes the written code. It is not yet proven by a test run.

### Acceptance Criteria → Steps and Evidence

The criteria below are taken from the official task sentence. No separate acceptance list was
provided.

| Acceptance Criterion | Implementation Step(s) | Verification Evidence / Status |
|---|---|---|
| Approve, reject, and done transitions work | 3, 4 | `test_allowed_moves`, `test_valid_move_writes_one_audit_row`: NOT RUN — needs the repository and test database |
| Invalid transitions change nothing | 3, 4 | `test_every_other_move_is_blocked`, `test_invalid_move_is_409_and_writes_nothing`: NOT RUN — same reason |
| Transitions are atomic | 4 | `test_failed_audit_insert_rolls_back_status`, `test_concurrent_change_is_409`: NOT RUN — same reason |
| Audit log is immutable | 1 | `test_audit_log_cannot_be_changed`: NOT RUN. A simplified stand-in check passed (see section 14) |
| No live external ad writes | 4 | Code review: the service imports no connector or provider client. Automated test: NOT WRITTEN |

### Step 1 — Create the audit table

- **What:** adds a place to store decisions that cannot be rewritten.
- **Where:** `alembic/versions/0015_recommendation_audit_log.py` and
  `sawakli/api/services/decision_tables.py`.
- **How it works:** the migration creates the table, an index on
  `(organization_id, recommendation_id, created_at)`, and triggers (automatic database rules) that
  refuse `UPDATE`, `DELETE`, and `TRUNCATE`. `organization_id` and `recommendation_id` have no
  foreign key, so history survives if a recommendation is deleted. `user_id` refers to `users` with
  `ON DELETE RESTRICT`.
- **Testing:** expected: changes to audit rows fail with "append-only". Repository test: NOT RUN.

### Step 2 — Define and validate the request

- **What:** accepts only a valid action and an optional note.
- **Where:** `sawakli/api/schemas/recommendation_decisions.py` (`DecisionIn`, `DecisionOut`).
- **How it works:** unknown fields, including `organization_id`, are rejected. A note is limited to
  1000 characters; a blank note becomes null.
- **Testing:** expected: an extra field returns 422. `test_extra_body_field_is_422`: NOT RUN.

### Step 3 — Check the transition

- **What:** decides whether the action is allowed from the current status.
- **Where:** `TRANSITIONS` in `sawakli/api/services/recommendation_decisions.py`.
- **How it works:** the service reads the status using both the recommendation id and organization
  id. No row gives 404. A move that is not in the table gives 409.
- **Testing:** `tests/test_recommendation_transitions.py`: NOT RUN.

### Step 4 — Save the decision in one transaction

- **What:** updates the card and records the decision together.
- **Where:** `decide()` and `get_card()` in the same service file.
- **How it works:**
  1. Update the status only if it still equals the status read in step 3.
  2. If no row was updated, someone else changed it: return 409.
  3. Insert one audit row.
  4. Read the updated card.
  5. Commit. An error during these steps rolls everything back.

  The service commits itself because `get_db` does not commit or roll back.
- **Testing:** integration tests in `tests/test_recommendation_decisions_api.py`: NOT RUN.

### Step 5 — Expose the endpoint

- **What:** makes the decision available to the UI.
- **Where:** `sawakli/api/routes/recommendation_decisions.py` and `main.py`.
- **How it works:** the route takes user and organization from the token, calls the service, and
  turns service errors into HTTP errors. The supplied `main.py` includes the router.
- **Testing:** the integration tests call the endpoint: NOT RUN.

### Flow Diagram

```mermaid
flowchart TD
    A["POST decision"] --> B{"Token and body valid?"}
    B -- No --> C["401 or 422"]
    B -- Yes --> D{"Card in this organization?"}
    D -- No --> E["404"]
    D -- Yes --> F{"Move allowed?"}
    F -- No --> G["409 transition_not_allowed"]
    F -- Yes --> H{"Status still unchanged?"}
    H -- No --> I["409 concurrent_change"]
    H -- Yes --> J["Update status, insert audit row, commit"]
    J --> K["200: card and audit_id"]
```

## 6. Inputs

| Field / Input | Type | Required | Source | Description |
|---|---|---|---|---|
| `Authorization` | Bearer token | Yes | API-01 login | Determines the user and organization |
| `recommendation_id` | UUID | Yes | URL path | Must belong to the caller's organization |
| `action` | `"approve"`, `"reject"`, or `"done"` | Yes | JSON body | The decision |
| `note` | string or null | No | JSON body | At most 1000 characters; trimmed; blank becomes null |

Example:

```json
{"action": "approve", "note": "Agreed in the weekly review"}
```

## 7. Outputs

| Field / Output | Type | Nullable | Consumer | Description |
|---|---|---|---|---|
| `card` | `RecommendationOut` | No | UI | The card after the decision |
| `audit_id` | UUID | No | UI / caller | Id of the new audit row |

The service fills `card` with `id`, `campaign_id`, `campaign_name`, `source_anomaly_id`,
`problem`, `evidence`, `suggested_action`, `confidence_score`, `risk_rating`, `severity`, `status`,
and `created_at`. The canonical definition is `RecommendationOut` in
`sawakli/api/schemas/ai_outputs.py` (API-05), which defines types and nullability. That file was
not reviewed during this task.

## 8. Rules and Semantics

**Status transitions** (assumption, awaiting team lead confirmation):

| Current status | Action | New status |
|---|---|---|
| `pending` | `approve` | `approved` |
| `pending` | `reject` | `rejected` |
| `approved` | `done` | `marked_done` |

All other combinations are refused. `rejected` and `marked_done` are final. `needs_review` has no
allowed action until the team defines one.

- **Missing values:** `note` is optional for every action, including reject (assumption).
- **Zero denominators:** N/A — no calculations.
- **Insufficient data:** N/A — the decision depends only on the current status and action.
- **Duplicates:** repeating a completed action returns 409 and adds no audit row.
- **Ordering:** audit rows carry `created_at`, set by the database at transaction start.
- **Deterministic behavior:** the same status and action always give the same target status.

## 9. Public Interfaces

### `POST /api/recommendations/{recommendation_id}/decision`

- **Input:** see section 6.
- **Output:** 200 with `card` and `audit_id`.
- **Side effects:** updates one `recommendations.status`; inserts one audit row.

| HTTP status | Detail | Meaning |
|---|---|---|
| 401 | From API-01 | Missing or invalid token |
| 404 | `recommendation_not_found` | Unknown id, or another organization's card |
| 409 | `transition_not_allowed` | The action is not valid for the current status |
| 409 | `concurrent_change` | The status changed while the request was running |
| 422 | Validation details | Bad id, action, note, or an unknown body field |

### `decide(session, org_id, user_id, recommendation_id, action, note)`

Returns `DecisionOut`. Raises `RecommendationNotFound`, `TransitionNotAllowed`, or
`ConcurrentChange`. Commits on success; database errors during the write are rolled back and
re-raised.

### Database: `recommendation_audit_log`

| Column | Type | Nullable |
|---|---|---|
| `id` | UUID, primary key | No |
| `organization_id` | UUID | No |
| `recommendation_id` | UUID | No |
| `user_id` | UUID, references `users.id` | No |
| `action` | string: `approve`, `reject`, `done` | No |
| `from_status` | `recommendation_status_enum` | No |
| `to_status` | `recommendation_status_enum` | No |
| `note` | text | Yes |
| `created_at` | timestamp with time zone | No |

Events and jobs: N/A — API-06 publishes no events and starts no jobs.

## 10. Data Ownership

### Reads

- `recommendations`, filtered by organization
- `campaigns` (campaign name), filtered by organization
- The user and organization resolved by API-01 authentication

### Writes

- `recommendations.status`
- `recommendation_audit_log` (insert only)

### Must Never Read

- Another organization's recommendations, campaigns, or audit rows
- Ad platform credentials or tokens

### Must Never Write

- Any `recommendations` column other than `status`
- `model_runs`, `forecasts`, `anomalies`, `action_simulations`
- Existing audit rows (no update or delete)
- Any external ad platform

## 11. Security

- **Authentication:** required through `get_auth_context`.
- **Organization isolation:** the organization comes only from the token, and queries filter by it.
  Missing and foreign ids give the same 404, so ids from other organizations are not revealed.
- **Authorization:** API-06 adds no role check. Any caller that API-01 authenticates for the
  organization can decide on its cards.
- **Input trust:** unknown body fields are rejected. `note` is user text, so the UI must display it
  safely.
- **Audit protection:** triggers block normal changes. A table owner or database superuser can
  still disable them, so the application should not connect with such a role in production. The
  role it currently uses was not checked.
- **Secrets and OAuth tokens:** API-06 handles none beyond the login token.

## 12. Error and Edge-Case Behavior

| Case | Expected Behavior |
|---|---|
| Missing input | Missing token: 401. Missing `action`: 422 |
| Malformed input | 422 |
| Zero values | N/A — no numeric input |
| Insufficient data | A card with no matching campaign in the organization returns a null `campaign_name` |
| Duplicate records | A repeated request returns 409; no second audit row |
| Simultaneous requests | Only one status update succeeds; the other gets 409 |
| Database failure | The transaction is rolled back and the error is not converted to a 4xx response |
| Provider or API failure | N/A — no external calls |
| Timeout | No API-06-specific timeout. If the response is lost after commit, a retry returns 409 |
| Cancellation | No undo action. A final status cannot be reversed through this API |

## 13. Testing

### Unit Tests

`tests/test_recommendation_transitions.py` (no database):

- the three allowed moves give the right status
- every other status and action pair is blocked
- final and undefined statuses have no moves

### Integration Tests

`tests/test_recommendation_decisions_api.py` (PostgreSQL):

- each valid move writes exactly one audit row
- an invalid move returns 409 and writes nothing
- another organization's card returns 404
- a failed audit insert rolls back the status change
- audit rows cannot be updated, deleted, or truncated
- a concurrent change returns 409
- an extra body field returns 422

The test cleanup temporarily disables the audit triggers so test users can be deleted. It refuses
to run unless the database name ends in `_test`, and needs a role that owns the table.

Not covered: 401, note trimming and length, and an automated "no external call" check.

### E2E Impact

The UI can call the new endpoint. No end-to-end test was written.

## 14. Verification

Commands executed on 2026-12-03 in a separate cloud workspace, not in the repository:

```bash
python3 -c "import ast; ast.parse(open('test_recommendation_decisions_api.py').read())"
ruff check --isolated --line-length 100 --select E,F,W test_recommendation_decisions_api.py
psql -f <temporary script>   # PostgreSQL 16, simplified stand-in tables
```

Results:

- Syntax check of the integration test file: PASS.
- Basic ruff check (rules E, F, W only, without project config) of that file: PASS. An earlier
  draft checked with default rules reported an import-order warning.
- Stand-in database check: PASS. Triggers refused `UPDATE`, `DELETE`, and `TRUNCATE`; deleting a
  referenced user was refused; the test cleanup method removed the audit row. This did not run
  migration 0015 itself.
- `alembic upgrade head`: NOT RUN — repository not available in that workspace.
- `pytest`: NOT RUN — same reason.
- Project `ruff check` and `mypy --strict`: NOT RUN — same reason.
- CI run or pull request evidence: N/A — none yet.

Commands still to run from the backend folder, against the test database:

```bash
alembic upgrade head
pytest tests/test_recommendation_transitions.py tests/test_recommendation_decisions_api.py -v
ruff check .
mypy --strict sawakli
```

## 15. Known Limitations

- The code is unverified until the commands in section 14 pass.
- The transition rules and optional note are not confirmed by the team lead.
- `needs_review` cards cannot be acted on.
- No endpoint reads audit history.
- No role-based permission for approving.
- `recommendations` has no `updated_at` or `version` column; the concurrency guard compares status.
- A user with audit rows cannot be deleted.
- Downgrading migration 0015 drops the table and all audit history.
- `created_at` in the audit table has a time zone; the AI tables use timestamps without one.
- Test assumptions not yet checked: the `tests.conftest` import path, the `access_token` login key,
  and ORM attribute names on `User` and `OrganizationMember`.
- The `ai_tables.py` docstring says API-05 never writes; it should mention that API-06 updates
  `recommendations.status` through the same handle.

## 16. Follow-Up Tasks

Required to complete API-06:

- `API-06` — task owner — run migration, tests, ruff, and mypy; fix failures; record results
- `API-06` — team lead — confirm transition rules, note policy, and who may approve
- `API-06` — task owner — add the "no external call" test (needs connector module names)

Optional, no task id assigned:

- Audit history endpoint, scoped by organization
- Definition of actions for `needs_review`
- Update of the `ai_tables.py` docstring

## 17. References and Evidence

- Notion task: N/A — link not provided
- Pull request: N/A — not opened or not provided
- Canonical contracts: INT-01 (as referenced by migration 0004); `RecommendationOut` (API-05)
- ADRs: N/A — none identified
- Related technical documentation: migration `0004_ai_layer_tables`
- Test or CI evidence: section 14; no CI evidence yet
