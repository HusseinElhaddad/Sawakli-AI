"""QA-05 WS3 (DoD-2): one real analysis job under the Worker's least-privilege bundles.

ADR 0001 §5: the Worker runtime holds worker_role (required now) and ai_layer_role (AI-06 runs
inside the Worker). This drives the real Worker loop (run_once -> claim -> execute_job ->
AI-06 run_pipeline) with every Worker database connection replaced by a disposable restricted
login holding exactly those bundles (FU-09), in the guarded TEST_DATABASE_URL database.

Positive control in the same test: an identical job for another organization, run by the same
loop as the superuser, reaches SUCCESS with AI outputs.

AI-07 predicted gaps here (jobs lock privilege, Worker context). ADR 0001 R2 (Worker
organization context) was deferred by the project lead on 14 Oct 2026, so a failure is recorded
in known-findings.json as known/deferred, not fixed here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.qa05 import known_findings
from tests.qa05.conftest import assert_no_foreign_inflight, restricted_login

TICKS = 4


def _pending_job(db: Session) -> tuple[object, object]:
    from sawakli.db.models.jobs import Job
    from tests.fixtures.ai06 import seed_pipeline_case

    request = seed_pipeline_case(db)
    job = db.get(Job, request.job_id)
    assert job is not None
    job.status, job.model_run_id, job.claimed_at = "PENDING", None, None
    job.created_at = datetime(2026, 1, 21, tzinfo=UTC)
    db.commit()
    return request.organization_id, request.job_id


def _drive(engine: Engine, job_id: object) -> str:
    """Run the real Worker loop with all its connections on `engine`; describe the outcome."""
    from sawakli.ai import pipeline
    from sawakli.worker.jobs import execution_guard
    from sawakli.worker.orchestration import execute
    from sawakli.worker.scheduler import loop as loop_module

    factory = sessionmaker(engine)
    error = "none"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pipeline, "SessionLocal", factory)
        patch.setattr(execute, "SessionLocal", factory)
        patch.setattr(execution_guard, "engine", engine)
        patch.setattr(loop_module, "_last_sync_check", datetime.now(UTC) + timedelta(days=1))
        for _ in range(TICKS):
            try:
                with factory() as db:
                    loop_module.run_once(db)
            except sa.exc.DBAPIError as exc:
                error = f"{type(exc.orig).__name__}/{getattr(exc.orig, 'sqlstate', '?')}"
                break
    return error


def _outcome(admin: Engine, job_id: object) -> tuple[str, int]:
    with admin.connect() as db:
        status, run = db.execute(
            sa.text("SELECT status, model_run_id FROM jobs WHERE id=:id"), {"id": job_id}
        ).one()
        outputs = 0
        if run is not None:
            outputs = int(
                db.scalar(
                    sa.text("SELECT count(*) FROM forecasts WHERE model_run_id=:r"), {"r": run}
                )
                or 0
            )
    return str(status), outputs


def test_analysis_job_completes_under_worker_bundles(admin_engine: Engine) -> None:
    factory = sessionmaker(admin_engine)
    orgs: list[object] = []
    try:
        # Positive control first, as the superuser: same loop, same job shape.
        with factory() as db:
            control_org, control_job = _pending_job(db)
            orgs.append(control_org)
        assert_no_foreign_inflight([control_job], factory)
        assert _drive(admin_engine, control_job) == "none"
        assert _outcome(admin_engine, control_job) == ("SUCCESS", 9)  # 9 forecasts, as WORK-04

        # The restricted job exists only now, so the superuser run above cannot have touched it.
        with factory() as db:
            restricted_org, restricted_job = _pending_job(db)
            orgs.append(restricted_org)
        assert _outcome(admin_engine, restricted_job) == ("PENDING", 0)

        with restricted_login(admin_engine, "worker_role", "ai_layer_role") as worker:
            error = _drive(worker, restricted_job)
        status, forecasts = _outcome(admin_engine, restricted_job)
        observed = f"status={status}; forecasts={forecasts}; error={error}"
        known_findings.check(
            {"check": "worker_least_privilege_run", "bundles": "worker_role+ai_layer_role"},
            correct=(status, forecasts, error) == ("SUCCESS", 9, "none"),
            observed=observed,
        )
    finally:
        with admin_engine.begin() as db:
            for org in orgs:
                db.execute(sa.text("DELETE FROM organizations WHERE id=:o"), {"o": org})
