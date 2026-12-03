# API-08 — Supervisor CSV Export

<!-- Copy to docs/api/API-08-export.md. Status date: 2026-12-03. -->

## 1. Overview

API-08 adds one read-only endpoint that downloads a single CSV report for an organization and a date range. The report is meant for the supervisor and contains three parts: KPI summary, campaign list, and AI insight summary.

It exists so a supervisor can open one file in Excel instead of reading several API responses. It sits in the API layer, reusing the API-02 KPI contract and security helpers, and (when finished) the API-05 stored-insight services.

**Current status:** KPI and campaign blocks are implemented. The AI insights block is **NOT implemented yet** (waiting for the API-05 service files and fixture). See Sections 14–16.

## 2. Scope

### In Scope

- `GET /api/orgs/{org}/export?from=YYYY-MM-DD&to=YYYY-MM-DD` returning one CSV file.
- KPI block: spend, revenue, clicks, impressions, conversions, ctr, cpc, cpa, roas.
- Campaign block: name, platform, status, objective, budget, start_date, end_date.
- Organization scoping from the JWT.
- CSV injection protection and UTF-8 BOM (Arabic text shows correctly in Excel).
- AI insights block (planned, not done; see Section 15).

### Out of Scope

- Other formats (XLSX, PDF, JSON). CSV was chosen once and is the only format.
- Per-campaign totals in the campaigns block (open question INT-01).
- Creating or changing AI runs, recommendations, or metrics (owned by API-05 / worker tasks).
- Writing any data.

## 3. Prerequisites

| Task / Contract | Why Required |
|---|---|
| API-02 (KPI contract) | KPI definitions, `safe_div`, `OrgAuth` / `require_org_match` security style. Needed first. |
| API-05 (stored insights) | Source of the AI insights block. Needed for final acceptance; fixture comes later. |
| WORK-04 | Real AI runs exist only from fixtures or `scripts/ai06_evidence.py` until this is done. |

## 4. Architecture

```text
JWT + query (from, to)
↓
Route (api/routes/export.py)  → auth, org check, date validation
↓
Service (api/services/export.py) → SUM query, campaign list, build_csv
↓
CSV file (report_<from>_<to>.csv)
```

Ownership: the route handles HTTP and security; the service handles reads and CSV building. The AI block (planned) will call API-05 **service functions**, not API-05 HTTP routes.

## 5. Step-by-Step Implementation Walkthrough

### Practical Outcome

A supervisor can download one file for a date range and open it in Excel. It shows total performance, the campaigns, and (later) AI insights, only for their own organization. Cells that cannot be computed are empty, not `0`, so nobody reads a fake zero as real data.

### Acceptance Criteria → Steps and Evidence

| Acceptance Criterion | Implementation Step(s) | Verification Evidence / Status |
|---|---|---|
| One supervisor-ready export format (CSV chosen once) | 3, 4 | Manual Swagger test: endpoint returns the CSV (reported by Ahmed, no logs saved). Unit tests: NOT RUN — results not reported. |
| Contains KPI summary | 2, 3 | Manual Swagger test (above). Unit tests (ratios from sums, empty range): NOT RUN. |
| Contains campaign summary | 2, 3 | Manual Swagger test (above). Unit test (campaign rows): NOT RUN. |
| Contains AI insight summary | 6 | NOT DONE — needs API-05 service files and fixture. |
| Organization scoping | 1, 2 | Design uses JWT org + `apply_org_scope`. Integration tests (own org only, other org never appears, `{org}` mismatch → 404): NOT RUN. |
| API-02 required for final acceptance | 1, 2 | API-02 tests re-run before merge: NOT RUN. |
| API-05 required for final acceptance | 6 | NOT RUN — AI block not implemented. |

### Step 1 — Secure the route

- **What:** Accept the request only for the token's organization.
- **Where:** `src/sawakli/api/routes/export.py`, router prefix `/api/orgs/{org}/export`; `deps.py` (`OrgAuth`, `require_org_match`).
- **How it works:** The organization comes only from the JWT. The `{org}` in the URL is only checked; a mismatch returns 404 "Not found". `from` and `to` are required. `from > to` returns 422.
- **Testing:** Integration tests for 401, 404, 422: NOT RUN. Manual: a 404 seen earlier was only the URL org not matching the token org.

### Step 2 — Read the data

