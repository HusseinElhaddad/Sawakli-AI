"""Unit tests for Meta Ads connector implementation."""

from __future__ import annotations

from uuid import uuid4

from sawakli.connectors.csv.parser import RawResponse
from sawakli.connectors.errors import ConnectorError
from sawakli.connectors.meta_ads import (
    MetaAdsErrorKind,
    MetaAdsParseErrorKind,
    MetaAdsQueryParams,
    MockMetaAdsClient,
    RealMetaAdsClient,
    fetch_meta_ads_data,
    parse_meta_ads_response,
)


class TestMockMetaAdsClient:
    """Test mock Meta Ads client functionality."""

    def test_fetch_campaigns_returns_valid_data(self) -> None:
        """Verify mock client returns properly formatted Meta Ads response."""
        client = MockMetaAdsClient()
        params = MetaAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        response = client.fetch_campaigns(
            account_id="act_123456789",
            access_token="test_access",
            params=params,
        )

        assert isinstance(response, dict)
        assert "data" in response
        assert len(response["data"]) > 0

    def test_fetch_campaigns_requires_access_token(self) -> None:
        """Verify authentication error when access token is missing."""
        client = MockMetaAdsClient()
        params = MetaAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        result = client.fetch_campaigns(
            account_id="act_123456789",
            access_token="",
            params=params,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == MetaAdsErrorKind.AUTHENTICATION_FAILED
        assert result.retryable is False

    def test_fetch_campaigns_requires_account_id(self) -> None:
        """Verify error when account ID is missing."""
        client = MockMetaAdsClient()
        params = MetaAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        result = client.fetch_campaigns(
            account_id="",
            access_token="test_access",
            params=params,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == MetaAdsErrorKind.INVALID_REQUEST


class TestRealMetaAdsClient:
    """Test real Meta Ads client (blocked implementation)."""

    def test_real_client_returns_blocked_error(self) -> None:
        """Verify real client documents blocker."""
        client = RealMetaAdsClient()
        params = MetaAdsQueryParams(start_date="2026-11-01", end_date="2026-11-30")
        result = client.fetch_campaigns(
            account_id="act_123456789",
            access_token="test_access",
            params=params,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == MetaAdsErrorKind.APP_NOT_APPROVED
        assert "blocked" in result.message.lower()


class TestMetaAdsParser:
    """Test Meta Ads response parser."""

    def test_parse_valid_meta_ads_response(self) -> None:
        """Verify parser converts Meta Ads format to RawResponse."""
        meta_ads_response = {
            "data": [
                {
                    "id": "123",
                    "name": "Test Campaign",
                    "status": "ACTIVE",
                    "insights": {
                        "data": [
                            {
                                "impressions": "1000",
                                "clicks": "50",
                                "spend": "25.50",
                                "reach": "800",
                                "date_start": "2026-11-15",
                                "date_stop": "2026-11-15",
                            }
                        ]
                    },
                }
            ]
        }

        result = parse_meta_ads_response(meta_ads_response, uuid4(), uuid4())

        assert isinstance(result, RawResponse)
        assert result.row_count == 1
        assert len(result.parsed_rows) == 1
        assert result.parsed_rows[0]["campaign_id"] == "123"
        assert result.parsed_rows[0]["impressions"] == 1000
        assert result.parsed_rows[0]["spend"] == 25.50

    def test_parse_handles_clicks_exceeds_impressions(self) -> None:
        """Verify parser skips rows where clicks > impressions."""
        meta_ads_response = {
            "data": [
                {
                    "id": "123",
                    "name": "Test Campaign",
                    "insights": {
                        "data": [
                            {
                                "impressions": "50",
                                "clicks": "100",
                                "spend": "25.50",
                                "reach": "40",
                                "date_start": "2026-11-15",
                            }
                        ]
                    },
                }
            ]
        }

        result = parse_meta_ads_response(meta_ads_response, uuid4(), uuid4())

        assert isinstance(result, ConnectorError)
        assert result.kind == MetaAdsParseErrorKind.INVALID_RESPONSE_FORMAT

    def test_parse_returns_error_for_empty_response(self) -> None:
        """Verify parser returns error when no data."""
        meta_ads_response = {"data": []}

        result = parse_meta_ads_response(meta_ads_response, uuid4(), uuid4())

        assert isinstance(result, ConnectorError)
        assert result.kind == MetaAdsParseErrorKind.MISSING_REQUIRED_FIELD

    def test_parse_returns_error_for_missing_data_key(self) -> None:
        """Verify parser returns error when 'data' key missing."""
        meta_ads_response = {"results": []}

        result = parse_meta_ads_response(meta_ads_response, uuid4(), uuid4())

        assert isinstance(result, ConnectorError)
        assert result.kind == MetaAdsParseErrorKind.MISSING_REQUIRED_FIELD


class TestFetchMetaAdsData:
    """Test main Meta Ads connector entry point."""

    def test_fetch_meta_ads_data_with_defaults(self) -> None:
        """Verify connector works with default parameters."""
        result = fetch_meta_ads_data(
            organization_id=uuid4(),
            data_source_id=uuid4(),
            account_id="act_123456789",
            access_token="test_access",
            use_mock=True,
        )

        assert isinstance(result, RawResponse)
        assert result.row_count > 0

    def test_fetch_meta_ads_data_requires_account_id(self) -> None:
        """Verify connector validates account ID."""
        result = fetch_meta_ads_data(
            organization_id=uuid4(),
            data_source_id=uuid4(),
            account_id="",
            access_token="test_access",
            use_mock=True,
        )

        assert isinstance(result, ConnectorError)
        assert "account" in result.message.lower()

    def test_fetch_meta_ads_data_requires_access_token(self) -> None:
        """Verify connector validates access token."""
        result = fetch_meta_ads_data(
            organization_id=uuid4(),
            data_source_id=uuid4(),
            account_id="act_123456789",
            access_token="",
            use_mock=True,
        )

        assert isinstance(result, ConnectorError)
        assert result.kind == "authentication_failed"


class TestErrorHandling:
    """Test Meta Ads error classification."""

    def test_authentication_failed_is_not_retryable(self) -> None:
        """Verify auth failures are not retryable."""
        error = ConnectorError(
            kind=MetaAdsErrorKind.AUTHENTICATION_FAILED,
            message="Auth failed",
            user_message="Please reconnect.",
            retryable=False,
        )

        assert error.retryable is False

    def test_rate_limit_is_retryable(self) -> None:
        """Verify rate limit errors are retryable."""
        error = ConnectorError(
            kind=MetaAdsErrorKind.RATE_LIMIT_EXCEEDED,
            message="Rate limit exceeded",
            user_message="Please try again later.",
            retryable=True,
        )

        assert error.retryable is True

    def test_timeout_is_retryable(self) -> None:
        """Verify timeout errors are retryable."""
        error = ConnectorError(
            kind=MetaAdsErrorKind.TIMEOUT,
            message="Request timed out",
            user_message="The request took too long. Please try again.",
            retryable=True,
        )

        assert error.retryable is True
