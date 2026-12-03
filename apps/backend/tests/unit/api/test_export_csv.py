import csv
import datetime as dt
import io
from decimal import Decimal
from uuid import uuid4

from sawakli.api.schemas.ai_outputs import RecommendationOut
from sawakli.api.services.export_service import (
    AiInsights,
    KpiTotals,
    build_csv,
    format_number,
    safe_text,
)
from sawakli.db.models.campaign import Campaign, CampaignStatus, Platform

_FROM = dt.date(2026, 11, 1)
_TO = dt.date(2026, 11, 30)
_ZERO_KPIS = KpiTotals(Decimal("0"), Decimal("0"), 0, 0, 0)


def _rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def _campaign(name: str) -> Campaign:
    return Campaign(
        name=name,
        platform=Platform.meta,
        status=CampaignStatus.active,
        objective=None,
        budget=Decimal("100.50"),
        start_date=dt.date(2026, 11, 1),
        end_date=None,
    )


def _ai(
    state: str = "no_data",
    warnings: tuple[str, ...] = (),
    error_code: str | None = None,
    recommendations: tuple[RecommendationOut, ...] = (),
) -> AiInsights:
    return AiInsights(
        state=state,
        warnings=warnings,
        error_code=error_code,
        recommendations=recommendations,
    )


def _recommendation(campaign_name: str | None, problem: str) -> RecommendationOut:
    return RecommendationOut(
        id=uuid4(),
        campaign_id=uuid4(),
        campaign_name=campaign_name,
        problem=problem,
        suggested_action="Lower the budget",
        confidence_score=Decimal("0.80"),
        risk_rating="low",
        severity=2,
        status="pending",
        created_at=dt.datetime(2026, 11, 20, 10, 0),
    )


def test_safe_text_blocks_formulas() -> None:
    assert safe_text("=1+1") == "'=1+1"
    assert safe_text("+1") == "'+1"
    assert safe_text("-1") == "'-1"
    assert safe_text("@x") == "'@x"
    assert safe_text("Summer Sale") == "Summer Sale"
    assert safe_text(None) == ""


def test_format_number() -> None:
    assert format_number(None) == ""
    assert format_number(0) == "0"
    assert format_number(7) == "7"
    assert format_number(Decimal("12.50")) == "12.5"
    assert format_number(Decimal("5000.00")) == "5000"
    assert format_number(0.025) == "0.025"
    assert format_number(Decimal("0")) == "0"


def test_kpi_ratios_come_from_the_sums() -> None:
    kpis = KpiTotals(Decimal("100"), Decimal("250"), 50, 1000, 5)
    rows = _rows(build_csv(_FROM, _TO, kpis, [], _ai()))
    i = rows.index(["KPIs"])
    assert rows[i + 2] == ["100", "250", "50", "1000", "5", "0.05", "2", "20", "2.5"]


def test_empty_range_gives_zeros_and_empty_ratio_cells() -> None:
    rows = _rows(build_csv(_FROM, _TO, _ZERO_KPIS, [], _ai()))
    i = rows.index(["KPIs"])
    assert rows[i + 2] == ["0", "0", "0", "0", "0", "", "", "", ""]


def test_campaign_rows_and_injection_guard() -> None:
    campaigns = [_campaign("=HYPERLINK(1)"), _campaign("Summer Sale")]
    rows = _rows(build_csv(_FROM, _TO, _ZERO_KPIS, campaigns, _ai()))
    i = rows.index(["Campaigns"])
    assert rows[i + 2] == ["'=HYPERLINK(1)", "meta", "active", "", "100.5", "2026-11-01", ""]
    assert rows[i + 3][0] == "Summer Sale"


def test_ai_block_not_ready_has_state_and_header_but_no_rows() -> None:
    ai = _ai(state="processing", warnings=("insufficient_history", "undefined_ratios"))
    rows = _rows(build_csv(_FROM, _TO, _ZERO_KPIS, [], ai))
    i = rows.index(["AI insights"])
    assert rows[i + 1] == ["state", "processing"]
    assert rows[i + 2] == ["warnings", "insufficient_history; undefined_ratios"]
    assert rows[i + 3][0] == "campaign"
    assert len(rows) == i + 4


def test_ai_block_failed_shows_error_code() -> None:
    ai = _ai(state="failed", error_code="model_timeout")
    rows = _rows(build_csv(_FROM, _TO, _ZERO_KPIS, [], ai))
    i = rows.index(["AI insights"])
    assert rows[i + 1] == ["state", "failed"]
    assert rows[i + 3] == ["error_code", "model_timeout"]


def test_ai_block_ready_lists_recommendations_with_injection_guard() -> None:
    recs = (_recommendation("=cmd", "CPA is rising"), _recommendation(None, "-bad start"))
    rows = _rows(build_csv(_FROM, _TO, _ZERO_KPIS, [], _ai(state="ready", recommendations=recs)))
    i = rows.index(["AI insights"])
    assert rows[i + 1] == ["state", "ready"]
    assert rows[i + 4] == [
        "'=cmd",
        "CPA is rising",
        "Lower the budget",
        "0.8",
        "low",
        "2",
        "pending",
    ]
    assert rows[i + 5][:2] == ["", "'-bad start"]


def test_file_starts_with_bom() -> None:
    assert build_csv(_FROM, _TO, _ZERO_KPIS, [], _ai()).startswith("\ufeff")
