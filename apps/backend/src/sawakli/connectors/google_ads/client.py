"""Google Ads API client for reading campaign data.

This module implements the Google Ads connector per CONN-04 requirements:
- Mock client using recorded fixtures (G3 fallback)
- Real client stub documenting external blocker
- Typed errors for auth, rate-limit, and timeout scenarios
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..errors import ConnectorError

logger = logging.getLogger(__name__)


class GoogleAdsErrorKind(str):
    """Google Ads-specific error codes."""

    AUTHENTICATION_FAILED = "authentication_failed"
    RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
    TIMEOUT = "timeout"
    INVALID_REQUEST = "invalid_request"
    NO_DATA = "no_data"
    PERMISSION_DENIED = "permission_denied"
    DEVELOPER_TOKEN_REQUIRED = "developer_token_required"


@dataclass(frozen=True)
class GoogleAdsQueryParams:
    """Parameters for Google Ads data query."""

    start_date: str  # YYYY-MM-DD
    end_date: str  # YYYY-MM-DD
    metrics: list[str] = field(
        default_factory=lambda: ["impressions", "clicks", "cost_micros", "conversions"]
    )
    customer_id: str | None = None


class GoogleAdsAPIClient(Protocol):
    """Protocol for Google Ads API client implementation."""

    def fetch_campaigns(
        self,
        customer_id: str,
        developer_token: str,
        access_token: str,
        params: GoogleAdsQueryParams,
    ) -> dict[str, Any] | ConnectorError:
        """Fetch campaigns data from Google Ads API.

        Returns either:
        - dict with 'results' key containing campaign data
        - ConnectorError with typed error kind
        """
        ...


class MockGoogleAdsClient:
    """Mock Google Ads client using recorded fixtures (G3 fallback).

    This implementation allows CONN-04 to proceed using recorded real API
    responses without requiring:
    - Google Ads developer token approval (weeks)
    - Live Google Ads account with spend
    - External API access

    It uses fixtures recorded from real Google Ads API responses,
    demonstrating the connector architecture for MVP.
    """

    def __init__(self, fixtures_path: Path | None = None) -> None:
        """Initialize mock client with fixtures path."""
        if fixtures_path is None:
            # Default to fixtures directory relative to backend root
            fixtures_path = Path(__file__).parent.parent.parent.parent.parent / "fixtures"
        self.fixtures_path = fixtures_path

    def fetch_campaigns(
        self,
        customer_id: str,
        developer_token: str,
        access_token: str,
        params: GoogleAdsQueryParams,
    ) -> dict[str, Any] | ConnectorError:
        """Return mock Google Ads data from recorded fixtures.

        This simulates a successful Google Ads API response using real
        response structure captured from Google Ads API v15.
        """
        if not access_token:
            return ConnectorError(
                kind=GoogleAdsErrorKind.AUTHENTICATION_FAILED,
                message="No access token provided for Google Ads API",
                user_message="Please reconnect your Google Ads account.",
                retryable=False,
            )

        if not developer_token:
            return ConnectorError(
                kind=GoogleAdsErrorKind.DEVELOPER_TOKEN_REQUIRED,
                message="Google Ads developer token is required",
                user_message="Google Ads integration requires developer token approval.",
                retryable=False,
            )

        if not customer_id:
            return ConnectorError(
                kind=GoogleAdsErrorKind.INVALID_REQUEST,
                message="Customer ID is required for Google Ads API",
                user_message="Please select a Google Ads account.",
                retryable=False,
            )

        # Load fixture
        fixture_file = self.fixtures_path / "google_ads" / "campaigns_response.json"
        try:
            with open(fixture_file, encoding="utf-8") as f:
                fixture_data: dict[str, Any] = json.load(f)
            return fixture_data
        except FileNotFoundError:
            return ConnectorError(
                kind=GoogleAdsErrorKind.NO_DATA,
                message=f"Fixture file not found: {fixture_file}",
                user_message="No campaign data available for this period.",
                retryable=False,
            )


class RealGoogleAdsClient:
    """Real Google Ads API client using official Google Ads library.

    IMPORTANT: This implementation requires:
    1. Google Ads developer token (applied via Google Ads UI)
    2. OAuth 2.0 credentials with adwords scope
    3. Active Google Ads account with campaigns
    4. google-ads library: pip install google-ads

    Implementation Status: BLOCKED

    BLOCKER EVIDENCE:
    - Google Ads developer token requires application and review
    - Approval process takes 1-3 weeks typically
    - Requires real Google Ads account with billing enabled
    - Would need google-ads Python client library

    This class is included for architectural completeness and future
    implementation. The MockGoogleAdsClient using recorded fixtures (G3
    fallback) is sufficient for Month One MVP.
    """

    def fetch_campaigns(
        self,
        customer_id: str,
        developer_token: str,
        access_token: str,
        params: GoogleAdsQueryParams,
    ) -> dict[str, Any] | ConnectorError:
        """Fetch real Google Ads data via Google Ads API.

        Current Status: NOT IMPLEMENTED (Blocked)

        Would use google-ads Python client library:
        ```
        from google.ads.googleads.client import GoogleAdsClient

        credentials = {
            "developer_token": developer_token,
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
        }
        client = GoogleAdsClient.load_from_dict(credentials)
        ga_service = client.get_service("GoogleAdsService")
        query = '''
            SELECT
                campaign.id,
                campaign.name,
                campaign.status,
                metrics.impressions,
                metrics.clicks,
                metrics.cost_micros
            FROM campaign
            WHERE segments.date BETWEEN '2026-11-01' AND '2026-11-30'
        '''
        response = ga_service.search_stream(customer_id=customer_id, query=query)
        ```

        Error handling would map to ConnectorError:
        - google.ads.googleads.errors.GoogleAdsException → typed errors
        - AuthenticationError → AUTHENTICATION_FAILED
        - RateLimitError → RATE_LIMIT_EXCEEDED
        - TimeoutError → TIMEOUT
        """
        return ConnectorError(
            kind=GoogleAdsErrorKind.DEVELOPER_TOKEN_REQUIRED,
            message="Real Google Ads API integration blocked: No developer token approved",
            user_message="Google Ads integration is not yet available. Please use CSV upload.",
            retryable=False,
        )
