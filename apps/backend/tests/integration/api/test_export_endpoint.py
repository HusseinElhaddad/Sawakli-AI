"""Integration tests for GET /api/orgs/{org}/export.

Uses the shared `client` and `db_session` fixtures from tests/conftest.py (real test database).
Same world as test_dashboard_endpoints.py: org A (Alpha with 4 days of metrics, Beta with none)
and org B (Gamma with 1 day). Stored AI recommendations are NOT seeded here yet.
"""

import csv
import datetime as dt
import io
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from sawakli.db.models.campaign import Campaign, CampaignStatus, Platform
from sawakli.db.models.daily_metric import DailyMetric
from tests.conftest import auth_header, login_user, register_user

# (date, spend, revenue, clicks, impressions, conversions)
_ORG_A_METRICS: list[tuple[dt.date, str, str, int, int, int]] = [
    (dt.date(2026, 1, 1), "100.00", "400.00", 50, 1000, 5),
    (dt.date(2026, 1, 2), "150.00", "300.00", 100, 2000, 10),
    (dt.date(2026, 1, 3), "30.00", "0.00", 10, 500, 0),
    (dt.date(2026, 1, 4), "0.00", "0.00", 0, 0, 0),
]

_FULL_RANGE = {"from": "2026-01-01", "to": "2026-01-04"}
_KPI_HEADER = [
    "spend",
    "revenue",
    "clicks",
    "impressions",
    "conversions",
    "ctr",
    "cpc",
    "cpa",
    "roas",
]
_CAMPAIGN_HEADER = ["name", "platform", "status", "objective", "budget", "start_date", "end_date"]
_AI_HEADER = [
    "campaign",
    "problem",
    "suggested_action",
    "confidence_score",
    "risk_rating",
    "severity",
    "status",
]


@dataclass(frozen=True)
class World:
    token_a: str
    org_a: UUID
    token_b: str
    org_b: UUID


def _register_and_login(
    client: TestClient, *, name: str, email: str, password: str, organization_name: str
) -> tuple[str, UUID]:
    registered = register_user(
        client,
        name=name,
        email=email,
        password=password,
        organization_name=organization_name,
    )
    organization = registered["organization"]
    assert isinstance(organization, dict)
    organization_id = UUID(str(organization["id"]))
    token = login_user(client, email=email, password=password)["access_token"]
    assert isinstance(token, str)
    return token, organization_id


def _insert_data_source(db: Session, organization_id: UUID) -> UUID:
    data_source_id = uuid4()
    db.execute(
        text(
            "INSERT INTO data_sources (id, organization_id, provider) "
            "VALUES (:id, :organization_id, 'csv_demo')"
        ),
        {"id": data_source_id, "organization_id": organization_id},
    )
    db.commit()
    return data_source_id


def _insert_campaign(
    db: Session,
    organization_id: UUID,
    data_source_id: UUID,
    *,
    name: str,
    platform: Platform,
    status: CampaignStatus | None,
    objective: str | None = None,
    budget: Decimal | None = None,
    start_date: dt.date | None = None,
) -> UUID:
    campaign_id = uuid4()
    db.add(
        Campaign(
            id=campaign_id,
            organization_id=organization_id,
            data_source_id=data_source_id,
            name=name,
            platform=platform,
            status=status,
            objective=objective,
            budget=budget,
            start_date=start_date,
        )
    )
    db.commit()
    return campaign_id


@pytest.fixture()
def world(client: TestClient, db_session: Session) -> World:
    token_a, org_a = _register_and_login(
        client,
        name="User A",
        email="a@example.com",
        password="password-a",
        organization_name="Org A",
    )
    token_b, org_b = _register_and_login(
        client,
        name="User B",
        email="b@example.com",
        password="password-b",
        organization_name="Org B",
    )
    source_a = _insert_data_source(db_session, org_a)
    source_b = _insert_data_source(db_session, org_b)

    alpha = _insert_campaign(
        db_session,
        org_a,
        source_a,
        name="Alpha Campaign",
        platform=Platform.meta,
        status=CampaignStatus.active,
        objective="conversions",
        budget=Decimal("5000.00"),
        start_date=dt.date(2026, 6, 1),
    )
    _insert_campaign(
        db_session,
        org_a,
        source_a,
        name="Beta Campaign",
        platform=Platform.google,
        status=CampaignStatus.paused,
    )
    gamma = _insert_campaign(
        db_session,
        org_b,
        source_b,
        name="Gamma Campaign",
        platform=Platform.google,
        status=CampaignStatus.active,
    )

    db_session.add_all(
        DailyMetric(
            campaign_id=alpha,
            organization_id=org_a,
            date=day,
            spend=Decimal(spend),
            revenue=Decimal(revenue),
            clicks=clicks,
            impressions=impressions,
            conversions=conversions,
        )
        for day, spend, revenue, clicks, impressions, conversions in _ORG_A_METRICS
    )
    db_session.add(
        DailyMetric(
            campaign_id=gamma,
            organization_id=org_b,
            date=dt.date(2026, 1, 1),
            spend=Decimal("999.00"),
            revenue=Decimal("999.00"),
            clicks=999,
            impressions=9999,
            conversions=99,
        )
    )
    db_session.commit()
    return World(token_a=token_a, org_a=org_a, token_b=token_b, org_b=org_b)


