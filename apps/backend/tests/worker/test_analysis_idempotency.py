from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.orm import Session

from sawakli.ai import pipeline
from sawakli.ai.contracts import RunStatus
from sawakli.db.models.jobs import Job
from sawakli.db.session import SessionLocal
from sawakli.db.tables import (
    action_simulations_table,
    anomalies_table,
    forecasts_table,
    model_runs_table,
    recommendations_table,
)
from sawakli.shared.enums import JobStatus
from sawakli.worker.scheduler import loop as loop_module
from tests.fixtures.ai06 import seed_pipeline_case


def _counts(db: Session, model_run_id: UUID) -> tuple[int, int, int, int]:
    output_counts = tuple(
        db.scalar(
            sa.select(sa.func.count())
            .select_from(table)
            .where(table.c.model_run_id == model_run_id)
        )
        or 0
        for table in (anomalies_table, forecasts_table, recommendations_table)
    )
    simulation_count = db.scalar(
        sa.select(sa.func.count())
        .select_from(
            action_simulations_table.join(
                recommendations_table,
                action_simulations_table.c.recommendation_id == recommendations_table.c.id,
            )
        )
        .where(recommendations_table.c.model_run_id == model_run_id)
    )
    return (*output_counts, simulation_count or 0)


def _cleanup(db: Session, organization_id: UUID) -> None:
    db.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": organization_id})
    db.commit()


def _prepare_running_job(db: Session, monkeypatch, *, days: int = 21):
    request = seed_pipeline_case(db, days=days)
    job = db.get(Job, request.job_id)
    assert job is not None
    job.model_run_id = None
    job.claimed_at = datetime.now(UTC)
    db.commit()
    monkeypatch.setattr(loop_module, "_last_sync_check", datetime.now(UTC))
    return request, job


def _retry_now(db: Session, job: Job) -> None:
    db.refresh(job)
    job.next_retry_at = datetime.now(UTC)
    db.commit()


def test_retry_then_success_reuses_one_run_and_publishes_once(
    db_session: Session, monkeypatch
) -> None:
    request, job = _prepare_running_job(db_session, monkeypatch)
    original_load = pipeline._load
    attempts = 0

    def fail_once(pipeline_request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("synthetic retryable failure")
        return original_load(pipeline_request)

    monkeypatch.setattr(pipeline, "_load", fail_once)

    try:
        loop_module.run_once(db_session)
        db_session.refresh(job)
        run_id = job.model_run_id
        assert run_id is not None
        assert job.status == JobStatus.PENDING.value
        assert job.retry_count == 1
        assert _counts(db_session, run_id) == (0, 0, 0, 0)

        _retry_now(db_session, job)
        loop_module.run_once(db_session)  # claim the retry
        loop_module.run_once(db_session)  # execute it
        db_session.refresh(job)

        assert job.status == JobStatus.SUCCESS.value
        assert job.model_run_id == run_id
        assert attempts == 2
        outputs = _counts(db_session, run_id)
        assert outputs[0] > 0 and outputs[1] == 9 and outputs[2] > 0
        assert outputs[3] == 3 * outputs[2]
        assert (
            db_session.scalar(
                sa.select(sa.func.count())
                .select_from(model_runs_table)
                .where(model_runs_table.c.id == run_id)
            )
            == 1
        )
    finally:
        _cleanup(db_session, request.organization_id)


def test_crash_replay_finishes_job_without_duplicate_outputs(
    db_session: Session, monkeypatch
) -> None:
    request = seed_pipeline_case(db_session)
    job = db_session.get(Job, request.job_id)
    assert job is not None and job.model_run_id is not None
    monkeypatch.setattr(loop_module, "_last_sync_check", datetime.now(UTC))

    try:
        outcome = pipeline.run_pipeline(request, cancellation=lambda: False)
        assert outcome.status == RunStatus.SUCCESS
        before = _counts(db_session, request.model_run_id)
        assert before[0] > 0 and before[1] == 9 and before[2] > 0

        # The successful AI commit happened, while the Worker status still reflects a crash window.
        assert job.status == JobStatus.RUNNING.value
        loop_module.run_once(db_session)
        db_session.refresh(job)

        assert job.status == JobStatus.SUCCESS.value
        assert job.model_run_id == request.model_run_id
        assert _counts(db_session, request.model_run_id) == before
    finally:
        _cleanup(db_session, request.organization_id)


def test_two_workers_produce_one_run_for_one_pending_analysis(
    db_session: Session, monkeypatch
) -> None:
    request, job = _prepare_running_job(db_session, monkeypatch)
    job.status = JobStatus.PENDING.value
    job.claimed_at = None
    db_session.commit()

    def worker_attempt() -> None:
        with SessionLocal() as worker_db:
            loop_module.run_once(worker_db)

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(lambda _: worker_attempt(), range(2)))

        db_session.refresh(job)
        if job.status == JobStatus.RUNNING.value:
            loop_module.run_once(db_session)
            db_session.refresh(job)
        assert job.status == JobStatus.SUCCESS.value
        assert job.model_run_id is not None
        assert (
            db_session.scalar(
                sa.select(sa.func.count())
                .select_from(model_runs_table)
                .where(model_runs_table.c.id == job.model_run_id)
            )
            == 1
        )
        outputs = _counts(db_session, job.model_run_id)
        assert outputs[0] > 0 and outputs[1] == 9 and outputs[2] > 0
        assert outputs[3] == 3 * outputs[2]
    finally:
        _cleanup(db_session, request.organization_id)


def test_three_retryable_failures_exhaust_attempts_without_outputs(
    db_session: Session,
    monkeypatch,
) -> None:
    request, job = _prepare_running_job(db_session, monkeypatch)
    attempts = 0

    def always_fail(_pipeline_request):
        nonlocal attempts
        attempts += 1
        raise RuntimeError("synthetic retryable failure")

    monkeypatch.setattr(pipeline, "_load", always_fail)

    try:
        for attempt in range(3):
            loop_module.run_once(db_session)
            db_session.refresh(job)
            if attempt < 2:
                assert job.status == JobStatus.PENDING.value
                _retry_now(db_session, job)
                loop_module.run_once(db_session)  # claim the next retry
            else:
                assert job.status == JobStatus.FAILED.value

        assert attempts == 3
        assert job.model_run_id is not None
        assert _counts(db_session, job.model_run_id) == (0, 0, 0, 0)
        assert (
            db_session.scalar(
                sa.select(model_runs_table.c.status).where(
                    model_runs_table.c.id == job.model_run_id
                )
            )
            == "FAILED"
        )
    finally:
        _cleanup(db_session, request.organization_id)
