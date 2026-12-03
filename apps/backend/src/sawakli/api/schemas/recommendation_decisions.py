"""Schemas for the recommendation decision endpoint (API-06)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sawakli.api.schemas.ai_outputs import RecommendationOut

DecisionAction = Literal["approve", "reject", "done"]


class DecisionIn(BaseModel):
    # Unknown fields (for example an organization_id in the body) are rejected with 422.
    model_config = ConfigDict(extra="forbid")

    action: DecisionAction
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note")
    @classmethod
    def _blank_note_is_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class DecisionOut(BaseModel):
    card: RecommendationOut
    audit_id: UUID
