"""Meta (Facebook) Ads API response parser.

Converts Meta Marketing API responses to RawResponse format,
following the same pattern as GA4 and Google Ads parsers.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ..csv.parser import RawResponse
from ..errors import ConnectorError


class MetaAdsParseErrorKind(str):
    """Meta Ads response parsing error codes."""

    INVALID_RESPONSE_FORMAT = "invalid_response_format"
    MISSING_REQUIRED_FIELD = "missing_required_field"


def parse_meta_ads_response(
    api_response: dict[str, Any] | ConnectorError,
    organization_id: UUID,
    data_source_id: UUID,
) -> RawResponse | ConnectorError:
    """Parse Meta Ads API response into canonical RawResponse format.

    Follows the same contract as other parsers:
    - Returns RawResponse for successful parses (some rows may be skipped with warnings)
    - Returns ConnectorError for complete parse failures

    Args:
        api_response: Dict from Meta Marketing API or ConnectorError from client
        organization_id: Organization scope for tenant isolation
        data_source_id: Data source that owns this data

    Returns:
        RawResponse with parsed rows and warnings, or ConnectorError
    """
    if isinstance(api_response, ConnectorError):
        return api_response

    if not isinstance(api_response, dict):
        return ConnectorError(
            kind=MetaAdsParseErrorKind.INVALID_RESPONSE_FORMAT,
            message=f"Expected dict from Meta Ads API, got {type(api_response).__name__}",
            user_message="Received an invalid response from Meta Ads.",
            retryable=False,
        )

    if "data" not in api_response:
        return ConnectorError(
            kind=MetaAdsParseErrorKind.MISSING_REQUIRED_FIELD,
            message="Meta Ads response missing required 'data' field",
            user_message="No campaign data was found in the response.",
            retryable=False,
        )

    data = api_response.get("data", [])
    if not data:
        return ConnectorError(
            kind=MetaAdsParseErrorKind.MISSING_REQUIRED_FIELD,
            message="Meta Ads response contains empty data array",
            user_message="No campaign data was found for this period.",
            retryable=False,
        )

    parsed_rows: list[dict[str, Any]] = []
    parse_warnings: list[str] = []

    for row_number, campaign in enumerate(data, start=1):
        try:
            parsed_row = _parse_meta_ads_row(campaign, row_number)
            if parsed_row:
                parsed_rows.append(parsed_row)
        except ValueError as e:
            parse_warnings.append(f"Row {row_number}: {str(e)}")
            continue

    if not parsed_rows:
        return ConnectorError(
            kind=MetaAdsParseErrorKind.INVALID_RESPONSE_FORMAT,
            message="All Meta Ads rows failed parsing",
            user_message="The campaign data format was invalid.",
            retryable=False,
        )

    return RawResponse(
        parsed_rows=parsed_rows,
        row_count=len(parsed_rows),
        parse_warnings=parse_warnings,
    )


def _parse_meta_ads_row(campaign: dict[str, Any], row_number: int) -> dict[str, Any] | None:
    """Parse a single Meta Ads campaign into canonical format.

    Meta Ads response structure:
    {
        "id": "23851234567890",
        "name": "Holiday Campaign 2026",
        "status": "ACTIVE",
        "insights": {
            "data": [
                {
                    "impressions": "25340",
                    "clicks": "876",
                    "spend": "45.50",
                    "reach": "18420",
                    "date_start": "2026-11-15",
                    "date_stop": "2026-11-15"
                }
            ]
        }
    }

    Returns dict matching CSV parsed format:
    {
        "date": "2026-11-15",
        "campaign_id": "23851234567890",
        "campaign_name": "Holiday Campaign 2026",
        "impressions": 25340,
        "clicks": 876,
        "spend": 45.50,
        "reach": 18420
    }
    """
    # Extract campaign info
    campaign_id = campaign.get("id")
    campaign_name = campaign.get("name")
    if not campaign_id or not campaign_name:
        raise ValueError("Missing campaign ID or name")

    # Extract insights
    insights = campaign.get("insights", {})
    if not insights or "data" not in insights:
        raise ValueError("Missing insights data")

    insights_data = insights.get("data", [])
    if not insights_data:
        raise ValueError("Empty insights data array")

    # Get first insight record
    insight = insights_data[0]

    # Extract date
    date_start = insight.get("date_start")
    if not date_start:
        raise ValueError("Missing date_start in insights")

    # Extract metrics (convert strings to numbers)
    try:
        impressions = int(insight.get("impressions", "0"))
        clicks = int(insight.get("clicks", "0"))
        spend = float(insight.get("spend", "0.0"))
        reach = int(insight.get("reach", "0"))
    except (ValueError, TypeError) as e:
        raise ValueError(f"Invalid metric value: {e}") from None

    # Validate constraints
    if clicks > impressions:
        raise ValueError(f"clicks ({clicks}) exceeds impressions ({impressions})")

    if reach > impressions:
        raise ValueError(f"reach ({reach}) exceeds impressions ({impressions})")

    return {
        "date": date_start,
        "campaign_id": campaign_id,
        "campaign_name": campaign_name,
        "impressions": impressions,
        "clicks": clicks,
        "spend": spend,
        "reach": reach,
    }
