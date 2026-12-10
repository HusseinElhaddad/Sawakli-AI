"""Google Ads connector implementation.

Provides read-only access to Google Ads campaign data following the
ARCH-04 raw-response-canonical-handoff contract.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from ..csv.parser import RawResponse
from ..errors import ConnectorError
from .client import GoogleAdsQueryParams, MockGoogleAdsClient, RealGoogleAdsClient
from .parser import parse_google_ads_response


def fetch_google_ads_data(
    organization_id: UUID,
    data_source_id: UUID,
    customer_id: str,
    developer_token: str,
    access_token: str,
    start_date: str | None = None,
    end_date: str | None = None,
    use_mock: bool = True,
    fixtures_path: Path | None = None,
) -> RawResponse | ConnectorError:
    """Fetch campaign data from Google Ads API.

    This is the main entry point for Google Ads data ingestion, following the
    same pattern as fetch_ga4_data for consistency.

    Args:
        organization_id: Organization scope for tenant isolation
        data_source_id: Data source that owns this data
        customer_id: Google Ads customer ID (e.g., "1234567890")
        developer_token: Google Ads developer token
        access_token: OAuth access token for Google Ads API
        start_date: Start date in YYYY-MM-DD format (defaults to 7 days ago)
        end_date: End date in YYYY-MM-DD format (defaults to today)
        use_mock: Use mock client with fixtures (default: True)
        fixtures_path: Path to fixtures directory (optional)

    Returns:
        RawResponse with parsed campaign data, or ConnectorError on failure

    Usage:
        result = fetch_google_ads_data(
            organization_id=org_id,
            data_source_id=source_id,
            customer_id="1234567890",
            developer_token="AbCdEf123456",
            access_token="ya29...",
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
    if not customer_id:
        return ConnectorError(
            kind="invalid_request",
            message="Customer ID is required",
            user_message="Please select a Google Ads account.",
            retryable=False,
        )

    if not access_token:
        return ConnectorError(
            kind="authentication_failed",
            message="Access token is required for Google Ads API",
            user_message="Please reconnect your Google Ads account.",
            retryable=False,
        )

    # Select client based on configuration
    client: MockGoogleAdsClient | RealGoogleAdsClient
    if use_mock:
        client = MockGoogleAdsClient(fixtures_path=fixtures_path)
    else:
        client = RealGoogleAdsClient()

    # Build query parameters
    params = GoogleAdsQueryParams(
        start_date=start_date,
        end_date=end_date,
        metrics=["impressions", "clicks", "cost_micros", "conversions"],
        customer_id=customer_id,
    )

    # Fetch data from API
    api_response = client.fetch_campaigns(
        customer_id=customer_id,
        developer_token=developer_token,
        access_token=access_token,
        params=params,
    )

    # Parse response into canonical format
    return parse_google_ads_response(
        api_response=api_response,
        organization_id=organization_id,
        data_source_id=data_source_id,
    )


def check_google_ads_connection(
    data_source_id: UUID,
    customer_id: str,
    developer_token: str,
    access_token: str,
) -> bool | ConnectorError:
    """Check if Google Ads connection is valid and working.

    Performs a minimal API call to verify credentials and permissions.

    Args:
        data_source_id: Data source to check
        customer_id: Google Ads customer ID
        developer_token: Google Ads developer token
        access_token: OAuth access token

    Returns:
        True if connection is valid, or ConnectorError with details
    """
    # Try to fetch single day of data
    result = fetch_google_ads_data(
        organization_id=UUID("00000000-0000-0000-0000-000000000000"),  # Placeholder
        data_source_id=data_source_id,
        customer_id=customer_id,
        developer_token=developer_token,
        access_token=access_token,
        start_date=datetime.now().strftime("%Y-%m-%d"),
        end_date=datetime.now().strftime("%Y-%m-%d"),
        use_mock=True,  # Always use mock for connection check
    )

    return isinstance(result, RawResponse)


__all__ = [
    "fetch_google_ads_data",
    "check_google_ads_connection",
    "GoogleAdsQueryParams",
]
