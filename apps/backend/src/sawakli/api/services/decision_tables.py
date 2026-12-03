"""Core handle for the audit table written by API-06.

The table is created by Alembic migration 0015. The only code that writes it is
``services/recommendation_decisions.py``, and it only INSERTs.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

_STATUS = pg.ENUM(
    "pending",
    "approved",
    "rejected",
    "marked_done",
    "needs_review",
    name="recommendation_status_enum",
    create_type=False,
)

recommendation_audit_log = sa.table(
    "recommendation_audit_log",
    sa.column("id", sa.Uuid()),
    sa.column("organization_id", sa.Uuid()),
    sa.column("recommendation_id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("action", sa.String),
    sa.column("from_status", _STATUS),
    sa.column("to_status", _STATUS),
    sa.column("note", sa.Text),
    sa.column("created_at", sa.DateTime(timezone=True)),
)
