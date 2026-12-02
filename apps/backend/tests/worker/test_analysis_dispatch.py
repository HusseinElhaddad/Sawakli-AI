from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from sawakli.db.models.jobs import Job
from sawakli.db.session import SessionLocal
from sawakli.shared.enums import JobStatus
from sawakli.worker.scheduler import loop as loop_module
from tests.fixtures.ai06 import seed_pipeline_case


def _cleanup(db: Session, organization_id: UUID) -> None:
    db.execute(text("DELETE FROM organizations WHERE id=:id"), {"id": organization_id})
    db.commit()


def test_cancelled_analysis_job_is_not_dispatched_or_reserved(
    db_session: Session,
    monkeypatch,
) -> None:
    request = seed_pipeline_case(db_session, days=0)
    job = db_session.get(Job, request.job_id)
    assert job is not None
    job.model_run_id = None
    job.claimed_at = datetime.now(UTC)
    db_session.commit()
    monkeypatch.setattr(loop_module, "_last_sync_check", datetime.now(UTC))
    get_status = loop_module._get_current_job_status

    def cancel_before_check(db: Session, job_id: UUID) -> JobStatus | None:
        db.execute(
            update(Job)
            .where(
                Job.id == job_id,
                Job.organization_id == request.organization_id,
            )
            .values(status=JobStatus.CANCELLED.value)
        )
        return get_status(db, job_id)

    monkeypatch.setattr(loop_module, "_get_current_job_status", cancel_before_check)
    monkeypatch.setattr(
        loop_module,
        "execute_job",
        lambda _: (_ for _ in ()).throw(AssertionError("cancelled job was dispatched")),
    )

    try:
        loop_module.run_once(db_session)
        db_session.refresh(job)
        assert job.status == JobStatus.CANCELLED.value
        assert job.model_run_id is None
    finally:
        _cleanup(db_session, request.organization_id)


def test_analysis_dispatch_reserves_run_id_once_and_releases_job_lock(
    db_session: Session,
    monkeypatch,
) -> None:
    request = seed_pipeline_case(db_session, days=0)
    job = db_session.get(Job, request.job_id)
    assert job is not None
    job.model_run_id = None
    job.claimed_at = datetime.now(UTC)
    db_session.commit()
    monkeypatch.setattr(loop_module, "_last_sync_check", datetime.now(UTC))
    attempts = 0
    observed_run_ids: list[UUID] = []

    def fake_execute(current_job: Job) -> JobStatus:
        nonlocal attempts
        attempts += 1
        assert current_job.model_run_id is not None
        observed_run_ids.append(current_job.model_run_id)
        with SessionLocal() as contender:
            contender.execute(
                select(Job.id).where(Job.id == current_job.id).with_for_update(nowait=True)
            ).scalar_one()
            contender.rollback()
        return JobStatus.ERROR if attempts == 1 else JobStatus.SUCCESS

    monkeypatch.setattr(loop_module, "execute_job", fake_execute)

    try:
        loop_module.run_once(db_session)
        db_session.refresh(job)
        reserved_run_id = job.model_run_id
        assert reserved_run_id is not None
        assert job.status == JobStatus.PENDING.value
        assert job.retry_count == 1

        job.next_retry_at = datetime.now(UTC)
        db_session.commit()
        loop_module.run_once(db_session)  # Claim the retry.
        loop_module.run_once(db_session)  # Execute it with the reserved run ID.
        db_session.refresh(job)

        assert attempts == 2
        assert observed_run_ids == [reserved_run_id, reserved_run_id]
        assert job.status == JobStatus.SUCCESS.value
    finally:
        _cleanup(db_session, request.organization_id)