- **What:** Get KPI sums and the campaign list for the organization.
- **Where:** `src/sawakli/api/services/export.py`: `get_kpi_totals(db, organization_id, date_from, date_to)` and `list_org_campaigns(db, organization_id)`. Models `DailyMetric` and `Campaign`.
- **How it works:** One SUM query over `DailyMetric` (spend, revenue, clicks, impressions, conversions) with `coalesce(..., 0)`, scoped by `apply_org_scope`. Results go into `KpiTotals`, a frozen dataclass.
- **Testing:** Unit test for empty range: NOT RUN. Integration test for isolation: NOT RUN.

### Step 3 — Compute KPI ratios

- **What:** Compute ctr, cpc, cpa, roas.
- **Where:** `KpiTotals` properties, using `safe_div` from `api/schemas/metrics.py`.
- **How it works:** Ratios are computed **from the totals**, never by averaging daily ratios. A zero denominator gives `None`, written as an empty cell.
- **Testing:** Unit test "ratios from sums": NOT RUN.

### Step 4 — Build the CSV

- **What:** Turn the data into one CSV text.
- **Where:** `build_csv(date_from, date_to, kpis, campaigns) -> str`, with `safe_text` and `format_number`.
- **How it works:** Report title, `from`, `to` rows first. Then stacked blocks separated by an empty row; each block has a title row and a header row. The file starts with a UTF-8 BOM. Text cells starting with `=`, `+`, `-`, `@`, tab, or CR get a `'` prefix. Numbers are not prefixed.
- **Testing:** Unit tests (injection guard, number format, BOM): NOT RUN.

### Step 5 — Return the file

- **What:** Send the CSV as a download.
- **Where:** `export_route`, response filename `report_<from>_<to>.csv`; `api/main.py` registers the router with `app.include_router(export.router)` (no extra prefix).
- **How it works:** The route calls the service and returns the CSV with a download filename.
- **Testing:** Manual Swagger test: works.

### Step 6 — AI insights block (NOT DONE)

- **What:** Add recommendations from the newest SUCCESS AI run.
- **Where:** Will reuse API-05 service functions (`get_ai_context`, `list_recommendations`, optionally `list_forecasts`, `list_anomalies`) from `api/services/ai_outputs.py`. Real signatures are unknown until the source files are provided.
- **How it works (planned):** Lists are filled only when `state == "ready"`. If the state is `processing`, `no_data`, or `failed`, write the state and warnings as a row, leave insights empty, and still return 200. Never fail the export.
- **Testing:** Fixture-based test: NOT RUN — not written.

### Flow Diagram

```mermaid
flowchart LR
    A["JWT + from/to"] --> B["Route: auth + validation"]
    B --> C["Service: KPI sums + campaigns"]
    C --> D["build_csv"]
    D --> E["report_from_to.csv"]
    F["API-05 insights (planned)"] -.-> D
```

## 6. Inputs

| Field / Input | Type | Required | Source | Description |
|---|---|---|---|---|
| `org` | path string | Yes | URL | Only checked against the token org. Mismatch → 404. |
| `from` | date `YYYY-MM-DD` | Yes | Query | Start of range. |
| `to` | date `YYYY-MM-DD` | Yes | Query | End of range. `from > to` → 422. |
| Authorization | JWT bearer | Yes | Header | Source of the organization id. Missing → 401. |

## 7. Outputs

| Field / Output | Type | Nullable | Consumer | Description |
|---|---|---|---|---|
| CSV file `report_<from>_<to>.csv` | text/csv, UTF-8 with BOM | No | Supervisor (Excel) | Stacked blocks separated by an empty row. |
| KPI block | spend, revenue, clicks, impressions, conversions, ctr, cpc, cpa, roas | ctr, cpc, cpa, roas | Supervisor | Ratios empty when the denominator is 0. |
| Campaign block | name, platform, status, objective, budget, start_date, end_date | status, other cells if null | Supervisor | One row per campaign of the organization. |
| AI insights block | Planned: campaign, problem, suggested_action, confidence, severity, status | Yes | Supervisor | NOT IMPLEMENTED. |

## 8. Rules and Semantics

- **Ratios:** computed from sums (ctr, cpc, cpa, roas via `safe_div`). Never average daily ratios.
- **Missing / zero denominator:** empty cell, never `0`.
- **Empty date range:** 200; sums are zeros; ratio cells empty.
- **Injection guard:** text cells starting with `=`, `+`, `-`, `@`, tab, CR get a `'` prefix.
- **Numbers:** formatted consistently by `format_number`. Decimals from API-05 arrive as strings and must be formatted the same way (planned).
- **Ordering of campaigns:** NOT DOCUMENTED — confirm in `list_org_campaigns` before final merge.
- **Deterministic:** same data and range give the same file.
- Canonical KPI contract: API-02 (link here).

## 9. Public Interfaces

