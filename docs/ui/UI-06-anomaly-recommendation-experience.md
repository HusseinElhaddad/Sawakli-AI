# UI-06 — Anomaly and Recommendation Experience

## 1. Overview

Displays stored API-05 anomaly alerts and recommendations for the signed-in organization. The populated flow was checked in a browser with synthetic stored outputs.

## 2. Scope

Anomaly alerts and a paginated recommendation center and details. Human decisions and scenario execution are not provided by API-05 and remain out of scope.

## 3. Prerequisites

UI-02 authenticated API client, [API-05](../api/API-05-ai-output-apis.md), and the [AI persistence contract](../contracts/ai-pipeline-and-persistence.md).

## 4. Architecture

React Query calls API-05 via the authenticated proxy. Dashboard and detail query keys include the session organization. API-05 derives organization from the token.

## 5. Step-by-Step Implementation Walkthrough

1. **Alerts:** request paginated anomalies, match the first page of recommendations by source anomaly only when both responses belong to the same run, and display severity and campaign context. The campaign list supplies names when available; otherwise users can browse the recommendation center.
2. **Center:** request paginated recommendations and show problem, the first available evidence item, action, confidence, risk and severity. Nulls are presented as unavailable. Pagination resets when the workspace changes.
3. **Details:** API-05 has no single-recommendation endpoint, so search current-run pages until the ID is found or pages are exhausted. Reject a run change during the search. Display evidence and suggested action.
4. **States:** show processing, no-data, failed and refreshing separately, with explicit refresh and network retry. Refresh checks status; it does not start a job. Tests cover sample API envelopes and pagination behavior.
5. **UI-05 integration:** retain the merged campaign history, forecast and campaign anomaly context; the dashboard links alerts back to the relevant campaign.
6. **Forecast clarity:** show the available dated estimates alongside the chart; connect forecast points with a dashed line and explain that intervening days are not predictions. Keep the detailed values table accessible.
7. **Visual refinement:** charts use compact date labels, consistent spacing and a subtle actual-series fill; recommendation cards group confidence, risk and severity for easier scanning.
8. **Responsive chart:** size the chart and date-label density to the available width, preserving gaps and keyboard inspection without requiring horizontal chart scrolling.

## 6. Inputs

API-05 anomaly and recommendation envelopes and the authenticated session. Decimal values arrive as strings; evidence can be null or JSON.

## 7. Outputs

Organization-scoped alert and recommendation views, including problem, evidence, severity, confidence, risk and action where supplied.

## 8. Rules and Semantics

Unknown or unavailable values are not shown as zero. An anomaly score is not confidence. Only current-run recommendation pages are searchable; a missing ID never substitutes another card. Naive API timestamps represent UTC; alert timestamps with explicit offsets are converted to UTC before display.

## 9. Public Interfaces

Uses `/api/anomalies` and `/api/recommendations` with `limit` and `offset`; the organization is never sent as an API parameter. No shared contract changes.

## 10. Data Ownership

Reads AI outputs and campaign names; writes none. No approve/reject action is presented as live.

## 11. Security

The API derives organization from the bearer token. Client query keys include the organization; the current-run lookup rejects run changes during pagination. Real cross-organization testing remains required.

## 12. Error and Edge-Case Behavior

Loading, processing, no data, failed, refreshing and network errors are distinct. Null evidence, confidence, risk and suggested action show as unavailable. A missing recommendation is not found in the latest analysis.

## 13. Testing

Frontend tests cover API paths, organization-specific caching, pagination and workspace changes, state display, evidence, nullable confidence, timestamps, same-run alert linkage and the merged UI-05 campaign page. Backend isolation requires PostgreSQL.

## 14. Verification

`npm test`: PASS (120 tests). `npm run type-check`, `npm run lint`, and `npm run build`: PASS; lint has one pre-existing mock-service warning. `node scripts/run-contracts.mjs`: PASS (7/7), with documented accepted deviations; see [QA-00](../testing/QA-00-contract-validators-and-integration-harness.md).

Prior API-05 integration evidence: `python -m pytest -p no:cacheprovider tests/unit/api/test_ai_outputs_logic.py tests/integration/api/test_ai_outputs_isolation.py -v`: PASS (11 tests) in an isolated PostgreSQL container. Those isolation tests override organization authentication; they do not independently validate the JWT path. Browser: PASS for synthetic login, dashboard alert, linked recommendation, evidence, action, confidence, risk and recommendation center with the real API and a separate disposable database. The merged campaign page was checked with a real anomaly and empty forecast/history states. This is not comprehensive browser coverage of all states or a test of UI-05's populated charts on this branch.

API-05 PR #40 was merged on 27 November 2026; its reported backend, integration, contracts, frontend and documentation CI checks passed. Those checks are not an end-to-end test of this UI branch.

## 15. Known Limitations

API-05 has no individual recommendation endpoint; details are searched in the current run only. The dashboard links an anomaly to a recommendation when it appears on the first recommendation page of the same run; otherwise it offers a link to browse recommendations. Anomaly records do not contain recommendation evidence, confidence, risk or an action, so those are shown only when provided by a recommendation. Browser checks used synthetic data and did not cover every state or pagination end-to-end. Creating AI analysis jobs and making recommendation decisions remain outside UI-06.

## 16. Follow-Up Tasks

Review the implementation and the latest-run detail and anomaly-linkage limitations before merging.

## 17. References and Evidence

[API-05](../api/API-05-ai-output-apis.md), [AI persistence contract](../contracts/ai-pipeline-and-persistence.md), `tests/contracts/canonical.json`.
