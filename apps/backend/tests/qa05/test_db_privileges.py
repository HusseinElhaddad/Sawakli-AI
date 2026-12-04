"""QA-05 WS3 (DoD-2): secret and Backend-owned tables are inaccessible to unauthorized layers.

Each layer bundle from migration 0007 is tested through a disposable restricted login
(LOGIN NOSUPERUSER NOBYPASSRLS, ADR 0001 FU-09) in the guarded TEST_DATABASE_URL database.
A real statement is executed for every bundle x table x operation; "denied" means PostgreSQL
answered 42501 "permission denied". Statements run inside a transaction that is rolled back.

Expected access (EXPECTED) comes from INT-01 v1.1 section 3 (ownership and access matrix) and
ADR 0001 section 5 (per-process bundle view), applying least privilege. recommendation_audit_log,
added after INT-01 v1.1, follows INT-01 v1.2 (ledger #17) and its owning task API-06.

The app still connects as the superuser (ADR 0001), so these results describe what the grants
would enforce once runtime logins exist; they do not describe production enforcement today.
Deviations are recorded in known-findings.json (see known_findings.py), never skipped.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import ExitStack

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine

from tests.qa05 import known_findings
from tests.qa05.conftest import restricted_login

BUNDLES = ("backend_role", "data_layer_role", "ai_layer_role", "connector_role", "worker_role")
OPS = ("SELECT", "INSERT", "UPDATE", "DELETE")
ALL = frozenset(OPS)
NONE: frozenset[str] = frozenset()

# Column used for the UPDATE probe on each table (any non-key column).
UPDATE_COLUMN = {
    "users": "name",
    "organizations": "name",
    "organization_members": "role",
    "oauth_connections": "status",
    "connector_tokens": "last_refreshed_at",
    "raw_api_responses": "endpoint",
    "execution_logs": "action",
    "recommendation_audit_log": "note",
    "jobs": "status",
}

# table -> bundle -> operations the bundle SHOULD have. Missing bundle = no access.
EXPECTED: dict[str, dict[str, frozenset[str]]] = {
    # INT-01 §1.1/§3: Backend owner; "Only Backend queries them directly"; AI explicitly
    # forbidden. ADR 0001 §8: users/organizations are registration-only for Backend.
    "users": {"backend_role": frozenset({"SELECT", "INSERT"})},
    "organizations": {"backend_role": frozenset({"SELECT", "INSERT"})},
    "organization_members": {"backend_role": ALL},
    "oauth_connections": {"backend_role": ALL},
    # INT-01 §1.4/§3: Connector exclusively; every other layer forbidden.
    "connector_tokens": {"connector_role": ALL},
    # INT-01 §3: Data Layer owner; reads internal to Data; AI and UI explicitly forbidden.
    "raw_api_responses": {"data_layer_role": ALL},
    # INT-01 §1.1: Backend-written, append-only; v1.2 reserves it for executed ad actions (FUT-03).
    "execution_logs": {"backend_role": frozenset({"SELECT", "INSERT"})},
    # INT-01 v1.2 ledger #17: the official decision record (API-06 migration 0015). Backend
    # writes decisions and reads them; append-only, so no UPDATE/DELETE for anyone.
    "recommendation_audit_log": {"backend_role": frozenset({"SELECT", "INSERT"})},
    # INT-01 §1.1/§2.3: Backend creates jobs; the Worker reads them, and its own cron inserts
    # recurring jobs ("Worker's own cron, row insert into jobs"). ADR 0001 §5: Worker updates
    # job state. Column-level Worker UPDATE is checked separately below.
    "jobs": {"backend_role": ALL, "worker_role": frozenset({"SELECT", "INSERT", "UPDATE"})},
}

# ADR 0001 §5/§8: the Worker writes these job columns (WORK-02 claim/retry/timeout).
WORKER_JOB_COLUMNS = ("status", "model_run_id", "claimed_at", "retry_count", "next_retry_at")

STATEMENTS = {
    "SELECT": "SELECT * FROM {table} LIMIT 0",
    "INSERT": "INSERT INTO {table} DEFAULT VALUES",
    "UPDATE": "UPDATE {table} SET {column} = NULL WHERE false",
    "DELETE": "DELETE FROM {table} WHERE false",
}


def probe(engine: Engine, statement: str) -> str:
    """Run one statement as the login and classify PostgreSQL's answer.

    'allowed': the statement ran, or failed only after the privilege check passed (an integrity
    violation, SQLSTATE class 23, or a row-level-security rejection). 'denied': SQLSTATE 42501
    insufficient_privilege. Anything else (undefined column/table, syntax error, ...) raises,
    because it says nothing about privileges and must not be guessed either way.
    """
    with engine.connect() as db:
        try:
            db.execute(sa.text(statement))
        except sa.exc.DBAPIError as error:
            sqlstate = str(getattr(error.orig, "sqlstate", "") or "")
            if sqlstate.startswith("23"):
                return "allowed"
            if sqlstate == "42501":
                # RLS rejections share 42501; the `logins` fixture pins English server messages.
                return "allowed" if "row-level security" in str(error.orig) else "denied"
            raise
        finally:
            db.rollback()
    return "allowed"


@pytest.fixture(scope="module")
def logins(admin_engine: Engine) -> Generator[dict[str, Engine], None, None]:
    with admin_engine.connect() as db:
        messages = str(db.scalar(sa.text("SHOW lc_messages")))
    # probe() tells a row-level-security rejection from a privilege denial by message text.
    assert messages.lower().startswith(("en", "c", "posix")), f"lc_messages={messages!r}"
    with ExitStack() as stack:
        engines = {
            bundle: stack.enter_context(restricted_login(admin_engine, bundle))
            for bundle in (*BUNDLES, "readonly_role")
        }
        yield engines


CASES = [(table, bundle, op) for table in EXPECTED for bundle in BUNDLES for op in OPS]


@pytest.mark.parametrize(("table", "bundle", "op"), CASES)
def test_bundle_table_operation_matches_int01(
    logins: dict[str, Engine], table: str, bundle: str, op: str
) -> None:
    should = op in EXPECTED[table].get(bundle, NONE)
    statement = STATEMENTS[op].format(table=table, column=UPDATE_COLUMN[table])
    observed = probe(logins[bundle], statement)
    # Positive control: every bundle can reach the schema (USAGE) and gets a real privilege
    # answer; a broken login would make every probe 'denied' and is caught by the allowed rows.
    known_findings.check(
        {"check": "privilege", "bundle": bundle, "table": table, "op": op},
        correct=(observed == "allowed") == should,
        observed=observed,
    )


@pytest.mark.parametrize("column", WORKER_JOB_COLUMNS)
def test_worker_can_update_the_job_columns_it_writes(
    logins: dict[str, Engine], column: str
) -> None:
    observed = probe(logins["worker_role"], f"UPDATE jobs SET {column} = NULL WHERE false")
    known_findings.check(
        {"check": "privilege", "bundle": "worker_role", "table": "jobs", "op": f"UPDATE({column})"},
        correct=observed == "allowed",
        observed=observed,
    )


@pytest.mark.parametrize("op", OPS)
def test_no_bundle_at_all_can_touch_connector_tokens_except_connector(
    logins: dict[str, Engine], op: str
) -> None:
    """INT-01 §1.4: no other layer ever reads, writes or caches a token value (incl. readonly)."""
    statement = STATEMENTS[op].format(table="connector_tokens", column="last_refreshed_at")
    assert probe(logins["connector_role"], statement) == "allowed"  # positive control
    for bundle in (*BUNDLES, "readonly_role"):
        if bundle != "connector_role":
            assert probe(logins[bundle], statement) == "denied", bundle


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE recommendation_audit_log SET note = 'qa05-changed'",
        "DELETE FROM recommendation_audit_log",
        "TRUNCATE recommendation_audit_log",
    ],
)
def test_audit_log_is_append_only_even_for_the_superuser(
    admin_engine: Engine, db_orgs: tuple[object, object], statement: str
) -> None:
    """0015 enforces immutability with triggers, so it holds for the superuser the app uses."""
    with admin_engine.connect() as db:
        rows = db.scalar(sa.text("SELECT count(*) FROM recommendation_audit_log"))
        assert rows and rows >= 2  # positive control: both seeded orgs have audit rows
        with pytest.raises(sa.exc.DBAPIError, match="append-only"):
            db.execute(sa.text(statement))
        db.rollback()
        assert db.scalar(sa.text("SELECT count(*) FROM recommendation_audit_log")) == rows


def test_readonly_role_sensitive_reads_match_the_recorded_observation(
    logins: dict[str, Engine],
) -> None:
    """Observation, not a finding: readonly_role is not an INT-01 layer and no process uses it
    (ADR 0001 §5). It is latent: it would expose password hashes if ever given a login. This
    inventory check makes any change to its sensitive reads visible so the doc stays accurate."""
    readable = {
        table
        for table in EXPECTED
        if probe(logins["readonly_role"], f"SELECT * FROM {table} LIMIT 0") == "allowed"
    }
    assert readable == {
        "users",
        "organizations",
        "organization_members",
        "oauth_connections",
        "raw_api_responses",
        "execution_logs",
        "jobs",
    }
    assert "connector_tokens" not in readable  # INT-01 §1.4 holds even for readonly_role


def test_positive_controls_every_bundle_has_some_access(logins: dict[str, Engine]) -> None:
    """Guards against a vacuous matrix: each login must be able to do what it plainly owns."""
    owned = {
        "backend_role": "SELECT * FROM jobs LIMIT 0",
        "data_layer_role": "SELECT * FROM raw_api_responses LIMIT 0",
        "ai_layer_role": "SELECT * FROM forecasts LIMIT 0",
        "connector_role": "SELECT * FROM connector_tokens LIMIT 0",
        "worker_role": "SELECT * FROM jobs LIMIT 0",
        "readonly_role": "SELECT * FROM campaigns LIMIT 0",
    }
    for bundle, statement in owned.items():
        assert probe(logins[bundle], statement) == "allowed", bundle
