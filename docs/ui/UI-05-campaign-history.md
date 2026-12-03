# UI-05 — Campaign History and Forecast

## 1. Overview

Campaign history from API-02 is shown with stored forecasts and campaign-specific anomalies from API-05. The populated flow was checked in a browser with synthetic stored outputs.

## 2. Scope

Campaign daily performance, actual versus forecast for supported metrics, and related anomaly context. AI generation and human decisions are outside scope.

## 3. Prerequisites

UI-02 session and API client, UI-04 campaign route, [API-02](../api/API-02-dashboard-endpoints.md) and [API-05](../api/API-05-ai-output-apis.md).

## 4. Architecture

The detail page uses authenticated API-02 metrics and token-scoped API-05 forecasts and anomalies. The multi-series chart accepts normalized points independent of API shape.

## 5. Step-by-Step Implementation Walkthrough

1. **History:** load the campaign and daily metrics for the signed-in organization and show selectable values. Tests cover error, empty and missing data.
2. **Forecast:** load API-05 forecasts for the selected campaign, convert decimal strings to finite numbers, and compare spend, conversions or ROAS with actual values before and during the forecast period. The accessible table pairs actual and forecast values by date. Forecasts are estimates; empty values are never zero-filled.
3. **Context:** show campaign-filtered anomalies in pages, with processing, no-data, failed, refreshing and retry states. Tests exercise key states and scoping parameters.
4. **Chart interaction:** label the selected metric and date axes, with up to seven evenly spaced date ticks. Hover or keyboard inspection shows values by date in a floating tooltip above and to the right of the selected point where space permits, flipping at chart edges. The daily values table remains available for exact inspection. Forecast lines use a dashed style to distinguish them from actual values.

## 6. Inputs

Campaign ID, session, API-02 daily metrics within UI-04's 365-day window, and API-05 envelopes.

## 7. Outputs

Daily values, actual-versus-forecast charts, and campaign anomaly context.

## 8. Rules and Semantics

Missing dates and null ratios are not zero. Predictions are estimates. The API does not specify a currency. API-05 owns output states and organization selection.

## 9. Public Interfaces

Uses API-02 and API-05 `/api/forecasts` and `/api/anomalies`; no shared contract changes.

## 10. Data Ownership

Reads campaign metrics and AI outputs; writes none.

## 11. Security

Uses the existing session and authenticated client. AI query cache keys include organization and campaign. The API derives organization from the token.

## 12. Error and Edge-Case Behavior

Loading, empty history, processing, no-data, failed, refreshing and network errors are distinct. Missing forecasts and insufficient history are not zero-filled. If campaign history fails, related anomalies still load and the forecast explains why actual comparison is unavailable. Unknown or foreign campaigns remain indistinguishable.

## 13. Testing

Frontend component tests cover history, forecast mapping, processing, campaign context and chart gaps. API-05 backend integration and cross-tenant tests require PostgreSQL.

## 14. Verification

`npm test`: PASS (107 tests). `npm run type-check`, `npm run lint`, and `npm run build`: PASS; lint has one pre-existing mock-service warning. `node scripts/run-contracts.mjs`: PASS (7/7) after the UI union parser's Windows line-ending fix; see [QA-00](../testing/QA-00-contract-validators-and-integration-harness.md).

`python -m pytest -p no:cacheprovider tests/unit/api/test_ai_outputs_logic.py tests/integration/api/test_ai_outputs_isolation.py -v`: PASS (11 tests) in an isolated PostgreSQL container. Those isolation tests override organization authentication; they do not independently validate the JWT path. Browser: PASS for synthetic login, campaign history, stored actual-versus-forecast values with matching dates, a campaign anomaly, and a second campaign without forecasts or anomalies, using the real API and a disposable database. This is not comprehensive browser coverage of all states.

API-05 PR #40 was merged on 27 November 2026; its reported backend, integration, contracts, frontend and documentation CI checks passed. Those checks are not an end-to-end test of this UI branch.

## 15. Known Limitations

Only the most recent 365 calendar days of history are requested; comparison uses up to 30 recorded days before the forecast plus recorded days within its horizon. Forecast confidence intervals are not plotted. Browser checks used synthetic data and predate the chart redesign; the revised layout and tooltip have not been visually verified in a browser. All error, processing and pagination states were not exercised end-to-end.

## 16. Follow-Up Tasks

Review the implementation and complete any additional acceptance checks before merging.

## 17. References and Evidence

[API-02](../api/API-02-dashboard-endpoints.md), [API-05](../api/API-05-ai-output-apis.md), [UI-04](UI-04-dashboard-kpis-and-campaign-table.md).
