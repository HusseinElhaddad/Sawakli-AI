"""QA-05 WS1 (DoD-1): writes aimed at another organization are rejected and write nothing.

Each case first performs the same write on the caller's own resource (positive control: it
succeeds and the row count moves), then aims it at the other organization and proves the
documented rejection plus unchanged row counts for the other organization (including no
API-06 audit row).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.qa05 import known_findings
from tests.qa05.conftest import (
    OrgWorld,
    assert_no_leak,
    campaign_csv,
    cancel_inflight_jobs,
    decidable_card,
)


def count(sql: str, **params: object) -> int:
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        return int(db.scalar(sa.text(sql), params) or 0)


def footprint(org: OrgWorld) -> dict[str, int | str]:
    """Everything a stray write into `org` could change."""
    o = org.org_id
    return {
        "jobs": count("SELECT count(*) FROM jobs WHERE organization_id=:o", o=o),
        "data_sources": count("SELECT count(*) FROM data_sources WHERE organization_id=:o", o=o),
        "raw": count(
            "SELECT count(*) FROM raw_api_responses r JOIN data_sources s "
            "ON s.id = r.data_source_id WHERE s.organization_id=:o",
            o=o,
        ),
        "campaigns": count("SELECT count(*) FROM campaigns WHERE organization_id=:o", o=o),
        "metrics": count("SELECT count(*) FROM daily_metrics WHERE organization_id=:o", o=o),
        "audit": count(
            "SELECT count(*) FROM recommendation_audit_log WHERE organization_id=:o", o=o
        ),
        "pending_recs": count(
            "SELECT count(*) FROM recommendations WHERE organization_id=:o AND status='pending'",
            o=o,
        ),
        "source_state": count(
            "SELECT count(*) FROM data_sources WHERE organization_id=:o "
            "AND sync_status='success' AND last_error IS NULL",
            o=o,
        ),
    }


@dataclass(frozen=True)
class Mutation:
    route: str
    call: Callable[[TestClient, OrgWorld, OrgWorld, bool], httpx.Response]
    own_status: int
    own_changes: str  # footprint key that must change for the caller on its own resource
    foreign_status: int | None  # None: the route has no foreign target; check footprint only


def _refresh(c: TestClient, me: OrgWorld, other: OrgWorld, foreign: bool) -> httpx.Response:
    target = other if foreign else me
    return c.post(
        "/api/analysis/refresh",
        json={"campaign_ids": [str(target.campaign_ids[0])]},
        headers=me.headers,
    )


def _upload(c: TestClient, me: OrgWorld, other: OrgWorld, foreign: bool) -> httpx.Response:
    target = other if foreign else me
    return c.post(
        f"/api/connectors/csv/{target.source_id}/upload",
        headers=me.headers,
        files={"file": ("again.csv", campaign_csv([target.campaign_names[0]], days=3), "text/csv")},
    )


def _decide(c: TestClient, me: OrgWorld, other: OrgWorld, foreign: bool) -> httpx.Response:
    if foreign:  # any card of the other organization: must be 404 whatever its state
        card, action = other.recommendation_ids[0], "approve"
    else:
        card, action = decidable_card(me)
    return c.post(
        f"/api/recommendations/{card}/decision", json={"action": action}, headers=me.headers
    )


def _setup(c: TestClient, me: OrgWorld, other: OrgWorld, foreign: bool) -> httpx.Response:
    # No foreign target exists: the org comes only from the token. A body naming another
    # organization must be ignored.
    return c.post(
        "/api/connectors/setup", json={"organization_id": str(other.org_id)}, headers=me.headers
    )


MUTATIONS = [
    Mutation("POST /api/analysis/refresh", _refresh, 202, "jobs", 422),
    Mutation("POST /api/connectors/csv/{data_source_id}/upload", _upload, 200, "raw", 404),
    Mutation("POST /api/recommendations/{recommendation_id}/decision", _decide, 200, "audit", 404),
    Mutation("POST /api/connectors/setup", _setup, 201, "data_sources", None),
]

COVERED_ROUTES = frozenset(m.route for m in MUTATIONS)


@pytest.mark.parametrize("mutation", MUTATIONS, ids=[m.route for m in MUTATIONS])
def test_foreign_write_is_rejected_and_writes_nothing(
    api: TestClient, two_orgs: tuple[OrgWorld, OrgWorld], mutation: Mutation
) -> None:
    me, other = two_orgs
    other_before = footprint(other)
    try:
        # Positive control: the same write on the caller's own resource works and leaves a trace.
        mine_before = footprint(me)
        own = mutation.call(api, me, other, False)
        assert own.status_code == mutation.own_status, own.text
        assert footprint(me)[mutation.own_changes] != mine_before[mutation.own_changes]
        assert_no_leak(own, other)
        assert footprint(other) == other_before

        if mutation.foreign_status is not None:
            foreign = mutation.call(api, me, other, True)
            assert foreign.status_code == mutation.foreign_status, foreign.text
            assert_no_leak(foreign, other)
        assert footprint(other) == other_before
    finally:
        cancel_inflight_jobs(me)  # the shared fixture must not keep this test's refresh job


def test_refresh_with_mixed_own_and_foreign_campaigns_creates_no_job(
    api: TestClient, two_orgs: tuple[OrgWorld, OrgWorld]
) -> None:
    me, other = two_orgs
    jobs_before = (footprint(me)["jobs"], footprint(other)["jobs"])
    response = api.post(
        "/api/analysis/refresh",
        json={"campaign_ids": [str(me.campaign_ids[1]), str(other.campaign_ids[1])]},
        headers=me.headers,
    )
    assert response.status_code == 422, response.text
    assert_no_leak(response, other)
    assert (footprint(me)["jobs"], footprint(other)["jobs"]) == jobs_before

    # No existence oracle: a foreign id is answered exactly like an id that does not exist.
    ghost = uuid4()
    for probe in (other.campaign_ids[1], ghost):
        reply = api.post(
            "/api/analysis/refresh", json={"campaign_ids": [str(probe)]}, headers=me.headers
        )
        assert reply.status_code == 422
        assert reply.json()["detail"].replace(str(probe), "<id>") == (
            "campaign_ids not found for this organization: ['<id>']"
        )


def test_decision_is_recorded_in_execution_logs_per_int01(
    api: TestClient, two_orgs: tuple[OrgWorld, OrgWorld]
) -> None:
    """Contract check. INT-01 v1.1 §1.1 defines execution_logs (user, recommendation, action,
    approval_reference) as the append-only audit trail written by Backend, and the API-06 card's
    DoD says "Immutable execution_logs record user, recommendation, decision and timestamp"."""
    me, _ = two_orgs
    target, action = decidable_card(me)

    def audit_rows() -> int:
        return count(
            "SELECT count(*) FROM recommendation_audit_log WHERE recommendation_id=:r", r=target
        )

    def log_rows() -> int:
        return count(
            "SELECT count(*) FROM execution_logs WHERE recommendation_id=:r AND user_id=:u "
            "AND organization_id=:o",
            r=target,
            u=me.user_id,
            o=me.org_id,
        )

    audit_before, logs_before = audit_rows(), log_rows()
    response = api.post(
        f"/api/recommendations/{target}/decision", json={"action": action}, headers=me.headers
    )
    assert response.status_code == 200, response.text
    audit = audit_rows() - audit_before
    assert audit == 1  # positive control: this decision was recorded somewhere
    logs = log_rows() - logs_before
    known_findings.check(
        {
            "check": "contract",
            "route": "POST /api/recommendations/{recommendation_id}/decision",
            "table": "execution_logs",
        },
        correct=logs == 1,
        observed=f"execution_logs rows={logs}; recommendation_audit_log rows={audit}",
    )


def test_setup_ignores_a_foreign_organization_in_the_body(
    api: TestClient, two_orgs: tuple[OrgWorld, OrgWorld]
) -> None:
    me, other = two_orgs
    response = api.post(
        "/api/connectors/setup", json={"organization_id": str(other.org_id)}, headers=me.headers
    )
    assert response.status_code == 201, response.text
    source = UUID(response.json()["data_source_id"])
    owner = count(
        "SELECT count(*) FROM data_sources WHERE id=:s AND organization_id=:o",
        s=source,
        o=me.org_id,
    )
    assert owner == 1
