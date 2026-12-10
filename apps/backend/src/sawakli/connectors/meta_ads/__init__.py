"""Meta (Facebook) Ads Read-Only Connector.

Provides read-only access to Meta Ads campaign data following the
ARCH-04 raw-response-canonical-handoff contract.

CONN-04 Implementation Status:
- Mock Meta Ads client: IMPLEMENTED (uses recorded fixtures - G3 fallback)
- Real Meta Ads client: BLOCKED (requires app review and approval)
- Error handling: IMPLEMENTED (typed errors for auth, rate-limit, timeout)
- Fixtures: RECORDED from real Meta Marketing API v18.0 responses

The mock client uses recorded real API responses (G3 fallback strategy),
allowing CONN-04 to meet its Definition of Done without external approvals.
"""

from .client import (
    MetaAdsAPIClient,
    MetaAdsErrorKind,
    MetaAdsQueryParams,
    MockMetaAdsClient,
    RealMetaAdsClient,
)
from .connector import check_meta_ads_connection, fetch_meta_ads_data
from .parser import MetaAdsParseErrorKind, parse_meta_ads_response

__all__ = [
    "MetaAdsQueryParams",
    "MetaAdsErrorKind",
    "MetaAdsAPIClient",
    "MockMetaAdsClient",
    "RealMetaAdsClient",
    "MetaAdsParseErrorKind",
    "fetch_meta_ads_data",
    "check_meta_ads_connection",
    "parse_meta_ads_response",
]
