from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from sawakli.ai.contracts import ErrorCode, PipelineOutcome, PipelineRequest, RunStatus
from sawakli.db.models.jobs import Job
from sawakli.db.models.organization import Organization
from sawakli.shared.enums import JobStatus
from sawakli.worker.orchestration.execute import map_pipeline_outcome
from sawakli.worker.scheduler import loop as loop_module


@pytest.fixture
def pipeline_request() -> PipelineRequest:
    return PipelineRequest(
        organization_id=uuid4(),
        job_id=uuid4(),
        model_run_id=uuid4(),
        as_of=date(2026, 11, 27),
    )


@pytest.mark.parametrize(
    ("status", "error_code", "retryable", "expected"),
    [
        (RunStatus.SUCCESS, None, False, JobStatus.SUCCESS),
        (RunStatus.CANCELLED, "cancelled", False, JobStatus.CANCELLED),
        (RunStatus.FAILED, "computation_failed", True, JobStatus.ERROR),
        (RunStatus.FAILED, "invalid_input", False, JobStatus.FAILED),
    ],
)
def test_maps_pipeline_outcomes_to_job_status(
    pipeline_request: PipelineRequest,
    status: RunStatus,
    error_code: ErrorCode | None,
    retryable: bool,
    expected: JobStatus,
) -> None:
    outcome = PipelineOutcome(
        organization_id=pipeline_request.organization_id,
        job_id=pipeline_request.job_id,
        model_run_id=pipeline_request.model_run_id,
        status=status,
        error_code=error_code,
        retryable=retryable,
    )

    assert map_pipeline_outcome(pipeline_request, outcome) == expected


def test_identity_mismatch_maps_to_failed(pipeline_request: PipelineRequest) -> None:
    outcome = PipelineOutcome(
        organization_id=pipeline_request.organization_id,
        job_id=uuid4(),
        model_run_id=pipeline_request.model_run_id,
        status=RunStatus.SUCCESS,
    )

    assert map_pipeline_outcome(pipeline_request, outcome) == JobStatus.FAILED


def test_success_with_no_data_warning_remains_success(pipeline_request: PipelineRequest) -> None:
    outcome = PipelineOutcome(
        organization_id=pipeline_request.organization_id,
        job_id=pipeline_request.job_id,
        model_run_id=pipeline_request.model_run_id,
        status=RunStatus.SUCCESS,
        warnings=("no_data",),
    )

    assert map_pipeline_outcome(pipeline_request, outcome) == JobStatus.SUCCESS


def test_retryable_failure_retries_and_success_finishes_job(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    organization_id = uuid4()
    db_session.add(Organization(id=organization_id, name="WORK-04 mapping"))
    db_session.flush()
    job = Job(
        id=uuid4(),
        organization_id=organization_id,
        campaign_ids=None,
        triggered_by_user_id=None,
        status=JobStatus.RUNNING.value,
        priority="LOW",
        created_at=datetime.now(UTC),
        claimed_at=datetime.now(UTC),
        retry_count=0,
        max_retries=3,
        next_retry_at=None,
        timeout_seconds=300,
        model_run_id=None,
    )
    db_session.add(job)
    db_session.commit()
    monkeypatch.setattr(loop_module, "_last_sync_check", datetime.now(UTC))
    monkeypatch.setattr(loop_module, "execute_job", lambda _: JobStatus.ERROR)

    try:
        loop_module.run_once(db_session)
        db_session.refresh(job)
        assert job.status == JobStatus.PENDING.value
        assert job.retry_count == 1
        assert job.next_retry_at is not None
        retry_delay = (job.next_retry_at - datetime.now(UTC)).total_seconds()
        assert 1.0 <= retry_delay <= 2.1

        job.next_retry_at = datetime.now(UTC)
        db_session.commit()
        loop_module.run_once(db_session)
        db_session.refresh(job)
        assert job.status == JobStatus.RUNNING.value

        monkeypatch.setattr(loop_module, "execute_job", lambda _: JobStatus.SUCCESS)
        loop_module.run_once(db_session)
        db_session.refresh(job)
        assert job.status == JobStatus.SUCCESS.value
    finally:
        db_session.execute(delete(Job).where(Job.organization_id == organization_id))
        db_session.execute(delete(Organization).where(Organization.id == organization_id))
        db_session.commit()
