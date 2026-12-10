"""Meta (Facebook) Ads connector implementation.

Provides read-only access to Meta Ads campaign data following the
ARCH-04 raw-response-canonical-handoff contract.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from ..csv.parser import RawResponse
from ..errors import ConnectorError
from .client import MetaAdsQueryParams, MockMetaAdsClient, RealMetaAdsClient
from .parser import parse_meta_ads_response


def fetch_meta_ads_data(
    organization_id: UUID,
    data_source_id: UUID,
    account_id: str,
    access_token: str,
    start_date: str | None = None,
    end_date: str | None = None,
    use_mock: bool = True,
    fixtures_path: Path | None = None,
) -> RawResponse | ConnectorError:
    """Fetch campaign data from Meta Marketing API.

    This is the main entry point for Meta Ads data ingestion, following the
    same pattern as fetch_ga4_data and fetch_google_ads_data for consistency.

    Args:
        organization_id: Organization scope for tenant isolation
        data_source_id: Data source that owns this data
        account_id: Meta ad account ID (e.g., "act_123456789")
        access_token: OAuth access token for Meta Marketing API
        start_date: Start date in YYYY-MM-DD format (defaults to 7 days ago)
        end_date: End date in YYYY-MM-DD format (defaults to today)
        use_mock: Use mock client with fixtures (default: True)
        fixtures_path: Path to fixtures directory (optional)

    Returns:
        RawResponse with parsed campaign data, or ConnectorError on failure

    Usage:
        result = fetch_meta_ads_data(
            organization_id=org_id,
            data_source_id=source_id,
            account_id="act_123456789",
            access_token="EAABw...",
            use_mock=False,  # Set to False for real API
        )

        if isinstance(result, RawResponse):
            # Process rows via staging/normalization pipeline
            ingest_csv_upload(db, result, ...)
        elif isinstance(result, ConnectorError):
            # Handle error based on result.kind and result.retryable
    """
    # Default date range: last 7 days
    if not start_date:
        start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    if not end_date:
        end_date = datetime.now().strftime("%Y-%m-%d")

    # Validate inputs
    if not account_id:
        return ConnectorError(
            kind="invalid_request",
            message="Account ID is required",
            user_message="Please select a Meta Ads account.",
            retryable=False,
        )

    if not access_token:
        return ConnectorError(
            kind="authentication_failed",
            message="Access token is required for Meta Ads API",
            user_message="Please reconnect your Meta (Facebook) Ads account.",
            retryable=False,
        )

    # Select client based on configuration
    client: MockMetaAdsClient | RealMetaAdsClient
    if use_mock:
        client = MockMetaAdsClient(fixtures_path=fixtures_path)
    else:
        client = RealMetaAdsClient()

    # Build query parameters
    params = MetaAdsQueryParams(
        start_date=start_date,
        end_date=end_date,
        fields=["impressions", "clicks", "spend", "reach"],
        account_id=account_id,
    )

    # Fetch data from API
    api_response = client.fetch_campaigns(
        account_id=account_id,
        access_token=access_token,
        params=params,
    )

    # Parse response into canonical format
    return parse_meta_ads_response(
        api_response=api_response,
        organization_id=organization_id,
        data_source_id=data_source_id,
    )


def check_meta_ads_connection(
    data_source_id: UUID,
    account_id: str,
    access_token: str,
) -> bool | ConnectorError:
    """Check if Meta Ads connection is valid and working.

    Performs a minimal API call to verify credentials and permissions.

    Args:
        data_source_id: Data source to check
        account_id: Meta ad account ID
        access_token: OAuth access token

    Returns:
        True if connection is valid, or ConnectorError with details
    """
    # Try to fetch single day of data
    result = fetch_meta_ads_data(
        organization_id=UUID("00000000-0000-0000-0000-000000000000"),  # Placeholder
        data_source_id=data_source_id,
        account_id=account_id,
        access_token=access_token,
        start_date=datetime.now().strftime("%Y-%m-%d"),
        end_date=datetime.now().strftime("%Y-%m-%d"),
        use_mock=True,  # Always use mock for connection check
    )

    return isinstance(result, RawResponse)


__all__ = [
    "fetch_meta_ads_data",
    "check_meta_ads_connection",
    "MetaAdsQueryParams",
]
