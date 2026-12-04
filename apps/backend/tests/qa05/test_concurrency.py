"""QA-05 WS4 (DoD-3): retry and dedup hold under concurrency across organizations.

These add what the existing single-organization tests do not cover (API-04 8-way refresh,
WORK-02 claim/dedup/retry, WORK-04 two-worker idempotency, API-06 simulated race):
* 3 organizations x 3 simultaneous refresh clicks plus 2 older LOW jobs, drained by two real
  Worker loops with the real AI pipeline (named for what it proves; QA-03 owns the single happy
  path). The same scenario runs with 10 organizations as the P6 stress measurement in
  `scripts/qa05_measure.py`, outside CI, to keep the Backend job short;
* a transient failure under concurrency is retried and published exactly once;
* real simultaneous approve + reject requests on the same cards, in two organizations at once;
* a job whose campaigns belong to another organization publishes nothing anywhere.
Threads start together on a barrier and every wait has a hard timeout (no deadlock = all
threads finish). Faults are injected by test-only monkeypatches; no application code changes.
"""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.qa05.conftest import (
    OrgWorld,
    collect_outputs,
    drain,
    job_status,
    no_sync_scheduling,
    run_together,
)
from tests.qa05.scenarios import (
    fleet,
    outputs,
    run_fleet_stress,
    scalar,
    worker_loops,
)

CI_ORGANIZATIONS = 3  # agreed at CP1 (cost); the 10-organization stress is P6 in qa05_measure.py
CI_LOW_JOBS = 2
Outputs = tuple[int, int, int, int]


@pytest.fixture(scope="module")
def analysed_pair(api: TestClient) -> Iterator[list[OrgWorld]]:
    """Two organizations with the standard fleet data, each analysed alone by the real Worker.

    Built once for this module (CI time): the reference run, the decision race and the
    foreign-campaign job all use it; none of them changes its output counts."""
    with fleet(api, 2, "pair", analyse=True) as pair:
        yield pair


@pytest.fixture(scope="module")
def reference(analysed_pair: list[OrgWorld]) -> Outputs:
    """Outputs of one solo-processed analysis of the standard fleet data."""
    first, second = analysed_pair
    assert first.job_status == second.job_status == "SUCCESS"
    assert first.run_id is not None and second.run_id is not None
    result = outputs(first.run_id)
    assert all(value > 0 for value in result)  # positive control: a real run produces output
    assert outputs(second.run_id) == result  # same data, same outputs: the reference is stable
    return result


def test_three_orgs_concurrent_refresh_then_two_workers_drain_exactly_once(
    api: TestClient, reference: Outputs
) -> None:
    result = run_fleet_stress(api, high=CI_ORGANIZATIONS, low=CI_LOW_JOBS, reference=reference)
    assert result["jobs"] == CI_ORGANIZATIONS + CI_LOW_JOBS
    assert result["clicks"] == 3 * CI_ORGANIZATIONS
    print(
        f"QA05 drain: {result['jobs']} jobs, {result['workers']} workers, "
        f"{result['drain_seconds']:.1f}s"
    )


def test_transient_failure_under_concurrency_is_retried_and_published_once(
    api: TestClient, reference: Outputs
) -> None:
    from sawakli.ai import pipeline

    with fleet(api, 3, "retry") as worlds, no_sync_scheduling():
        for world in worlds:
            response = api.post("/api/analysis/refresh", json={}, headers=world.headers)
            assert response.status_code == 202
            world.job_id = UUID(response.json()["job_id"])
        victim = worlds[0]
        original_load = pipeline._load
        failures = Counter[UUID]()
        lock = threading.Lock()

        def flaky_load(request: Any) -> Any:
            with lock:
                fail = request.organization_id == victim.org_id and not failures[victim.org_id]
                if fail:
                    failures[victim.org_id] += 1
            if fail:
                raise RuntimeError("QA-05 injected transient failure")
            return original_load(request)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(pipeline, "_load", flaky_load)
            worker_loops({w.job_id for w in worlds})

        assert failures[victim.org_id] == 1  # the fault really fired once
        for world in worlds:
            collect_outputs(world)
            assert world.job_status == "SUCCESS", world.label
            retries = scalar("SELECT retry_count FROM jobs WHERE id=:j", j=world.job_id)
            assert retries == (1 if world is victim else 0), world.label
            assert (
                scalar("SELECT count(*) FROM model_runs WHERE organization_id=:o", o=world.org_id)
                == 1
            )
            assert world.run_id is not None and outputs(world.run_id) == reference


def test_simultaneous_approve_and_reject_in_two_orgs(
    api: TestClient, analysed_pair: list[OrgWorld]
) -> None:
    worlds = analysed_pair
    cards = [(w, rec) for w in worlds for rec in w.recommendation_ids]
    assert len(cards) >= 2  # positive control: both orgs have cards to fight over

    def decide(world: OrgWorld, rec: UUID, action: str) -> Callable[[], Any]:
        return lambda: api.post(
            f"/api/recommendations/{rec}/decision",
            json={"action": action},
            headers=world.headers,
        )

    calls = [decide(w, rec, action) for w, rec in cards for action in ("approve", "reject")]
    responses = run_together(calls)

    for index, (world, rec) in enumerate(cards):
        approve, reject = responses[2 * index], responses[2 * index + 1]
        assert sorted([approve.status_code, reject.status_code]) == [200, 409], (
            approve.text,
            reject.text,
        )
        loser = approve if approve.status_code == 409 else reject
        assert loser.json()["detail"] in {"concurrent_change", "transition_not_allowed"}
        winner_status = "approved" if approve.status_code == 200 else "rejected"
        assert scalar("SELECT status FROM recommendations WHERE id=:r", r=rec) == winner_status
        rows = scalar(
            "SELECT count(*) FROM recommendation_audit_log WHERE "
            "recommendation_id=:r AND organization_id=:o",
            r=rec,
            o=world.org_id,
        )
        assert rows == 1, (world.label, rec, rows)


def test_job_with_another_orgs_campaigns_publishes_nothing(
    analysed_pair: list[OrgWorld],
) -> None:
    owner, victim = analysed_pair
    with no_sync_scheduling():
        # Positive control: both orgs' own analyses succeeded with outputs.
        assert owner.job_status == victim.job_status == "SUCCESS"
        before_victim = outputs(victim.run_id) if victim.run_id else None
        assert before_victim is not None and all(before_victim)

        # Bypass the API (which already answers 422) to prove the Worker/AI boundary itself.
        rogue = uuid4()
        from sawakli.db.session import SessionLocal

        with SessionLocal() as db:
            db.execute(
                sa.text(
                    "INSERT INTO jobs (id, organization_id, campaign_ids, status, priority, "
                    "created_at, job_type) VALUES (:id, :o, CAST(:c AS jsonb), 'PENDING', "
                    "'HIGH', now(), 'ANALYSIS')"
                ),
                {"id": rogue, "o": owner.org_id, "c": f'["{victim.campaign_ids[0]}"]'},
            )
            db.commit()
        drain([rogue])

        assert job_status(rogue) == "FAILED"
        assert scalar("SELECT retry_count FROM jobs WHERE id=:j", j=rogue) == 0  # non-retryable
        rogue_run = scalar("SELECT model_run_id FROM jobs WHERE id=:j", j=rogue)
        if rogue_run is not None:
            assert outputs(rogue_run) == (0, 0, 0, 0)
        assert outputs(victim.run_id) == before_victim  # the victim's data is untouched
        assert (
            scalar("SELECT count(*) FROM model_runs WHERE organization_id=:o", o=victim.org_id) == 1
        )
