"""QA-05 route classification guard (DoD-1).

Every HTTP route on the FastAPI app must be classified here as tested (its organization
isolation is proven by a QA-05 test) or public (with a reason). A new route that is not
classified fails this test, so cross-organization coverage cannot silently fall behind.

If this test fails on your new route: add one line to ROUTES below. Use "tested" only after
adding the route to a QA-05 isolation test (test_api_isolation.CASES or
test_api_mutations.MUTATIONS); otherwise use "public: <reason>" or "exempt: <reason>".
"""

from __future__ import annotations

from typing import Any

from tests.qa05 import test_api_isolation, test_api_mutations

ROUTES: dict[str, str] = {
    "POST /api/auth/register": "public: creates a new user and organization; no tenant data read",
    "POST /api/auth/login": "public: credential exchange; returns only the caller's own token",
    "GET /health": "public: liveness probe; returns a constant",
    "GET /api/auth/me": "tested",
    "GET /api/orgs/{org}/campaigns": "tested",
    "GET /api/orgs/{org}/campaigns/{campaign_id}": "tested",
    "GET /api/orgs/{org}/campaigns/{campaign_id}/metrics": "tested",
    "GET /api/orgs/{org}/export": "tested",
    "GET /api/ai/status": "tested",
    "GET /api/forecasts": "tested",
    "GET /api/anomalies": "tested",
    "GET /api/recommendations": "tested",
    "GET /api/recommendations/{recommendation_id}/simulations": "tested",
    "GET /api/jobs": "tested",
    "GET /api/jobs/{job_id}/status": "tested",
    "POST /api/analysis/refresh": "tested",
    "POST /api/connectors/setup": "tested",
    "POST /api/connectors/csv/{data_source_id}/upload": "tested",
    "POST /api/recommendations/{recommendation_id}/decision": "tested",
}

# FastAPI's own documentation routes; they expose the schema, never tenant data.
BUILT_IN = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def app_routes() -> tuple[set[str], list[str]]:
    """Return ("METHOD path" for every schema route, names of routes hidden from the schema)."""
    from sawakli.api.main import app

    listed = {
        f"{method.upper()} {path}"
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    hidden: list[str] = []

    def walk(routes: list[Any], included_hidden: bool) -> None:
        for route in routes:
            inner = getattr(route, "original_router", None)
            if inner is not None:
                # FastAPI keeps include_router(..., include_in_schema=False) on the include
                # context, not on each route, so carry it down.
                context = getattr(route, "include_context", None)
                hidden_here = getattr(context, "include_in_schema", True) is False
                walk(list(inner.routes), included_hidden or hidden_here)
                continue
            path = getattr(route, "path", None)
            if path in BUILT_IN:
                continue
            if (
                included_hidden
                or getattr(route, "include_in_schema", True) is False
                or (path is not None and not hasattr(route, "include_in_schema"))
            ):
                hidden.append(f"{sorted(getattr(route, 'methods', []) or [])} {path}")

    walk(list(app.routes), False)
    return listed, hidden


def test_every_route_is_classified() -> None:
    listed, hidden = app_routes()
    unclassified = sorted(listed - set(ROUTES))
    assert not unclassified, (
        "Unclassified route(s): "
        + ", ".join(unclassified)
        + ". Add each to ROUTES in apps/backend/tests/qa05/test_route_inventory.py as "
        "'tested' (and cover it in a QA-05 isolation test) or 'public: <reason>'."
    )
    assert not hidden, (
        f"Route(s) hidden from the OpenAPI schema cannot be classified automatically: {hidden}. "
        "Classify them in ROUTES and extend this guard."
    )


def test_no_stale_or_malformed_classification() -> None:
    listed, _ = app_routes()
    stale = sorted(set(ROUTES) - listed)
    assert not stale, f"ROUTES lists route(s) the app no longer has: {stale}"
    for route, label in ROUTES.items():
        assert label == "tested" or (
            label.split(":", 1)[0] in {"public", "exempt"} and label.split(":", 1)[1].strip()
        ), f"{route}: classification must be 'tested', 'public: <reason>' or 'exempt: <reason>'"


def test_every_tested_route_is_really_covered() -> None:
    covered = test_api_isolation.COVERED_ROUTES | test_api_mutations.COVERED_ROUTES
    tested = {route for route, label in ROUTES.items() if label == "tested"}
    assert tested == covered, (
        f"marked tested but not covered: {sorted(tested - covered)}; "
        f"covered but not marked tested: {sorted(covered - tested)}"
    )