**`GET /api/orgs/{org}/export`**
- Input: path `org`, query `from`, `to`, JWT.
- Output: CSV file.
- Errors: 401 (no/invalid token), 404 "Not found" (org mismatch), 422 (missing/invalid dates, `from > to`).
- Side effects: none.

**Service functions** (internal, used by the route): `get_kpi_totals`, `list_org_campaigns`, `build_csv`, `safe_text`, `format_number`.

**Database:** reads only.

## 10. Data Ownership

### Reads

- `DailyMetric` (SUM of spend, revenue, clicks, impressions, conversions) for the token's organization.
- `Campaign` rows for the token's organization.
- Planned: API-05 stored insights, through API-05 service functions.

### Writes

- None.

### Must Never Read

- Any other organization's rows.
- OAuth tokens or provider credentials.

### Must Never Write

- Any table. The endpoint is read-only.

## 11. Security

- Organization comes only from the JWT; `{org}` is only compared (`require_org_match`).
- `DailyMetric` reads use `apply_org_scope`. (API-05 uses explicit `organization_id` predicates; foreign and unknown ids both give 404.)
- CSV injection guard on all free-text cells (campaign names, AI `problem`, `evidence`, `suggested_action`).
- No secrets or tokens in the output.

## 12. Error and Edge-Case Behavior

| Case | Expected Behavior |
|---|---|
| Missing token | 401. |
| Missing `from` / `to` | 422. |
| Malformed date | 422. |
| `from > to` | 422. |
| `{org}` ≠ token org | 404 "Not found". |
| Empty range / no data | 200; zeros; ratio cells empty. |
| Zero denominator | Empty cell. |
| Text starting with `=`, `+`, `-`, `@`, tab, CR | Prefixed with `'`. |
| Duplicate records | N/A for KPIs: `DailyMetric` PK is `(campaign_id, date)`, so no duplicates per day. |
| AI state not `ready` (planned) | State/warnings row, empty insights, 200. |
| Database failure | NOT TESTED — expected 500 from the framework. |
| Provider/API failure | N/A — the export reads only stored data. |
| Timeout / cancellation | NOT TESTED. |

## 13. Testing

### Unit Tests

`tests/unit/api/test_export_csv.py`: injection guard, number format, ratios from sums, empty range, campaign rows, BOM.

### Integration Tests

`tests/integration/api/test_export_endpoint.py` (file provided; contents not reviewed here). Required coverage: 401 without token; own-org data only; other org's data never appears; `{org}` mismatch → 404; `from > to` → 422; empty range → 200 with zeros. AI block fixture test: NOT WRITTEN.

### E2E Impact

None known. No UI change yet.

## 14. Verification

Commands to run (from `apps/backend/`):

```bash
uv run pytest tests/unit/api/test_export_csv.py -v
uv run pytest tests/integration/api/test_export_endpoint.py -v
uv run ruff check src tests
uv run mypy src tests
```

Results:

- Manual Swagger test of the endpoint: works, returns CSV (reported by Ahmed, 2026-12-03, no logs saved).
- Unit tests: NOT RUN — results not reported.
- Integration tests: NOT RUN — results not reported.
- ruff: NOT RUN — results not reported.
- mypy: NOT RUN — results not reported.
- API-02 tests re-run: NOT RUN.
- API-05 isolation tests on the real Postgres harness: NOT RUN.
- CI run / pull request: NOT AVAILABLE — PR not opened yet.

## 15. Known Limitations

- AI insights block is not implemented.
- Per-campaign totals are not in the campaigns block (INT-01).
- The campaign block lists all organization campaigns (not filtered by date range).
- The whole CSV is built in memory; very large organizations are untested.
- Real AI runs exist only from fixtures or `scripts/ai06_evidence.py` until WORK-04.

## 16. Follow-Up Tasks

- `API-08` (AI block) — Ahmed — needs `api/services/ai_outputs.py`, `api/schemas/ai_outputs.py`, `api/routes/ai_outputs.py` and the API-05 fixture. **Required for acceptance, not optional.**
- `API-02` re-run — Ahmed — before merge.
- `API-05` — Ahmed — register `ai_outputs.router` (check `main.py`) and run isolation tests.
- `INT-01` — owner TBD — decide on per-campaign totals.
- `WORK-04` — owner TBD — real AI runs.

## 17. References and Evidence

- Notion task: API-08 (link TBD)
- Pull request: NOT OPENED
- Canonical contracts: API-02 KPI contract; API-05 stored-insight contract
- ADRs: none referenced
- Related technical documentation: `docs/TASK_DOCUMENTATION_TEMPLATE.md`
- Test or CI evidence: none yet
