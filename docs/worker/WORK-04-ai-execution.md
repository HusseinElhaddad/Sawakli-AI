# WORK-04 — AI Execution

## 1. Overview

WORK-04 connects Worker ANALYSIS jobs to the AI-06 pipeline. The Worker builds a request from the
trusted job row, reserves and reuses a model-run ID, releases row locks during computation, passes
a tenant-scoped cancellation signal, maps the stored AI outcome to a job status, and safely retries
or replays attempts. Implementation is on `feat/work-04` and awaits review and merge.

## 2. Scope

### In Scope

- Construct the canonical pipeline request from a job.
- Reserve one run ID per analysis job and release the job row lock before AI execution.
- Serialize Worker attempts, observe and request in-process job cancellation, and finalize statuses.
- Prove retry, timeout recovery, replay, and duplicate-publication behavior.

### Out of Scope

- AI algorithms and AI output persistence, owned by AI-01 through AI-06.
- An HTTP cancellation endpoint or skipping identical completed analyses through API caching.
- New database tables, job statuses, or AI output schemas.

## 3. Prerequisites

| Task / Contract | Why Required |
|---|---|
| [AI pipeline and persistence contract](../contracts/ai-pipeline-and-persistence.md) | Defines request identity, ownership, output publication, cancellation, replay, and retry semantics. |
| AI-06 pipeline | Supplies `PipelineRequest`, `PipelineOutcome`, and `run_pipeline`. |
| WORK-03 connector sync | Provides the current Worker scheduler baseline. |

ADR 0001 governs runtime boundaries. ADR 0002 remains prepared for affected-owner review; WORK-04
does not change its lifecycle.

## 4. Architecture

The Worker owns job status, run-ID reservation, cancellation control, and retry scheduling. AI-06
owns model-run registration/finalization and atomic output publication. A PostgreSQL session-level
advisory lock keyed by the job ID serializes Worker execution and timeout recovery while the job
row itself remains unlocked during model computation. AI-06 takes the job row lock only for its
short registration, failure finalization, and publication transactions.

```mermaid
sequenceDiagram
    participant W as Worker loop
    participant G as Job execution guard
    participant A as AI-06 pipeline
    participant D as PostgreSQL
    W->>D: Reserve stable model_run_id
    W->>D: Commit and release job row lock
    W->>G: Acquire per-job advisory lock
    W->>A: Request + tenant-scoped cancellation check
    A->>D: Register run, read data, atomically publish/replay
    A->>W: PipelineOutcome
    W->>D: Re-lock job and save mapped status
    W->>G: Release advisory lock
```

Only Worker code in `worker/scheduler/loop.py` changes `jobs.status`. AI-06 never writes that
status.

## 5. Step-by-Step Implementation Walkthrough

### Practical Outcome

An ANALYSIS job now runs the real AI-06 pipeline with its organization, campaign selection, UTC
creation-date cutoff, and cancellation signal. Outputs are published once per reserved run. A
retry keeps that run ID, and a timed-out Worker first checks that no active attempt holds the
execution guard before recovering the job.

### Acceptance Criteria → Steps and Evidence

