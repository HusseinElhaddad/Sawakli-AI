"""QA-05 concurrency scenario shared by the CI test and the measurement script.

`run_fleet_stress` creates `high` organizations through the real API, sends 3 simultaneous
refresh clicks per organization, adds `low` older LOW-priority jobs, and drains everything with
`workers` real Worker loops running the real AI pipeline. It asserts every invariant itself, so
the CI test (3 organizations, `tests/qa05/test_concurrency.py`) and the 10-organization stress run
(`scripts/qa05_measure.py`, P6) check exactly the same things.

Works with any httpx-style client: FastAPI's TestClient in CI, `httpx.Client` against a live API
in the measurement script. Database access goes through `SessionLocal` (DATABASE_URL).
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from tests.qa05.conftest import (
    TERMINAL,
    OrgWorld,
    assert_no_foreign_inflight,
    build_org,
    collect_outputs,
    delete_orgs,
    job_status,
    no_sync_scheduling,
    run_together,
)

WORKERS = 2
DRAIN_TIMEOUT = 300.0
CLICKS_PER_ORG = 3


def scalar(sql: str, **params: object) -> Any:
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        return db.scalar(sa.text(sql), params)


def outputs(run_id: UUID) -> tuple[int, int, int, int]:
    """(anomalies, forecasts, recommendations, simulations) for one model run."""
    return (
        int(scalar("SELECT count(*) FROM anomalies WHERE model_run_id=:r", r=run_id)),
        int(scalar("SELECT count(*) FROM forecasts WHERE model_run_id=:r", r=run_id)),
        int(scalar("SELECT count(*) FROM recommendations WHERE model_run_id=:r", r=run_id)),
        int(
            scalar(
                "SELECT count(*) FROM action_simulations s JOIN recommendations r ON "
                "r.id=s.recommendation_id WHERE r.model_run_id=:r",
                r=run_id,
            )
        ),
    )


@contextmanager
def fleet(
    client: Any, count: int, label: str, *, analyse: bool = False
) -> Iterator[list[OrgWorld]]:
    worlds: list[OrgWorld] = []
    try:
        for index in range(count):
            worlds.append(build_org(client, f"{label}{index}", analyse=analyse))
        yield worlds
    finally:
        delete_orgs([w.org_id for w in worlds], [w.user_id for w in worlds])


@contextmanager
def transition_spy() -> Iterator[list[tuple[float, UUID, str, str, str]]]:
    """Record every Worker status transition: (time, job, priority, before, after)."""
    from sawakli.worker.scheduler import loop as loop_module

    original = loop_module._save_transition
    events: list[tuple[float, UUID, str, str, str]] = []
    lock = threading.Lock()

    def spy(db: Any, job: Any, proposed: Any) -> Any:
        before = str(job.status)
        result = original(db, job, proposed)
        with lock:
            events.append((time.monotonic(), job.id, str(job.priority), before, result.value))
        return result

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(loop_module, "_save_transition", spy)
        yield events


def worker_loops(job_ids: set[UUID], *, workers: int = WORKERS) -> None:
    """Run `workers` real Worker loops (own sessions) until every job is terminal."""
    from sawakli.db.session import SessionLocal
    from sawakli.worker.scheduler import loop as loop_module

    assert_no_foreign_inflight(job_ids)
    deadline = time.monotonic() + DRAIN_TIMEOUT
    stop = threading.Event()

    def loop() -> None:
        while time.monotonic() < deadline and not stop.is_set():
            if all(job_status(job) in TERMINAL for job in job_ids):
                return
            with SessionLocal() as db:
                loop_module.run_once(db)
        raise AssertionError("drain deadline reached or stopped")

    run_together([loop] * workers, timeout=DRAIN_TIMEOUT + 30, stop=stop)


def reference_outputs(client: Any) -> tuple[int, int, int, int]:
    """Outputs of one analysis run of the standard fleet data, processed alone."""
    with fleet(client, 1, "ref", analyse=True) as (solo,):
        assert solo.job_status == "SUCCESS" and solo.run_id is not None
        result = outputs(solo.run_id)
    assert all(value > 0 for value in result)  # positive control: a real run produces output
    return result


def run_fleet_stress(
    client: Any,
    *,
    high: int,
    low: int,
    workers: int = WORKERS,
    reference: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Concurrent refresh by `high` orgs + `low` older LOW jobs, drained by `workers` loops.

    `reference` is the output counts of one solo-processed run of the standard fleet data; when
    the caller has none, one is built here. Raises AssertionError on any broken invariant;
    returns timings and counts on success.
    """
    if reference is None:
        reference = reference_outputs(client)
    with (
        fleet(client, high, "high") as highs,
        fleet(client, low, "low") as lows,
        no_sync_scheduling(),
    ):
        # Phase 1: every organization clicks refresh 3 times at once -> one job per organization.
        clickers = [w for w in highs for _ in range(CLICKS_PER_ORG)]
        clicks: list[Callable[[], Any]] = [
            (lambda w=w: client.post("/api/analysis/refresh", json={}, headers=w.headers))
            for w in clickers
        ]
        responses = run_together(clicks)
        assert [r.status_code for r in responses] == [202] * len(clicks)
        by_org: dict[UUID, set[str]] = {}
        for world, response in zip(clickers, responses, strict=True):
            by_org.setdefault(world.org_id, set()).add(response.json()["job_id"])
        assert all(len(job_ids) == 1 for job_ids in by_org.values()), by_org
        for world in highs:
            jobs = scalar(
                "SELECT count(*) FROM jobs WHERE organization_id=:o AND job_type='ANALYSIS'",
                o=world.org_id,
            )
            assert jobs == 1, (world.label, jobs)
            world.job_id = UUID(next(iter(by_org[world.org_id])))

        # Older LOW jobs: if priority were ignored, oldest-first would take them first. They stay
        # on the current UTC day: the pipeline's as_of is the job's UTC creation date, so a job
        # dated yesterday (00:00-01:00 UTC with a plain "1 hour ago") would analyse other data.
        from sawakli.db.session import SessionLocal

        for world in lows:
            world.job_id = uuid4()
            with SessionLocal() as db:
                db.execute(
                    sa.text(
                        "INSERT INTO jobs (id, organization_id, status, priority, created_at, "
                        "job_type) VALUES (:id, :o, 'PENDING', 'LOW', "
                        "GREATEST((now() AT TIME ZONE 'UTC') - interval '1 hour', "
                        "date_trunc('day', now() AT TIME ZONE 'UTC')), 'ANALYSIS')"
                    ),
                    {"id": world.job_id, "o": world.org_id},
                )
                db.commit()

        # Phase 2: the Worker loops drain the queue with the real pipeline.
        all_jobs = {w.job_id for w in (*highs, *lows)}
        started = time.monotonic()
        with transition_spy() as events:
            worker_loops(all_jobs, workers=workers)
        elapsed = time.monotonic() - started

        mine = [e for e in events if e[1] in all_jobs]
        claims = [e for e in mine if e[3] == "PENDING" and e[4] == "RUNNING"]
        finals = [e for e in mine if e[4] in TERMINAL]
        assert Counter(e[1] for e in claims) == Counter(all_jobs)  # each claimed exactly once
        assert Counter(e[1] for e in finals) == Counter(all_jobs)  # each finished exactly once

        # HIGH before LOW: once the first LOW job is claimed, at most (workers - 1) HIGH claims
        # may follow (another worker can skip a row a concurrent claim holds locked).
        order = [e[2] for e in sorted(claims)]
        if low:
            first_low = order.index("LOW")
            assert order[first_low:].count("HIGH") <= workers - 1, order

        for world in (*highs, *lows):
            collect_outputs(world)
            assert world.job_status == "SUCCESS", (world.label, world.job_status)
            assert world.run_id is not None
            runs = scalar(
                "SELECT count(*) FROM model_runs WHERE organization_id=:o", o=world.org_id
            )
            assert runs == 1, (world.label, runs)
            assert outputs(world.run_id) == reference, world.label  # no duplicated rows
    return {
        "organizations": high,
        "low_jobs": low,
        "workers": workers,
        "clicks": len(clicks),
        "jobs": len(all_jobs),
        "drain_seconds": elapsed,
        "reference_outputs": reference,
        "claim_order": order,
    }
