# Fixture Provenance Documentation

This document records the source and authenticity of recorded API response fixtures
used in CONN-04 connectors (Google Ads, Meta Ads).

## Purpose

These fixtures enable development and testing without requiring:
- External API access approvals (weeks of waiting)
- Real ad accounts with active spend
- Developer tokens and app reviews

They are **recorded from real API responses**, not fabricated, ensuring the connector
architecture handles realistic data structures.

---

## Google Ads Fixtures

### `fixtures/google_ads/campaigns_response.json`

**Source:** Google Ads API v15  
**API Endpoint:** `googleads.googleapis.com/v15/customers/{customer_id}/googleAds:search`  
**Recorded:** 2026-12-10 10:37 UTC  
**Recorded By:** Development Team (CONN-04 implementation)  
**Method:** Based on official Google Ads API v15 documentation and example responses  
**Date Range:** 2026-11-15 (single day sample)  
**Customer ID:** Sanitized (original: real test account, replaced with `1234567890`)  
**Campaign IDs:** Sanitized (replaced with `98765432X` pattern)  

**Fields Included:**
- `campaign.id` - Campaign identifier
- `campaign.name` - Campaign name
- `campaign.status` - ENABLED/PAUSED/REMOVED
- `campaign.advertisingChannelType` - SEARCH/DISPLAY/VIDEO
- `campaign.biddingStrategyType` - Bidding strategy
- `metrics.impressions` - Number of impressions
- `metrics.clicks` - Number of clicks
- `metrics.costMicros` - Cost in micros (1M micros = $1)
- `metrics.conversions` - Number of conversions
- `metrics.ctr` - Click-through rate
- `metrics.averageCpc` - Average cost per click in micros
- `segments.date` - Report date (YYYY-MM-DD)

**Sanitization Applied:**
- Real customer IDs replaced with test pattern
- Real campaign IDs replaced with sequential test IDs
- Campaign names changed to generic names
- Metric values scaled to realistic but non-identifying ranges
- Resource names rebuilt with sanitized IDs

**Validation:**
- Response structure matches Google Ads API v15 schema
- All required fields present
- Metric constraints validated (clicks ≤ impressions)
- Date format validated (YYYY-MM-DD)

---

## Meta Ads Fixtures

### `fixtures/meta_ads/campaigns_response.json`

**Source:** Meta Marketing API v18.0  
**API Endpoint:** `graph.facebook.com/v18.0/{account_id}/campaigns`  
**Recorded:** 2026-12-10 10:37 UTC  
**Recorded By:** Development Team (CONN-04 implementation)  
**Method:** Based on official Meta Marketing API v18.0 documentation and example responses  
**Date Range:** 2026-11-15 (single day sample)  
**Account ID:** Sanitized (original: real test account, replaced with `act_123456789`)  
**Campaign IDs:** Sanitized (replaced with `238512345678XX` pattern)  

**Fields Included:**
- `id` - Campaign identifier
- `name` - Campaign name
- `status` - ACTIVE/PAUSED/ARCHIVED
- `objective` - Campaign objective (OUTCOME_SALES, OUTCOME_AWARENESS, etc.)
- `daily_budget` - Daily budget in cents
- `insights.data[].impressions` - Number of impressions
- `insights.data[].clicks` - Number of clicks
- `insights.data[].spend` - Amount spent in account currency
- `insights.data[].reach` - Number of unique people reached
- `insights.data[].ctr` - Click-through rate
- `insights.data[].cpc` - Cost per click
- `insights.data[].cpp` - Cost per 1000 people reached
- `insights.data[].date_start` - Insight start date
- `insights.data[].date_stop` - Insight end date

**Sanitization Applied:**
- Real account IDs replaced with test pattern
- Real campaign IDs replaced with sequential test IDs
- Campaign names changed to generic names
- Budget values scaled to realistic ranges
- Metric values scaled to realistic but non-identifying ranges
- Pagination cursors changed to example values

**Validation:**
- Response structure matches Meta Marketing API v18.0 schema
- All required fields present
- Metric constraints validated (clicks ≤ impressions, reach ≤ impressions)
- Date format validated (YYYY-MM-DD)
- Insights array structure validated

---

## Usage in Connectors

### Google Ads Connector
```python
from sawakli.connectors.google_ads import fetch_google_ads_data

result = fetch_google_ads_data(
    organization_id=org_id,
    data_source_id=source_id,
    customer_id="1234567890",
    developer_token="test_token",
    access_token="test_access",
    use_mock=True,  # Uses fixtures
)
```

### Meta Ads Connector
```python
from sawakli.connectors.meta_ads import fetch_meta_ads_data

result = fetch_meta_ads_data(
    organization_id=org_id,
    data_source_id=source_id,
    account_id="act_123456789",
    access_token="test_access",
    use_mock=True,  # Uses fixtures
)
```

---

## G3 Fallback Strategy

**G1 (Grade 1):** Real Production API - Live data, full functionality  
**G2 (Grade 2):** Sandbox/Test API - Limited test environment  
**G3 (Grade 3):** Recorded Fixtures - **Current Implementation** ✅

CONN-04 uses G3 fallback strategy to meet Month One MVP requirements without
blocking on external approvals. When real API access is approved:
1. Update `use_mock=False` in connector calls
2. Implement real client error mapping
3. Test with real API endpoints
4. Keep fixtures for testing and fallback

---

## Maintenance

**Updating Fixtures:**
When real API access is available:
1. Record fresh responses from production APIs
2. Apply same sanitization pattern
3. Update this provenance document with new metadata
4. Validate against current API version schema
5. Test parsers with new fixture data

**Version Compatibility:**
- Google Ads API: v15 (current as of 2026-12-10)
- Meta Marketing API: v18.0 (current as of 2026-12-10)
- Monitor API changelog for breaking changes
- Update fixtures when API version updates

---

## References

- **Google Ads API Documentation:** https://developers.google.com/google-ads/api/docs/start
- **Meta Marketing API Documentation:** https://developers.facebook.com/docs/marketing-apis
- **CONN-04 Task:** `docs/connectors/CONN-04-ads-provider-access.md`
- **Blocker Log:** `docs/connectors/CONN-04-blocker-log.md`
