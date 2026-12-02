import logging
from datetime import UTC
from uuid import UUID

from sqlalchemy import select

from sawakli.ai.contracts import ContractError, PipelineOutcome, PipelineRequest
from sawakli.ai.integration import job_status_for
from sawakli.ai.pipeline import run_pipeline
from sawakli.db.models.jobs import Job
from sawakli.db.session import SessionLocal
from sawakli.shared.enums import JobStatus

logger = logging.getLogger(__name__)


def build_pipeline_request(job: Job) -> PipelineRequest:
    """Build the canonical AI input from a reserved analysis job."""
    if job.model_run_id is None:
        raise ValueError("job must have a reserved model_run_id before pipeline dispatch")

    # The jobs column is TIMESTAMP WITHOUT TIME ZONE and stores UTC wall time.
    created_at = (
        job.created_at.replace(tzinfo=UTC)
        if job.created_at.tzinfo is None
        else job.created_at.astimezone(UTC)
    )

    campaign_ids = (
        tuple(UUID(str(campaign_id)) for campaign_id in job.campaign_ids)
        if job.campaign_ids
        else None
    )

    return PipelineRequest(
        organization_id=job.organization_id,
        job_id=job.id,
        model_run_id=job.model_run_id,
        as_of=created_at.date(),
        campaign_ids=campaign_ids,
    )


def map_pipeline_outcome(request: PipelineRequest, outcome: PipelineOutcome) -> JobStatus:
    """Validate and translate an AI outcome into a Worker-proposed job status."""
    try:
        status = job_status_for(request, outcome)
    except ContractError:
        logger.error("AI pipeline returned an invalid outcome for job %s", request.job_id)
        return JobStatus.FAILED

    if status == JobStatus.FAILED and outcome.retryable:
        return JobStatus.ERROR
    return status


def is_job_cancelled(organization_id: UUID, job_id: UUID) -> bool:
    """Read a committed cancellation using a fresh tenant-scoped database session."""
    with SessionLocal() as db:
        status = db.scalar(
            select(Job.status).where(
                Job.id == job_id,
                Job.organization_id == organization_id,
            )
        )
    return status == JobStatus.CANCELLED.value


def execute_job(job: Job) -> JobStatus:
    """Run the AI pipeline for a reserved job and return its proposed status."""
    # PipelineRequest is the AI input: tenant, job, reserved run, cutoff date, and campaigns.
    request = build_pipeline_request(job)

    # run_pipeline executes AI-06 and returns a PipelineOutcome; its callback checks cancellation
    # at the pipeline's checkpoints using a fresh, tenant-scoped database session.
    outcome = run_pipeline(
        request,
        cancellation=lambda: is_job_cancelled(request.organization_id, request.job_id),
    )

    # Cancellation takes precedence if it arrived as the pipeline returned.
    if is_job_cancelled(request.organization_id, request.job_id):
        return JobStatus.CANCELLED
    else:
        # The mapper uses job_status_for to validate identity and convert the AI status, then
        # maps retryable failures to ERROR. The loop receives this JobStatus and saves it.
        return map_pipeline_outcome(request, outcome)
