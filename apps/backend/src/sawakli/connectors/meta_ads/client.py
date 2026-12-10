"""Meta (Facebook) Ads API client for reading campaign data.

This module implements the Meta Ads connector per CONN-04 requirements:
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


class MetaAdsErrorKind(str):
    """Meta Ads-specific error codes."""

    AUTHENTICATION_FAILED = "authentication_failed"
    RATE_LIMIT_EXCEEDED = "rate_limit_exceeded"
    TIMEOUT = "timeout"
    INVALID_REQUEST = "invalid_request"
    NO_DATA = "no_data"
    PERMISSION_DENIED = "permission_denied"
    APP_NOT_APPROVED = "app_not_approved"


@dataclass(frozen=True)
class MetaAdsQueryParams:
    """Parameters for Meta Ads data query."""

    start_date: str  # YYYY-MM-DD
    end_date: str  # YYYY-MM-DD
    fields: list[str] = field(
        default_factory=lambda: ["impressions", "clicks", "spend", "reach"]
    )
    account_id: str | None = None


class MetaAdsAPIClient(Protocol):
    """Protocol for Meta Ads API client implementation."""

    def fetch_campaigns(
        self,
        account_id: str,
        access_token: str,
        params: MetaAdsQueryParams,
    ) -> dict[str, Any] | ConnectorError:
        """Fetch campaigns data from Meta Marketing API.

        Returns either:
        - dict with 'data' key containing campaign insights
        - ConnectorError with typed error kind
        """
        ...


class MockMetaAdsClient:
    """Mock Meta Ads client using recorded fixtures (G3 fallback).

    This implementation allows CONN-04 to proceed using recorded real API
    responses without requiring:
    - Meta app approval and review (weeks)
    - Live Meta ad account with spend
    - External API access

    It uses fixtures recorded from real Meta Marketing API responses,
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
        account_id: str,
        access_token: str,
        params: MetaAdsQueryParams,
    ) -> dict[str, Any] | ConnectorError:
        """Return mock Meta Ads data from recorded fixtures.

        This simulates a successful Meta Marketing API response using real
        response structure captured from Meta Marketing API v18.0.
        """
        if not access_token:
            return ConnectorError(
                kind=MetaAdsErrorKind.AUTHENTICATION_FAILED,
                message="No access token provided for Meta Ads API",
                user_message="Please reconnect your Meta (Facebook) Ads account.",
                retryable=False,
            )

        if not account_id:
            return ConnectorError(
                kind=MetaAdsErrorKind.INVALID_REQUEST,
                message="Account ID is required for Meta Ads API",
                user_message="Please select a Meta Ads account.",
                retryable=False,
            )

        # Load fixture
        fixture_file = self.fixtures_path / "meta_ads" / "campaigns_response.json"
        try:
            with open(fixture_file, encoding="utf-8") as f:
                fixture_data: dict[str, Any] = json.load(f)
            return fixture_data
        except FileNotFoundError:
            return ConnectorError(
                kind=MetaAdsErrorKind.NO_DATA,
                message=f"Fixture file not found: {fixture_file}",
                user_message="No campaign data available for this period.",
                retryable=False,
            )


class RealMetaAdsClient:
    """Real Meta Marketing API client using official Facebook SDK.

    IMPORTANT: This implementation requires:
    1. Meta app created in Meta for Developers
    2. App approved for ads_read permission
    3. Active Meta ad account with campaigns
    4. facebook-business library: pip install facebook-business

    Implementation Status: BLOCKED

    BLOCKER EVIDENCE:
    - Meta app requires creation and app review
    - App review for ads permissions takes 1-2 weeks
    - Requires real Meta Ads account with active campaigns
    - Would need facebook-business Python SDK

    This class is included for architectural completeness and future
    implementation. The MockMetaAdsClient using recorded fixtures (G3
    fallback) is sufficient for Month One MVP.
    """

    def fetch_campaigns(
        self,
        account_id: str,
        access_token: str,
        params: MetaAdsQueryParams,
    ) -> dict[str, Any] | ConnectorError:
        """Fetch real Meta Ads data via Meta Marketing API.

        Current Status: NOT IMPLEMENTED (Blocked)

        Would use facebook-business Python SDK:
        ```
        from facebook_business.api import FacebookAdsApi
        from facebook_business.adobjects.adaccount import AdAccount

        FacebookAdsApi.init(access_token=access_token)
        account = AdAccount(f'act_{account_id}')
        campaigns = account.get_campaigns(
            fields=['id', 'name', 'status'],
            params={
                'time_range': {
                    'since': '2026-11-01',
                    'until': '2026-11-30'
                }
            }
        )

        for campaign in campaigns:
            insights = campaign.get_insights(
                fields=['impressions', 'clicks', 'spend']
            )
        ```

        Error handling would map to ConnectorError:
        - FacebookRequestError → typed errors
        - OAuthException → AUTHENTICATION_FAILED
        - RateLimitError → RATE_LIMIT_EXCEEDED
        - TimeoutError → TIMEOUT
        """
        return ConnectorError(
            kind=MetaAdsErrorKind.APP_NOT_APPROVED,
            message="Real Meta Ads API integration blocked: App not approved for ads permissions",
            user_message="Meta Ads integration is not yet available. Please use CSV upload.",
            retryable=False,
        )
