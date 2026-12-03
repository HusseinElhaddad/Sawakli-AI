"""POST endpoint for human decisions on recommendations (API-06)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from sawakli.api.deps import AuthContext, DbSession, get_auth_context
from sawakli.api.schemas.recommendation_decisions import DecisionIn, DecisionOut
from sawakli.api.services import recommendation_decisions as svc

router = APIRouter(prefix="/api", tags=["recommendation-decisions"])


@router.post("/recommendations/{recommendation_id}/decision", response_model=DecisionOut)
def decide_recommendation(
    recommendation_id: UUID,
    body: DecisionIn,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    db: DbSession,
) -> DecisionOut:
    """Organization and user come only from the token (API-01), never from the request."""
    try:
        return svc.decide(
            db,
            auth.organization.id,
            auth.user.id,
            recommendation_id,
            body.action,
            body.note,
        )
    except svc.RecommendationNotFound:
        raise HTTPException(status_code=404, detail="recommendation_not_found") from None
    except svc.TransitionNotAllowed:
        raise HTTPException(status_code=409, detail="transition_not_allowed") from None
    except svc.ConcurrentChange:
        raise HTTPException(status_code=409, detail="concurrent_change") from None
