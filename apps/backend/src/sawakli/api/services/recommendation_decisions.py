"""Human decisions on recommendations (API-06).

One database transaction per decision:
  1. read the current status (organization-scoped)
  2. check the move is allowed
  3. UPDATE ... WHERE status = <old>   (fails if someone else changed it first)
  4. INSERT one audit row
  5. COMMIT. Any error before this point rolls everything back.

Month-One safety: this module only touches our own database. It must never import
an ad connector or provider client.
"""

from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session

from sawakli.api.schemas.ai_outputs import RecommendationOut
from sawakli.api.schemas.recommendation_decisions import DecisionOut
from sawakli.api.services import ai_tables as t
from sawakli.api.services.decision_tables import recommendation_audit_log as audit

# ASSUMPTION (not yet confirmed by the team lead): allowed moves.
# (current status, action) -> new status.
# "needs_review" has no moves until the team defines it. "rejected" and
# "marked_done" are final.
TRANSITIONS: dict[tuple[str, str], str] = {
    ("pending", "approve"): "approved",
    ("pending", "reject"): "rejected",
    ("approved", "done"): "marked_done",
}


class RecommendationNotFound(Exception):
    """Unknown id or another organization's id. Both look the same on purpose."""


class TransitionNotAllowed(Exception):
    def __init__(self, current: str, action: str) -> None:
        super().__init__(f"{action} not allowed from {current}")
        self.current = current
        self.action = action


class ConcurrentChange(Exception):
    """The status changed between our read and our update."""


def get_card(session: Session, org_id: UUID, recommendation_id: UUID) -> RecommendationOut | None:
    r_ = t.recommendations.c
    joined = t.recommendations.join(
        t.campaigns,
        sa.and_(r_.campaign_id == t.campaigns.c.id, t.campaigns.c.organization_id == org_id),
        isouter=True,
    )
    stmt = (
        sa.select(
            r_.id,
            r_.campaign_id,
            t.campaigns.c.name.label("campaign_name"),
            r_.source_anomaly_id,
            r_.problem,
            r_.evidence,
            r_.suggested_action,
            r_.confidence_score,
            r_.risk_rating,
            r_.severity,
            r_.status,
            r_.created_at,
        )
        .select_from(joined)
        .where(r_.id == recommendation_id, r_.organization_id == org_id)
    )
    row = session.execute(stmt).first()
    return None if row is None else RecommendationOut.model_validate(dict(row._mapping))


def decide(
    session: Session,
    org_id: UUID,
    user_id: UUID,
    recommendation_id: UUID,
    action: str,
    note: str | None,
) -> DecisionOut:
    rec = t.recommendations.c

    current = session.scalar(
        sa.select(rec.status).where(rec.id == recommendation_id, rec.organization_id == org_id)
    )
    if current is None:
        raise RecommendationNotFound

    target = TRANSITIONS.get((str(current), action))
    if target is None:
        raise TransitionNotAllowed(str(current), action)

    try:
        changed = session.scalar(
            sa.update(t.recommendations)
            .where(
                rec.id == recommendation_id,
                rec.organization_id == org_id,
                rec.status == current,
            )
            .values(status=target)
            .returning(rec.id)
        )
        if changed is None:
            raise ConcurrentChange

        audit_id = session.scalar(
            sa.insert(audit)
            .values(
                organization_id=org_id,
                recommendation_id=recommendation_id,
                user_id=user_id,
                action=action,
                from_status=str(current),
                to_status=target,
                note=note,
            )
            .returning(audit.c.id)
        )
        card = get_card(session, org_id, recommendation_id)
        if audit_id is None or card is None:
            raise RuntimeError("decision could not be recorded")

        session.commit()
    except Exception:
        session.rollback()
        raise

    return DecisionOut(card=card, audit_id=audit_id)
