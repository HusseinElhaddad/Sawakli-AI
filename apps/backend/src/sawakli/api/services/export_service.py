"""Build the API-08 CSV export: KPIs, campaigns and AI insights (stored recommendations)."""

import csv
import datetime as dt
import io
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from sawakli.api.deps import apply_org_scope
from sawakli.api.schemas.ai_outputs import RecommendationOut
from sawakli.api.schemas.metrics import safe_div
from sawakli.api.services import ai_outputs as ai_svc
from sawakli.db.models.campaign import Campaign
from sawakli.db.models.daily_metric import DailyMetric

# Excel and Sheets treat a cell starting with one of these as a formula.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_SIX_PLACES = Decimal("0.000001")

# Same cap as the API-05 recommendations endpoint.
MAX_INSIGHT_ROWS = 1000


@dataclass(frozen=True)
class KpiTotals:
    """Sums over the date range. Ratios are computed from these sums, never averaged."""

    spend: Decimal
    revenue: Decimal
    clicks: int
    impressions: int
    conversions: int

    @property
    def ctr(self) -> float | None:
        return safe_div(self.clicks, self.impressions)

    @property
    def cpc(self) -> float | None:
        return safe_div(self.spend, self.clicks)

    @property
    def cpa(self) -> float | None:
        return safe_div(self.spend, self.conversions)

    @property
    def roas(self) -> float | None:
        return safe_div(self.revenue, self.spend)


@dataclass(frozen=True)
class AiInsights:
    """What API-05 says about the AI layer, plus the stored recommendations (if ready)."""

    state: str
    warnings: Sequence[str]
    error_code: str | None
    recommendations: Sequence[RecommendationOut]


def get_kpi_totals(
    db: Session,
    organization_id: UUID,
    date_from: dt.date,
    date_to: dt.date,
) -> KpiTotals:
    """SUM daily_metrics for the organization. An empty range gives zeros."""
    base = (
        select(
            func.coalesce(func.sum(DailyMetric.spend), 0),
            func.coalesce(func.sum(DailyMetric.revenue), 0),
            func.coalesce(func.sum(DailyMetric.clicks), 0),
            func.coalesce(func.sum(DailyMetric.impressions), 0),
            func.coalesce(func.sum(DailyMetric.conversions), 0),
        )
        .where(DailyMetric.date >= date_from)
        .where(DailyMetric.date <= date_to)
    )
    stmt = apply_org_scope(cast(Select[Any], base), DailyMetric, organization_id)
    row: Any = db.execute(stmt).one()
    spend, revenue, clicks, impressions, conversions = row
    spend, revenue, clicks, impressions, conversions = row
    return KpiTotals(
        spend=Decimal(spend),
        revenue=Decimal(revenue),
        clicks=int(clicks),
        impressions=int(impressions),
        conversions=int(conversions),
    )


def list_org_campaigns(db: Session, organization_id: UUID) -> Sequence[Campaign]:
    stmt = apply_org_scope(select(Campaign).order_by(Campaign.name), Campaign, organization_id)
    return db.scalars(stmt).all()


def get_ai_insights(db: Session, organization_id: UUID) -> AiInsights:
    """Reuse the API-05 service. Recommendations are listed only when the state is ready."""
    ctx = ai_svc.get_ai_context(db, organization_id)
    recommendations: list[RecommendationOut] = []
    if ctx.state == "ready" and ctx.run is not None:
        recommendations = ai_svc.list_recommendations(
            db, organization_id, ctx.run.id, None, None, MAX_INSIGHT_ROWS, 0
        )
    return AiInsights(
        state=ctx.state,
        warnings=list(ctx.warnings),
        error_code=ctx.error_code,
        recommendations=recommendations,
    )


def safe_text(value: str | None) -> str:
    """Text cell. Stops a value like '=1+1' from running as a formula in Excel."""
    if value is None:
        return ""
    if value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def format_number(value: Decimal | float | int | None) -> str:
    """Number cell. None becomes an empty cell, never 0."""
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    text = format(Decimal(str(value)).quantize(_SIX_PLACES), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def build_csv(
    date_from: dt.date,
    date_to: dt.date,
    kpis: KpiTotals,
    campaigns: Sequence[Campaign],
    ai: AiInsights,
) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    writer.writerow(["Sawakli AI report"])
    writer.writerow(["from", date_from.isoformat()])
    writer.writerow(["to", date_to.isoformat()])
    writer.writerow([])

    writer.writerow(["KPIs"])
    writer.writerow(
        ["spend", "revenue", "clicks", "impressions", "conversions", "ctr", "cpc", "cpa", "roas"]
    )
    writer.writerow(
        [
            format_number(kpis.spend),
            format_number(kpis.revenue),
            format_number(kpis.clicks),
            format_number(kpis.impressions),
            format_number(kpis.conversions),
            format_number(kpis.ctr),
            format_number(kpis.cpc),
            format_number(kpis.cpa),
            format_number(kpis.roas),
        ]
    )
    writer.writerow([])

    writer.writerow(["Campaigns"])
    writer.writerow(["name", "platform", "status", "objective", "budget", "start_date", "end_date"])
    for campaign in campaigns:
        writer.writerow(
            [
                safe_text(campaign.name),
                campaign.platform.value,
                campaign.status.value if campaign.status else "",
                safe_text(campaign.objective),
                format_number(campaign.budget),
                campaign.start_date.isoformat() if campaign.start_date else "",
                campaign.end_date.isoformat() if campaign.end_date else "",
            ]
        )
    writer.writerow([])

    # The state rows tell the reader WHY the table below may be empty.
    writer.writerow(["AI insights"])
    writer.writerow(["state", ai.state])
    writer.writerow(["warnings", safe_text("; ".join(ai.warnings))])
    if ai.error_code:
        writer.writerow(["error_code", safe_text(ai.error_code)])
    writer.writerow(
        [
            "campaign",
            "problem",
            "suggested_action",
            "confidence_score",
            "risk_rating",
            "severity",
            "status",
        ]
    )
    for rec in ai.recommendations:
        writer.writerow(
            [
                safe_text(rec.campaign_name),
                safe_text(rec.problem),
                safe_text(rec.suggested_action),
                format_number(rec.confidence_score),
                safe_text(rec.risk_rating),
                format_number(rec.severity),
                safe_text(rec.status),
            ]
        )

    # The BOM makes Excel open the file as UTF-8 (so Arabic names display correctly).
    return "\ufeff" + buffer.getvalue()