def _url(org: UUID) -> str:
    return f"/api/orgs/{org}/export"


def _rows(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


def _block(rows: list[list[str]], title: str) -> list[list[str]]:
    """Rows after the title row, up to the next empty row."""
    out: list[list[str]] = []
    for row in rows[rows.index([title]) + 1 :]:
        if not row:
            break
        out.append(row)
    return out


def test_export_requires_token(client: TestClient) -> None:
    response = client.get(_url(uuid4()), params=_FULL_RANGE)
    assert response.status_code == 401


def test_export_returns_own_org_kpis_and_campaigns_only(client: TestClient, world: World) -> None:
    response = client.get(_url(world.org_a), headers=auth_header(world.token_a), params=_FULL_RANGE)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        'attachment; filename="report_2026-01-01_2026-01-04.csv"'
    )
    assert response.content.startswith(b"\xef\xbb\xbf")  # BOM for Excel

    rows = _rows(response.content)
    # Ratios come from the sums (ctr 160/3500), not from averaging the daily ratios.
    assert _block(rows, "KPIs") == [
        _KPI_HEADER,
        ["280", "700", "160", "3500", "15", "0.045714", "1.75", "18.666667", "2.5"],
    ]
    assert _block(rows, "Campaigns") == [
        _CAMPAIGN_HEADER,
        ["Alpha Campaign", "meta", "active", "conversions", "5000", "2026-06-01", ""],
        ["Beta Campaign", "google", "paused", "", "", "", ""],
    ]
    # Nothing from org B.
    assert "Gamma Campaign" not in response.content.decode("utf-8-sig")


def test_export_for_the_other_org_returns_its_own_data(client: TestClient, world: World) -> None:
    response = client.get(_url(world.org_b), headers=auth_header(world.token_b), params=_FULL_RANGE)

    assert response.status_code == 200
    rows = _rows(response.content)
    assert _block(rows, "KPIs")[1] == [
        "999",
        "999",
        "999",
        "9999",
        "99",
        "0.09991",
        "1",
        "10.090909",
        "1",
    ]
    assert [row[0] for row in _block(rows, "Campaigns")[1:]] == ["Gamma Campaign"]


def test_export_date_range_is_inclusive(client: TestClient, world: World) -> None:
    response = client.get(
        _url(world.org_a),
        headers=auth_header(world.token_a),
        params={"from": "2026-01-02", "to": "2026-01-03"},
    )

    assert response.status_code == 200
    assert _block(_rows(response.content), "KPIs")[1] == [
        "180",
        "300",
        "110",
        "2500",
        "10",
        "0.044",
        "1.636364",
        "18",
        "1.666667",
    ]


def test_export_empty_range_gives_zeros_and_empty_ratios(client: TestClient, world: World) -> None:
    response = client.get(
        _url(world.org_a),
        headers=auth_header(world.token_a),
        params={"from": "2020-01-01", "to": "2020-01-31"},
    )

    assert response.status_code == 200
    rows = _rows(response.content)
    assert _block(rows, "KPIs")[1] == ["0", "0", "0", "0", "0", "", "", "", ""]
    # Campaigns are still listed: they do not depend on the date range.
    assert len(_block(rows, "Campaigns")) == 3


def test_export_rejects_missing_or_invalid_params(client: TestClient, world: World) -> None:
    headers = auth_header(world.token_a)
    bad_params: list[dict[str, str]] = [
        {},
        {"from": "2026-01-01"},
        {"to": "2026-01-04"},
        {"from": "2026-01-04", "to": "2026-01-01"},
        {"from": "not-a-date", "to": "2026-01-04"},
    ]

    for params in bad_params:
        response = client.get(_url(world.org_a), headers=headers, params=params)
        assert response.status_code == 422, params


def test_export_other_orgs_url_returns_404(client: TestClient, world: World) -> None:
    response = client.get(_url(world.org_b), headers=auth_header(world.token_a), params=_FULL_RANGE)
    assert response.status_code == 404


def test_export_ai_block_reports_no_data_when_no_run_exists(
    client: TestClient, world: World
) -> None:
    response = client.get(_url(world.org_a), headers=auth_header(world.token_a), params=_FULL_RANGE)

    assert response.status_code == 200
    assert _block(_rows(response.content), "AI insights") == [
        ["state", "no_data"],
        ["warnings", ""],
        _AI_HEADER,
    ]
