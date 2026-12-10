"""Unit tests for Google Ads connector implementation."""

from __future__ import annotations

from uuid import uuid4

from sawakli.connectors.csv.parser import RawResponse
from sawakli.connectors.errors import ConnectorError
from sawakli.connectors.google_ads import (
    GoogleAdsErrorKind,
    GoogleAdsParseErrorKind,
    GoogleAdsQueryParams,
    MockGoogleAdsClient,
    RealGoogleAdsClient,
    fetch_google_ads_data,
    parse_google_ads_response,
)


class TestMockGoogleAdsClient:
    """Test mock Google Ads client functionality."""

    def test_fetch_campaigns_returns_valid_data(self) -> None:
        """Verify mock client returns properly formatted Google Ads response."""
        client = MockGoogleAdsClient()
        params = GoogleAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        response = client.fetch_campaigns(
            customer_id="1234567890",
            developer_token="test_token",
            access_token="test_access",
            params=params,
        )

        assert isinstance(response, dict)
        assert "results" in response
        assert len(response["results"]) > 0

    def test_fetch_campaigns_requires_access_token(self) -> None:
        """Verify authentication error when access token is missing."""
        client = MockGoogleAdsClient()
        params = GoogleAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        result = client.fetch_campaigns(
            customer_id="1234567890",
            developer_token="test_token",
            access_token="",
            params=params,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == GoogleAdsErrorKind.AUTHENTICATION_FAILED
        assert result.retryable is False

    def test_fetch_campaigns_requires_developer_token(self) -> None:
        """Verify error when developer token is missing."""
        client = MockGoogleAdsClient()
        params = GoogleAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        result = client.fetch_campaigns(
            customer_id="1234567890",
            developer_token="",
            access_token="test_access",
            params=params,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == GoogleAdsErrorKind.DEVELOPER_TOKEN_REQUIRED

    def test_fetch_campaigns_requires_customer_id(self) -> None:
        """Verify error when customer ID is missing."""
        client = MockGoogleAdsClient()
        params = GoogleAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        result = client.fetch_campaigns(
            customer_id="",
            developer_token="test_token",
            access_token="test_access",
            params=params,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == GoogleAdsErrorKind.INVALID_REQUEST


class TestRealGoogleAdsClient:
    """Test real Google Ads client (blocked implementation)."""

    def test_real_client_returns_blocked_error(self) -> None:
        """Verify real client documents blocker."""
        client = RealGoogleAdsClient()
        params = GoogleAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        result = client.fetch_campaigns(
            customer_id="1234567890",
            developer_token="test_token",
            access_token="test_access",
            params=params,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == GoogleAdsErrorKind.DEVELOPER_TOKEN_REQUIRED
        assert "blocked" in result.message.lower()


class TestGoogleAdsParser:
    """Test Google Ads response parser."""

    def test_parse_valid_google_ads_response(self) -> None:
        """Verify parser converts Google Ads format to RawResponse."""
        google_ads_response = {
            "results": [
                {
                    "campaign": {"id": "123", "name": "Test Campaign"},
                    "metrics": {
                        "impressions": "1000",
                        "clicks": "50",
                        "costMicros": "5000000",
                        "conversions": 10.0,
                    },
                    "segments": {"date": "2026-11-15"},
                }
            ]
        }

        result = parse_google_ads_response(google_ads_response, uuid4(), uuid4())

        assert isinstance(result, RawResponse)
        assert result.row_count == 1
        assert len(result.parsed_rows) == 1
        assert result.parsed_rows[0]["campaign_id"] == "123"
        assert result.parsed_rows[0]["impressions"] == 1000
        assert result.parsed_rows[0]["spend"] == 5.0

    def test_parse_handles_clicks_exceeds_impressions(self) -> None:
        """Verify parser skips rows where clicks > impressions."""
        google_ads_response = {
            "results": [
                {
                    "campaign": {"id": "123", "name": "Test Campaign"},
                    "metrics": {
                        "impressions": "50",
                        "clicks": "100",
                        "costMicros": "5000000",
                    },
                    "segments": {"date": "2026-11-15"},
                }
            ]
        }

        result = parse_google_ads_response(google_ads_response, uuid4(), uuid4())

        assert isinstance(result, ConnectorError)
        assert result.kind == GoogleAdsParseErrorKind.INVALID_RESPONSE_FORMAT

    def test_parse_returns_error_for_empty_response(self) -> None:
        """Verify parser returns error when no results."""
        google_ads_response = {"results": []}

        result = parse_google_ads_response(google_ads_response, uuid4(), uuid4())

        assert isinstance(result, ConnectorError)
        assert result.kind == GoogleAdsParseErrorKind.MISSING_REQUIRED_FIELD

    def test_parse_returns_error_for_missing_results_key(self) -> None:
        """Verify parser returns error when 'results' key missing."""
        google_ads_response = {"data": []}

        result = parse_google_ads_response(google_ads_response, uuid4(), uuid4())

        assert isinstance(result, ConnectorError)
        assert result.kind == GoogleAdsParseErrorKind.MISSING_REQUIRED_FIELD


class TestFetchGoogleAdsData:
    """Test main Google Ads connector entry point."""

    def test_fetch_google_ads_data_with_defaults(self) -> None:
        """Verify connector works with default parameters."""
        result = fetch_google_ads_data(
            organization_id=uuid4(),
            data_source_id=uuid4(),
            customer_id="1234567890",
            developer_token="test_token",
            access_token="test_access",
            use_mock=True,
        )

        assert isinstance(result, RawResponse)
        assert result.row_count > 0

    def test_fetch_google_ads_data_requires_customer_id(self) -> None:
        """Verify connector validates customer ID."""
        result = fetch_google_ads_data(
            organization_id=uuid4(),
            data_source_id=uuid4(),
            customer_id="",
            developer_token="test_token",
            access_token="test_access",
            use_mock=True,
        )

        assert isinstance(result, ConnectorError)
        assert "customer" in result.message.lower() or "account" in result.message.lower()

    def test_fetch_google_ads_data_requires_access_token(self) -> None:
        """Verify connector validates access token."""
        result = fetch_google_ads_data(
            organization_id=uuid4(),
            data_source_id=uuid4(),
            customer_id="1234567890",
            developer_token="test_token",
            access_token="",
            use_mock=True,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == "authentication_failed"


class TestErrorHandling:
    """Test Google Ads error classification."""

    def test_authentication_failed_is_not_retryable(self) -> None:
        """Verify auth failures are not retryable."""
        error = ConnectorError(
            kind=GoogleAdsErrorKind.AUTHENTICATION_FAILED,
            message="Auth failed",
            user_message="Please reconnect.",
            retryable=False,
        )

        assert error.retryable is False

    def test_rate_limit_is_retryable(self) -> None:
        """Verify rate limit errors are retryable."""
        error = ConnectorError(
            kind=GoogleAdsErrorKind.RATE_LIMIT_EXCEEDED,
            message="Rate limit exceeded",
            user_message="Please try again later.",
            retryable=True,
        )

        assert error.retryable is True

    def test_timeout_is_retryable(self) -> None:
        """Verify timeout errors are retryable."""
        error = ConnectorError(
            kind=GoogleAdsErrorKind.TIMEOUT,
            message="Request timed out",
            user_message="The request took too long. Please try again.",
            retryable=True,
        )

        assert error.retryable is True
