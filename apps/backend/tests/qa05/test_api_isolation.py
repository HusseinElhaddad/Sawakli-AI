"""QA-05 WS1 (DoD-1): cross-organization reads are blocked at the API, through the real JWT path.

Each case first proves the viewer sees exactly its own seeded data (positive control: non-empty,
ids match), then that the other organization's ids/URL give the route's documented not-found
response, and that no identifier or name of the other organization appears in any body.
Both directions (alpha viewing bravo, bravo viewing alpha) are checked.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.qa05.conftest import OrgWorld, assert_no_leak

TODAY = datetime.now(UTC).date()
# Ends 2 days after today, so all 21 seeded days stay inside even if a run crosses UTC midnight.
RANGE = {
    "from": (TODAY - timedelta(days=40)).isoformat(),
    "to": (TODAY + timedelta(days=2)).isoformat(),
}


def ids(rows: list[dict[str, object]]) -> set[str]:
    return {str(row["id"]) for row in rows}


@dataclass(frozen=True)
class Case:
    route: str  # "METHOD path-template", exactly as app.openapi() lists it
    own: Callable[[TestClient, OrgWorld], httpx.Response]
    check_own: Callable[[httpx.Response, OrgWorld], None]
    foreign: Callable[[TestClient, OrgWorld, OrgWorld], list[httpx.Response]]
    foreign_status: int | None


def _me(r: httpx.Response, me: OrgWorld) -> None:
    assert r.json()["organization"]["id"] == str(me.org_id)
    assert r.json()["user"]["email"] == me.email


def _campaign_list(r: httpx.Response, me: OrgWorld) -> None:
    assert ids(r.json()) == {str(c) for c in me.campaign_ids}
    assert sorted(row["name"] for row in r.json()) == me.campaign_names


def _campaign_one(r: httpx.Response, me: OrgWorld) -> None:
    assert r.json()["id"] == str(me.campaign_ids[0])


def _metrics(r: httpx.Response, me: OrgWorld) -> None:
    rows = r.json()
    assert len(rows) == 21
    scale = 1 if me.label == "alpha" else 7
    # 20 days at 100 plus a 400 spike, per campaign (hand-calculable).
    assert sum(row["spend"] for row in rows) == pytest.approx((20 * 100 + 400) * scale)


def _export(r: httpx.Response, me: OrgWorld) -> None:
    assert r.headers["content-type"].startswith("text/csv")
    text = r.text
    for name in me.campaign_names:
        assert name in text
    cells = {cell for row in csv.reader(io.StringIO(text)) for cell in row}
    scale = 1 if me.label == "alpha" else 7
    total_spend = 2 * (20 * 100 + 400) * scale
    assert any(
        cell.replace(",", "") in {str(total_spend), f"{total_spend}.00", f"{total_spend}.0"}
        for cell in cells
    ), f"total spend {total_spend} not in export"


def _ai_status(r: httpx.Response, me: OrgWorld) -> None:
    assert r.json()["state"] == "ready"
    assert r.json()["run"]["id"] == str(me.run_id)


def _forecasts(r: httpx.Response, me: OrgWorld) -> None:
    assert ids(r.json()["data"]) == {str(f) for f in me.forecast_ids}


def _anomalies(r: httpx.Response, me: OrgWorld) -> None:
    assert ids(r.json()["data"]) == {str(a) for a in me.anomaly_ids}


def _recommendations(r: httpx.Response, me: OrgWorld) -> None:
    assert ids(r.json()["data"]) == {str(x) for x in me.recommendation_ids}


def _simulations(r: httpx.Response, me: OrgWorld) -> None:
    rows = r.json()["data"]
    assert len(rows) == 3
    assert ids(rows) <= {str(s) for s in me.simulation_ids}
    assert {row["recommendation_id"] for row in rows} == {str(me.recommendation_ids[0])}


def _job_list(r: httpx.Response, me: OrgWorld) -> None:
    # Exactly the organization's jobs as the database has them (the shared fixture may also hold
    # jobs created by other QA-05 modules for this same organization), including the analysed one.
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        own = {
            str(job)
            for job in db.scalars(
                sa.text("SELECT id FROM jobs WHERE organization_id=:o"), {"o": me.org_id}
            )
        }
    assert str(me.job_id) in own
    assert ids(r.json()) == own
    assert {row["organization_id"] for row in r.json()} == {str(me.org_id)}


def _job_status(r: httpx.Response, me: OrgWorld) -> None:
    assert r.json()["job_id"] == str(me.job_id)
    assert r.json()["status"] == "SUCCESS"


def _get(path: str, **params: str) -> Callable[[TestClient, OrgWorld], httpx.Response]:
    return lambda c, me: c.get(path.format(me=me), params=params or None, headers=me.headers)


CASES = [
    Case(
        "GET /api/auth/me",
        _get("/api/auth/me"),
        _me,
        lambda c, me, other: [
            c.get("/api/auth/me", params={"organization_id": str(other.org_id)}, headers=me.headers)
        ],
        None,
    ),
    Case(
        "GET /api/orgs/{org}/campaigns",
        _get("/api/orgs/{me.org_id}/campaigns"),
        _campaign_list,
        lambda c, me, other: [c.get(f"/api/orgs/{other.org_id}/campaigns", headers=me.headers)],
        404,
    ),
    Case(
        "GET /api/orgs/{org}/campaigns/{campaign_id}",
        _get("/api/orgs/{me.org_id}/campaigns/{me.campaign_ids[0]}"),
        _campaign_one,
        lambda c, me, other: [
            c.get(f"/api/orgs/{me.org_id}/campaigns/{other.campaign_ids[0]}", headers=me.headers),
            c.get(
                f"/api/orgs/{other.org_id}/campaigns/{other.campaign_ids[0]}", headers=me.headers
            ),
        ],
        404,
    ),
    Case(
        "GET /api/orgs/{org}/campaigns/{campaign_id}/metrics",
        _get("/api/orgs/{me.org_id}/campaigns/{me.campaign_ids[0]}/metrics", **RANGE),
        _metrics,
        lambda c, me, other: [
            c.get(
                f"/api/orgs/{me.org_id}/campaigns/{other.campaign_ids[0]}/metrics",
                params=RANGE,
                headers=me.headers,
            ),
            c.get(
                f"/api/orgs/{other.org_id}/campaigns/{other.campaign_ids[0]}/metrics",
                params=RANGE,
                headers=me.headers,
            ),
        ],
        404,
    ),
    Case(
        "GET /api/orgs/{org}/export",
        _get("/api/orgs/{me.org_id}/export", **RANGE),
        _export,
        lambda c, me, other: [
            c.get(f"/api/orgs/{other.org_id}/export", params=RANGE, headers=me.headers)
        ],
        404,
    ),
    Case("GET /api/ai/status", _get("/api/ai/status"), _ai_status, lambda c, me, other: [], None),
    Case(
        "GET /api/forecasts",
        _get("/api/forecasts"),
        _forecasts,
        lambda c, me, other: [
            c.get(
                "/api/forecasts",
                params={"campaign_id": str(other.campaign_ids[0])},
                headers=me.headers,
            )
        ],
        404,
    ),
    Case(
        "GET /api/anomalies",
        _get("/api/anomalies"),
        _anomalies,
        lambda c, me, other: [
            c.get(
                "/api/anomalies",
                params={"campaign_id": str(other.campaign_ids[0])},
                headers=me.headers,
            )
        ],
        404,
    ),
    Case(
        "GET /api/recommendations",
        _get("/api/recommendations"),
        _recommendations,
        lambda c, me, other: [
            c.get(
                "/api/recommendations",
                params={"campaign_id": str(other.campaign_ids[0])},
                headers=me.headers,
            )
        ],
        404,
    ),
    Case(
        "GET /api/recommendations/{recommendation_id}/simulations",
        _get("/api/recommendations/{me.recommendation_ids[0]}/simulations"),
        _simulations,
        lambda c, me, other: [
            c.get(
                f"/api/recommendations/{other.recommendation_ids[0]}/simulations",
                headers=me.headers,
            )
        ],
        404,
    ),
    Case(
        "GET /api/jobs",
        _get("/api/jobs"),
        _job_list,
        # The route accepts and ignores ?organization_id; a foreign value must change nothing.
        lambda c, me, other: [
            c.get("/api/jobs", params={"organization_id": str(other.org_id)}, headers=me.headers)
        ],
        None,
    ),
    Case(
        "GET /api/jobs/{job_id}/status",
        _get("/api/jobs/{me.job_id}/status"),
        _job_status,
        lambda c, me, other: [c.get(f"/api/jobs/{other.job_id}/status", headers=me.headers)],
        404,
    ),
]

#: Routes whose isolation this module proves; the route guard requires every protected route here
#: or in test_api_mutations.COVERED_ROUTES.
COVERED_ROUTES = frozenset(case.route for case in CASES)


@pytest.mark.parametrize("viewer", ["alpha", "bravo"])
@pytest.mark.parametrize("case", CASES, ids=[case.route for case in CASES])
def test_owner_sees_exactly_own_data_and_never_the_other_org(
    api: TestClient, two_orgs: tuple[OrgWorld, OrgWorld], case: Case, viewer: str
) -> None:
    me, other = two_orgs if viewer == "alpha" else (two_orgs[1], two_orgs[0])

    own = case.own(api, me)
    assert own.status_code == 200, own.text
    case.check_own(own, me)  # positive control
    assert_no_leak(own, other)

    foreign_responses = case.foreign(api, me, other)
    for response in foreign_responses:
        if case.foreign_status is None:
            assert response.status_code == 200, response.text
            case.check_own(response, me)  # the foreign parameter changed nothing
        else:
            assert response.status_code == case.foreign_status, response.text
        assert_no_leak(response, other)
