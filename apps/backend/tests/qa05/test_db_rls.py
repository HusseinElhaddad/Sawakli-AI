"""QA-05 WS2 (DoD-1): PostgreSQL row-level security isolates organizations (ADR 0001 FU-09).

For every RLS-protected table a bundle can read, a restricted login sees:
* with organization A's context: exactly A's rows (non-zero, equal to the superuser's count for A);
* with no context: zero rows (fail closed);
* after COMMIT: zero rows again (the transaction-local context does not leak);
* with organization B's context: exactly B's rows.
Writes tagged with another organization are rejected where a policy exists, while the same
write for the context's own organization succeeds (positive control). ai_layer_role is covered
by AI-07 (tests/integration/ai/test_security_isolation.py) and is cited, not repeated.

Proven in a disposable *_test database only: the running app connects as the superuser, which
bypasses RLS, so this is what RLS would enforce once ADR 0001 runtime logins exist.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from tests.qa05 import known_findings
from tests.qa05.conftest import DbOrg, restricted_login

# table -> SQL predicate selecting one organization's rows (superuser side, by :org).
ORG_ROWS = {
    "campaigns": "organization_id = :org",
    "daily_metrics": "organization_id = :org",
    "ga_events": "organization_id = :org",
    "feature_daily": "entity_id IN (SELECT id FROM campaigns WHERE organization_id = :org)",
    "jobs": "organization_id = :org",
    "execution_logs": "organization_id = :org",
    "model_runs": "organization_id = :org",
    "forecasts": "organization_id = :org",
    "anomalies": "organization_id = :org",
    "recommendations": "organization_id = :org",
    "action_simulations": (
        "recommendation_id IN (SELECT id FROM recommendations WHERE organization_id = :org)"
    ),
    "raw_api_responses": (
        "data_source_id IN (SELECT id FROM data_sources WHERE organization_id = :org)"
    ),
    "data_sources": "organization_id = :org",
    "oauth_connections": "organization_id = :org",
}

# Tables each bundle can SELECT (migration 0007). ai_layer_role: AI-07.
READABLE = {
    "backend_role": sorted(ORG_ROWS),
    "worker_role": ["jobs", "data_sources", "model_runs"],
}


def set_org(db: Connection, org: UUID | None) -> None:
    db.execute(
        sa.text("SELECT set_config('app.current_org_id', :org, true)"),
        {"org": "" if org is None else str(org)},
    )


def admin_count(admin: Engine, table: str, org: UUID) -> int:
    with admin.connect() as db:
        return int(
            db.scalar(
                sa.text(f"SELECT count(*) FROM {table} WHERE {ORG_ROWS[table]}"), {"org": org}
            )
            or 0
        )


@pytest.mark.parametrize(
    ("bundle", "table"),
    [(bundle, table) for bundle, tables in READABLE.items() for table in tables],
)
def test_rls_shows_exactly_the_context_org(
    admin_engine: Engine, db_orgs: tuple[DbOrg, DbOrg], bundle: str, table: str
) -> None:
    a, b = db_orgs
    expected_a, expected_b = (
        admin_count(admin_engine, table, a.org_id),
        admin_count(admin_engine, table, b.org_id),
    )
    assert expected_a > 0 and expected_b > 0, f"seed must give both orgs rows in {table}"

    with restricted_login(admin_engine, bundle) as engine, engine.connect() as db:
        assert db.scalar(sa.text(f"SELECT count(*) FROM {table}")) == 0  # no context: fail closed

        set_org(db, a.org_id)
        assert db.scalar(sa.text(f"SELECT count(*) FROM {table}")) == expected_a  # positive control
        db.commit()
        assert db.scalar(sa.text(f"SELECT count(*) FROM {table}")) == 0  # context ends at COMMIT
        db.rollback()

        set_org(db, b.org_id)
        assert db.scalar(sa.text(f"SELECT count(*) FROM {table}")) == expected_b
        db.rollback()

        set_org(db, uuid4())  # an organization with no rows
        assert db.scalar(sa.text(f"SELECT count(*) FROM {table}")) == 0
        db.rollback()


def _insert(table: str, org: UUID, source: UUID) -> tuple[str, dict[str, object]]:
    sql = {
        "jobs": "INSERT INTO jobs (id, organization_id, status, priority, created_at) "
        "VALUES (:id, :org, 'SUCCESS', 'LOW', now())",
        "data_sources": "INSERT INTO data_sources (id, organization_id, provider) "
        "VALUES (:id, :org, 'csv_demo')",
        "execution_logs": "INSERT INTO execution_logs (id, organization_id, action, "
        "approval_reference) VALUES (:id, :org, 'qa05', gen_random_uuid())",
        "oauth_connections": "INSERT INTO oauth_connections (id, organization_id, data_source_id, "
        "platform) VALUES (:id, :org, :source, 'googleads')",
        "model_runs": "INSERT INTO model_runs (id, organization_id) VALUES (:id, :org)",
    }[table]
    return sql, {"id": uuid4(), "org": org, "source": source}


@pytest.mark.parametrize(
    ("bundle", "table"),
    [
        ("backend_role", "jobs"),
        ("backend_role", "data_sources"),
        ("backend_role", "execution_logs"),
        ("backend_role", "oauth_connections"),
        ("worker_role", "model_runs"),
    ],
)
def test_rls_rejects_writes_tagged_with_another_org(
    admin_engine: Engine, db_orgs: tuple[DbOrg, DbOrg], bundle: str, table: str
) -> None:
    a, b = db_orgs
    with restricted_login(admin_engine, bundle) as engine, engine.connect() as db:
        set_org(db, a.org_id)
        sql, params = _insert(table, a.org_id, a.source_id)
        db.execute(sa.text(sql), params)  # positive control: own-org write succeeds
        db.rollback()

        set_org(db, a.org_id)
        sql, params = _insert(table, b.org_id, b.source_id)
        with pytest.raises(sa.exc.ProgrammingError) as error:
            db.execute(sa.text(sql), params)
        assert error.value.orig.sqlstate == "42501"
        assert "row-level security" in str(error.value.orig)
        db.rollback()


# Tables that hold organization-owned rows and therefore need RLS: the 14 from migration 0007
# (ADR 0001 §5) plus recommendation_audit_log (0015, pending INT-01 v1.2; derived from API-06:
# organization-scoped audit rows, same treatment as execution_logs).
NEEDS_RLS = sorted({*ORG_ROWS, "recommendation_audit_log"})


@pytest.mark.parametrize("table", NEEDS_RLS)
def test_org_owned_table_has_rls_and_a_policy(admin_engine: Engine, table: str) -> None:
    with admin_engine.connect() as db:
        enabled, policies = db.execute(
            sa.text(
                "SELECT c.relrowsecurity, (SELECT count(*) FROM pg_policy p WHERE p.polrelid=c.oid)"
                " FROM pg_class c WHERE c.oid = to_regclass(:t)"
            ),
            {"t": table},
        ).one()
    observed = f"rls={'on' if enabled else 'off'}, policies={policies}"
    known_findings.check(
        {"check": "rls", "table": table},
        correct=bool(enabled) and policies > 0,
        observed=observed,
    )


def test_tables_without_rls_are_exactly_the_reviewed_list(admin_engine: Engine) -> None:
    """Observation inventory: every public table without RLS must be on this reviewed list."""
    reviewed = {
        # Tenant roots and identity: Backend-only per INT-01 §1.1/§3, isolated by grants.
        "organizations",
        "users",
        "organization_members",
        # INT-01 §1.4: Connector-only by grant; no organization_id (keyed by data_source_id).
        "connector_tokens",
        # No organization_id column; INT-01 §1.2: not populated by the Month-One CSV path.
        "ad_groups",
        "ads",
        "creatives",
        # Migration bookkeeping.
        "alembic_version",
        "schema_migrations",
        "schema_version",
        # F2: needs RLS (asserted by test_org_owned_table_has_rls_and_a_policy).
        "recommendation_audit_log",
    }
    with admin_engine.connect() as db:
        without = set(
            db.scalars(
                sa.text(
                    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname='public' AND c.relkind='r' AND NOT c.relrowsecurity"
                )
            )
        )
    assert without == reviewed, (
        f"new table(s) without RLS: {sorted(without - reviewed)}; "
        f"no longer without RLS: {sorted(reviewed - without)}"
    )