| Acceptance Criterion | Implementation Step(s) | Verification Evidence / Status |
|---|---|---|
| Worker calls the canonical AI pipeline with organization, campaign and date context and a cancellation signal. | 0.1, 1.1, 1.2 | PASS — full backend suite passed except the two excluded Nour-data tests; see [Verification](#14-verification). |
| AI results map correctly to job statuses. | 2.1 | PASS — mapping and loop retry/status tests passed in the full backend suite. |
| Retry tests prove idempotency and no duplicate AI output. | 1.1, 3.1 | PASS — retry, replay, worker-race, and exhausted-retry tests passed in the full backend suite. |

### Step 0.1 — Build the Pipeline Request

- **What:** Map a `Job` to the typed AI request.
- **Where:** `apps/backend/src/sawakli/worker/orchestration/execute.py`;
  `apps/backend/tests/worker/test_analysis_request.py`.
- **How it works:** Copy organization/job/run IDs, map an empty selection to `None`, convert
  selected IDs to UUIDs, and convert `created_at` to its UTC date. The legacy timestamp column
  stores UTC wall time, so a naive value is assigned UTC before conversion. Reject an unreserved
  run ID.
- **Testing:** Covers all-campaign and selected-campaign requests, UTC date rollover, and missing
  run ID. The executed focused test command and result are listed in [Verification](#14-verification).

### Step 1.1 — Reserve the Run ID and Release Row Locks

- **What:** Give each ANALYSIS job one stable run ID before AI-06 reads or publishes it.
- **Where:** `worker/scheduler/loop.py` and `worker/jobs/execution_guard.py`.
- **How it works:** The loop skips already-cancelled jobs, reserves `model_run_id` only when empty,
  and commits before dispatch. A PostgreSQL advisory lock serializes execution attempts while
  allowing AI-06 to lock the job row. Timeout recovery checks the same guard and reconciles a
  finalized AI outcome before changing the Worker status.
- **Testing:** PostgreSQL tests cover early cancellation, row-lock release, retry ID reuse, and an
  active execution guard preventing timeout retry — PASS; see [Verification](#14-verification).

### Step 1.2 — Call AI-06 with Cancellation

- **What:** Replace the random placeholder with real pipeline execution.
- **Where:** `worker/orchestration/execute.py` and `ai/pipeline.py`.
- **How it works:** `execute_job` builds the request and calls `run_pipeline`. Every AI checkpoint
  reads the job using a fresh `SessionLocal` session and both job ID and organization ID. After
  AI-06 returns, the Worker checks cancellation once more, then returns
  `map_pipeline_outcome`'s status. Exceptions propagate to the Worker cycle handler; the cycle
  rolls back and timeout recovery handles the still-RUNNING job.
- **Testing:** PostgreSQL tests cover seeded output publication, tenant-scoped cancellation, and
  cancellation during loading with no output rows — PASS; see [Verification](#14-verification).

### Step 2.1 — Map Outcomes and Finalize Safely

- **What:** Convert validated AI results into existing Worker statuses.
- **Where:** `map_pipeline_outcome` in `worker/orchestration/execute.py`; status locking and
  persistence in `worker/scheduler/loop.py`.
- **How it works:** `job_status_for` validates identity. A `ContractError` maps to `FAILED`; a
  retryable AI `FAILED` maps to `ERROR`; other outcomes preserve `SUCCESS`, `FAILED`, or
  `CANCELLED`. The loop reacquires the job row with `refresh(..., with_for_update=True)` and writes
  only if it is still `RUNNING`, preserving concurrent cancellation or completion.
- **Testing:** Table-driven mapping tests cover all outcomes and an identity mismatch — PASS.
  Loop retry/backoff and final-success tests — PASS; see [Verification](#14-verification).

### Step 3.1 — Prove Retry and Replay Idempotency

- **What:** Verify that retries, Worker crashes, and competing workers do not create duplicate AI
  output rows.
- **Where:** `apps/backend/tests/worker/test_analysis_idempotency.py` and AI-06's existing
  `persistence.py` publication lock/replay path.
- **How it works:** Tests count model runs and rows in anomalies, forecasts, recommendations, and
  action simulations. A stable `model_run_id` lets AI-06 replay committed SUCCESS; the per-job
  Worker guard prevents a timeout handler from retrying an active attempt.
- **Testing:** Retry-then-success, crash replay, two-worker, exhausted-retry, and mid-run
  cancellation cases — PASS; see [Verification](#14-verification).

## 6. Inputs

| Field / Input | Type | Required | Source | Description |
|---|---|---|---|---|
| `organization_id` | UUID | Yes | `Job.organization_id` | Trusted tenant scope. |
| `id` | UUID | Yes | `Job.id` | Job identity. |
| `model_run_id` | UUID or None | Yes for dispatch | Worker reservation | Allocated once and reused on retry. |
| `created_at` | datetime | Yes | `Job.created_at` | Converted to UTC; date becomes `as_of`. |
| `campaign_ids` | stored UUID strings or None | No | `Job.campaign_ids` | Empty selection means all campaigns. |
| Cancellation check | `Callable[[], bool]` | Yes for pipeline call | Worker callback | Reads committed status by organization and job ID. |

## 7. Outputs

| Field / Output | Type | Nullable | Consumer | Description |
|---|---|---|---|---|
| Pipeline request | `PipelineRequest` | No | AI-06 | Typed, tenant-scoped request. |
| Proposed job status | `JobStatus` | No | Worker loop | `SUCCESS`, `CANCELLED`, `FAILED`, or retry-driving `ERROR`. |
| Persisted AI outputs | Existing AI tables | N/A | API-05 | Written atomically by AI-06, not Worker. |

## 8. Rules and Semantics

Canonical request/outcome and transaction rules are defined in the [AI pipeline and persistence
contract](../contracts/ai-pipeline-and-persistence.md). Worker rules: reserve one run ID per job;
preserve organization scope from the job; use the UTC date of `created_at`; leave an empty campaign
selection as `None`; map retryable AI failures to `ERROR`; and never overwrite a job that is no
longer `RUNNING`. `ERROR` retries use the existing exponential delays of 2 seconds, then 4 seconds;
the third failed attempt becomes `FAILED`.

## 9. Public Interfaces

- `build_pipeline_request(job) -> PipelineRequest`: pure request construction; raises on missing
  run ID or invalid campaign UUID.
- `execute_job(job) -> JobStatus`: synchronous AI-06 execution; returns a proposed status and does
  not write job status. Exceptions from request construction, cancellation reads, AI execution, or
  unexpected mapping failures propagate to the Worker cycle handler.
- `request_job_cancellation(organization_id, job_id) -> JobStatus`: Worker in-process control
  action; locks the tenant's job, cancels `PENDING`/`RUNNING`, and returns existing terminal status.
  Raises `LookupError` if the job is not in that organization. No HTTP endpoint is added.

## 10. Data Ownership

### Reads

- Worker reads organization-scoped job fields and finalized model-run outcomes for timeout
  reconciliation.
- AI-06 reads canonical facts and owns model-run/output persistence.

### Writes

- Worker loop reserves `jobs.model_run_id` and updates `jobs.status` / retry metadata.
- AI-06 writes `model_runs`, forecasts, anomalies, recommendations, and simulations.

### Must Never Read

- Jobs or model runs outside the job's organization scope.
- Credentials, raw provider payloads, or another layer's sensitive data.

### Must Never Write

- AI output rows from Worker orchestration.
- Job status from `execute_job` or AI-06.

## 11. Security

Every job status/cancellation lookup includes both `job_id` and `organization_id`. The organization
is copied from the Worker-owned job row, never accepted from a client through the AI handoff.
Cancellation obtains the same job row lock used by AI publication, so the first committed operation
wins. The execution guard contains no tenant data; its key is a deterministic digest of the job ID.

## 12. Error and Edge-Case Behavior

| Case | Expected Behavior |
|---|---|
| Missing model-run ID at request construction | Raise `ValueError`; loop reserves before dispatch. |
| Invalid AI outcome identity | Log job ID only and return `FAILED`. |
| Retryable AI failure or unexpected pipeline exception | Return `ERROR`; existing backoff applies. |
| Nonretryable AI failure | Return `FAILED`. |
| Cancellation before dispatch | Return `CANCELLED`; do not call AI-06. |
| Cancellation during computation | AI checkpoint returns CANCELLED; no output rows publish. |
| Cancellation after publication wins | Return the completed status; do not overwrite it. |
| Active execution exceeds timeout | Execution guard prevents a second attempt; leave the job RUNNING for its owner. |
| Timeout after worker crash | Reconcile stored outcome; resume only when no active attempt holds the guard. |
| PostgreSQL error | AI-06 returns a retryable storage outcome when possible; otherwise the exception propagates, the Worker cycle rolls back, and timeout recovery handles the still-RUNNING job. |
| Missing or malformed finalized run metadata | Fail closed as `FAILED`; no fabricated outcome. |

## 13. Testing

### Unit Tests

- `test_analysis_request.py`: request field conversion and missing run ID.
- `test_analysis_status_mapping.py`: success, cancelled, retryable/nonretryable failure, and
  identity mismatch mappings.

### Integration Tests

- `test_analysis_dispatch.py`: real pipeline output rows, cancellation scope and race, cancellation
  control action, lock release, run-ID reuse, and active timeout guard.
- `test_analysis_idempotency.py`: retry success, crash replay, two workers, and exhausted retries.

### E2E Impact

NOT RUN — full CSV-to-AI-to-API display remains outside WORK-04; API-05 owns output serving.

## 14. Verification

Commands executed from `apps/backend`:

Environment: Windows, Python 3.12; 30 November 2026.

```text
ruff check . — PASS
ruff format --check . — PASS (200 files already formatted)
mypy src — PASS (103 source files)
pytest --deselect=tests/integration/ai/test_database_loader.py::test_seeded_nour_database_loads_all_campaign_days_in_order --deselect=tests/integration/ai/test_forecasting_integration.py::test_seeded_nour_data_generates_read_only_forecasts_and_evaluations — PASS (573 passed, 2 deselected)
git diff --check — PASS
```

The two deselected tests assume shared Nour demo data and are outside WORK-04 scope, as agreed.

## 15. Known Limitations

- Execution is synchronous; cooperative cancellation takes effect at AI-06 checkpoints.
- The advisory-lock key is a 64-bit digest. A collision can serialize unrelated jobs but cannot
  allow the same job to execute concurrently.
- Exceptions propagate out of `execute_job`; the Worker cycle rolls back and retries later through
  timeout recovery. If PostgreSQL is unavailable, it cannot persist status until the database
  returns.
- Two existing Nour demo-data integration tests were excluded from the suite by explicit scope
  instruction; all selected backend tests passed.

## 16. Follow-Up Tasks

- None for WORK-04 implementation. Independent review and merge remain required. API-05 output
  serving and API caching of completed identical analyses are separate tasks.

## 17. References and Evidence

- Canonical contract: [AI pipeline and persistence](../contracts/ai-pipeline-and-persistence.md).
- AI implementation: [AI-06 pipeline orchestrator](../ai/AI-06-pipeline-orchestrator.md).
- Prior Worker documentation: [WORK-03 connector sync](WORK-03-connector-sync.md).
- Tests: `apps/backend/tests/worker/test_analysis_request.py`,
  `test_analysis_dispatch.py`, `test_analysis_status_mapping.py`, and
  `test_analysis_idempotency.py`.
- Pull request / CI evidence: None yet.
