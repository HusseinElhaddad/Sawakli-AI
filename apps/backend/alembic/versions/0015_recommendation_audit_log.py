"""Add the immutable audit log for recommendation decisions (API-06)."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision: str = "0015_recommendation_audit_log"
down_revision: str | Sequence[str] | None = "0014_jobs_job_type_and_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "recommendation_audit_log"
_FUNCTION = "recommendation_audit_log_block_change"


def upgrade() -> None:
    # The enum already exists (created in 0004), so do not create it again.
    status_enum = pg.ENUM(
        "pending",
        "approved",
        "rejected",
        "marked_done",
        "needs_review",
        name="recommendation_status_enum",
        create_type=False,
    )

    # organization_id and recommendation_id have no foreign key on purpose:
    # deleting a recommendation or run must not delete (or be blocked by) its history.
    op.create_table(
        _TABLE,
        sa.Column(
            "id",
            sa.UUID(),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("recommendation_id", sa.UUID(), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("from_status", status_enum, nullable=False),
        sa.Column("to_status", status_enum, nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "action IN ('approve', 'reject', 'done')",
            name="chk_recommendation_audit_log_action",
        ),
    )

    op.create_index(
        "ix_rec_audit_org_rec_created",
        _TABLE,
        ["organization_id", "recommendation_id", "created_at"],
    )

    # Immutable: the database itself refuses UPDATE, DELETE and TRUNCATE.
    op.execute(
        f"""
        CREATE FUNCTION {_FUNCTION}() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '{_TABLE} is append-only';
        END;
        $$
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER trg_{_TABLE}_no_row_change
        BEFORE UPDATE OR DELETE ON {_TABLE}
        FOR EACH ROW EXECUTE FUNCTION {_FUNCTION}()
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER trg_{_TABLE}_no_truncate
        BEFORE TRUNCATE ON {_TABLE}
        FOR EACH STATEMENT EXECUTE FUNCTION {_FUNCTION}()
        """
    )


def downgrade() -> None:
    op.drop_table(_TABLE)  # also drops the triggers on it
    op.execute(f"DROP FUNCTION {_FUNCTION}()")
