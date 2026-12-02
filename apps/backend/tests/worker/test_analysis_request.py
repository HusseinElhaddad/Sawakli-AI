from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from sawakli.db.models.jobs import Job
from sawakli.shared.enums import JobStatus
from sawakli.worker.orchestration.execute import build_pipeline_request


def _job(
    *,
    campaign_ids: list[str] | None = None,
    created_at: datetime | None = None,
    model_run_id: UUID | None = None,
) -> Job:
    return Job(
        id=uuid4(),
        organization_id=uuid4(),
        campaign_ids=campaign_ids,
        triggered_by_user_id=None,
        status=JobStatus.RUNNING.value,
        priority="LOW",
        created_at=created_at or datetime.now(UTC),
        claimed_at=None,
        retry_count=0,
        max_retries=3,
        next_retry_at=None,
        timeout_seconds=300,
        model_run_id=model_run_id or uuid4(),
    )


def test_build_pipeline_request_uses_all_campaigns_when_selection_is_empty() -> None:
    request = build_pipeline_request(_job(campaign_ids=[]))

    assert request.campaign_ids is None


def test_build_pipeline_request_converts_campaign_selection_to_uuids() -> None:
    campaign_ids = [str(uuid4()), str(uuid4())]
    request = build_pipeline_request(_job(campaign_ids=campaign_ids))

    assert set(request.campaign_ids or ()) == {UUID(value) for value in campaign_ids}


def test_build_pipeline_request_converts_created_at_to_utc_date() -> None:
    created_at = datetime(
        2026,
        11,
        26,
        23,
        30,
        tzinfo=timezone(timedelta(hours=-5)),
    )
    request = build_pipeline_request(_job(created_at=created_at))

    assert request.as_of.isoformat() == "2026-11-27"


def test_build_pipeline_request_treats_naive_database_timestamp_as_utc() -> None:
    request = build_pipeline_request(_job(created_at=datetime(2026, 11, 27, 0, 30)))

    assert request.as_of.isoformat() == "2026-11-27"


def test_build_pipeline_request_requires_reserved_model_run_id() -> None:
    job = _job(model_run_id=None)
    job.model_run_id = None

    with pytest.raises(ValueError, match="reserved model_run_id"):
        build_pipeline_request(job)
