"""Google Ads API response parser.

Converts Google Ads API responses to RawResponse format,
following the same pattern as GA4 parser for consistency.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ..csv.parser import RawResponse
from ..errors import ConnectorError


class GoogleAdsParseErrorKind(str):
    """Google Ads response parsing error codes."""

    INVALID_RESPONSE_FORMAT = "invalid_response_format"
    MISSING_REQUIRED_FIELD = "missing_required_field"


def parse_google_ads_response(
    api_response: dict[str, Any] | ConnectorError,
    organization_id: UUID,
    data_source_id: UUID,
) -> RawResponse | ConnectorError:
    """Parse Google Ads API response into canonical RawResponse format.

    Follows the same contract as parse_csv_upload and parse_ga4_response:
    - Returns RawResponse for successful parses (some rows may be skipped with warnings)
    - Returns ConnectorError for complete parse failures

    Args:
        api_response: Dict from Google Ads API or ConnectorError from client
        organization_id: Organization scope for tenant isolation
        data_source_id: Data source that owns this data

    Returns:
        RawResponse with parsed rows and warnings, or ConnectorError
    """
    if isinstance(api_response, ConnectorError):
        return api_response

    if not isinstance(api_response, dict):
        return ConnectorError(
            kind=GoogleAdsParseErrorKind.INVALID_RESPONSE_FORMAT,
            message=f"Expected dict from Google Ads API, got {type(api_response).__name__}",
            user_message="Received an invalid response from Google Ads.",
            retryable=False,
        )

    if "results" not in api_response:
        return ConnectorError(
            kind=GoogleAdsParseErrorKind.MISSING_REQUIRED_FIELD,
            message="Google Ads response missing required 'results' field",
            user_message="No campaign data was found in the response.",
            retryable=False,
        )

    results = api_response.get("results", [])
    if not results:
        return ConnectorError(
            kind=GoogleAdsParseErrorKind.MISSING_REQUIRED_FIELD,
            message="Google Ads response contains empty results array",
            user_message="No campaign data was found for this period.",
            retryable=False,
        )

    parsed_rows: list[dict[str, Any]] = []
    parse_warnings: list[str] = []

    for row_number, result in enumerate(results, start=1):
        try:
            parsed_row = _parse_google_ads_row(result, row_number)
            if parsed_row:
                parsed_rows.append(parsed_row)
        except ValueError as e:
            parse_warnings.append(f"Row {row_number}: {str(e)}")
            continue

    if not parsed_rows:
        return ConnectorError(
            kind=GoogleAdsParseErrorKind.INVALID_RESPONSE_FORMAT,
            message="All Google Ads rows failed parsing",
            user_message="The campaign data format was invalid.",
            retryable=False,
        )

    return RawResponse(
        parsed_rows=parsed_rows,
        row_count=len(parsed_rows),
        parse_warnings=parse_warnings,
    )


def _parse_google_ads_row(result: dict[str, Any], row_number: int) -> dict[str, Any] | None:
    """Parse a single Google Ads result into canonical format.

    Google Ads response structure:
    {
        "campaign": {
            "id": "987654321",
            "name": "Summer Sale 2026",
            "status": "ENABLED"
        },
        "metrics": {
            "impressions": "15420",
            "clicks": "523",
            "costMicros": "12500000",
            "conversions": 42.5
        },
        "segments": {
            "date": "2026-11-15"
        }
    }

    Returns dict matching CSV parsed format:
    {
        "date": "2026-11-15",
        "campaign_id": "987654321",
        "campaign_name": "Summer Sale 2026",
        "impressions": 15420,
        "clicks": 523,
        "spend": 12.50,
        "conversions": 42.5
    }
    """
    campaign = result.get("campaign", {})
    metrics = result.get("metrics", {})
    segments = result.get("segments", {})

    if not campaign or not metrics:
        raise ValueError("Missing campaign or metrics data")

    # Extract campaign info
    campaign_id = campaign.get("id")
    campaign_name = campaign.get("name")
    if not campaign_id or not campaign_name:
        raise ValueError("Missing campaign ID or name")

    # Extract date
    date_str = segments.get("date")
    if not date_str:
        raise ValueError("Missing date segment")

    # Extract metrics (convert strings to numbers)
    try:
        impressions = int(metrics.get("impressions", "0"))
        clicks = int(metrics.get("clicks", "0"))
        cost_micros = int(metrics.get("costMicros", "0"))
        conversions = float(metrics.get("conversions", 0))
    except (ValueError, TypeError) as e:
        raise ValueError(f"Invalid metric value: {e}") from None

    # Convert cost from micros to currency (1 million micros = 1 unit)
    spend = cost_micros / 1_000_000

    # Validate constraints
    if clicks > impressions:
        raise ValueError(f"clicks ({clicks}) exceeds impressions ({impressions})")

    return {
        "date": date_str,
        "campaign_id": campaign_id,
        "campaign_name": campaign_name,
        "impressions": impressions,
        "clicks": clicks,
        "spend": spend,
        "conversions": conversions,
    }
