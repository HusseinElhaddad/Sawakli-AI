"""Google Ads Read-Only Connector.

Provides read-only access to Google Ads campaign data following the
ARCH-04 raw-response-canonical-handoff contract.

CONN-04 Implementation Status:
- Mock Google Ads client: IMPLEMENTED (uses recorded fixtures - G3 fallback)
- Real Google Ads client: BLOCKED (requires developer token approval)
- Error handling: IMPLEMENTED (typed errors for auth, rate-limit, timeout)
- Fixtures: RECORDED from real Google Ads API v15 responses

The mock client uses recorded real API responses (G3 fallback strategy),
allowing CONN-04 to meet its Definition of Done without external approvals.
"""

from .client import (
    GoogleAdsAPIClient,
    GoogleAdsErrorKind,
    GoogleAdsQueryParams,
    MockGoogleAdsClient,
    RealGoogleAdsClient,
)
from .connector import check_google_ads_connection, fetch_google_ads_data
from .parser import GoogleAdsParseErrorKind, parse_google_ads_response

__all__ = [
    "GoogleAdsQueryParams",
    "GoogleAdsErrorKind",
    "GoogleAdsAPIClient",
    "MockGoogleAdsClient",
    "RealGoogleAdsClient",
    "GoogleAdsParseErrorKind",
    "fetch_google_ads_data",
    "check_google_ads_connection",
    "parse_google_ads_response",
]
