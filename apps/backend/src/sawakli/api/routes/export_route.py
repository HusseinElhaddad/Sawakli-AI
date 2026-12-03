import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from sawakli.api.deps import DbSession, OrgAuth
from sawakli.api.services.export_service import (
    build_csv,
    get_ai_insights,
    get_kpi_totals,
    list_org_campaigns,
)

router = APIRouter(prefix="/api/orgs/{org}/export", tags=["Export"])


@router.get("")
def export_report(
    auth: OrgAuth,
    db: DbSession,
    date_from: Annotated[dt.date, Query(alias="from")],
    date_to: Annotated[dt.date, Query(alias="to")],
) -> Response:
    if date_from > date_to:
        raise HTTPException(status_code=422, detail="'from' must not be after 'to'")

    organization_id = auth.organization.id
    kpis = get_kpi_totals(db, organization_id, date_from, date_to)
    campaigns = list_org_campaigns(db, organization_id)
    ai = get_ai_insights(db, organization_id)
    content = build_csv(date_from, date_to, kpis, campaigns, ai)

    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="report_{date_from}_{date_to}.csv"'
        },
    )