"""Shared QA-05 fixtures: real multi-organization worlds and restricted database logins.

API/Worker tests use ``DATABASE_URL`` (the same database the app and ``SessionLocal`` use).
They build their organizations through the real API (register, login, CSV setup, CSV upload,
analysis refresh) and the real Worker loop, and they delete only their own organizations.
They never use the shared ``client`` fixture, whose teardown deletes every organization.

Database-role tests use ``TEST_DATABASE_URL`` behind the QA-00 harness guards (plain lowercase
name ending in ``_test``, no URL query, ``SELECT current_database()`` check), as AI-07 does.
Restricted logins are ``LOGIN NOSUPERUSER NOBYPASSRLS``, uniquely named, inherit exactly the
bundles under test, and are dropped afterwards (ADR 0001 FU-09). The running app still connects
as the superuser, so these tests prove what the grants and policies would enforce, not what
production enforces today.
"""

from __future__ import annotations

import csv
import io
import os
import sys
import threading
import time
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

PASSWORD = "qa05-Synthetic-pass-1"  # synthetic test value, never a real credential
TERMINAL = {"SUCCESS", "FAILED", "CANCELLED", "PARTIAL_SUCCESS"}


# --------------------------------------------------------------------------------------------
# API worlds (DATABASE_URL)
# --------------------------------------------------------------------------------------------


@dataclass
class OrgWorld:
    label: str
    org_id: UUID
    org_name: str
    user_id: UUID
    email: str
    token: str
    source_id: UUID
    campaign_ids: list[UUID]
    campaign_names: list[str]
    job_id: UUID
    job_status: str
    run_id: UUID | None
    recommendation_ids: list[UUID] = field(default_factory=list)
    anomaly_ids: list[UUID] = field(default_factory=list)
    forecast_ids: list[UUID] = field(default_factory=list)
    simulation_ids: list[UUID] = field(default_factory=list)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def identifiers(self) -> set[str]:
        """Every identifier or name that must never appear in another organization's response."""
        values = {
            str(self.org_id),
            self.org_name,
            str(self.user_id),
            self.email,
            f"QA05 {self.label}",  # the user's display name
            str(self.source_id),
            str(self.job_id),
            *(str(c) for c in self.campaign_ids),
            *self.campaign_names,
            *(str(r) for r in self.recommendation_ids),
            *(str(a) for a in self.anomaly_ids),
            *(str(f) for f in self.forecast_ids),
            *(str(s) for s in self.simulation_ids),
        }
        if self.run_id is not None:
            values.add(str(self.run_id))
        return values


def assert_no_leak(response: Any, other: OrgWorld) -> None:
    """No identifier or name of `other` may appear in the response body.

    One exception, for error responses only: an id the caller itself sent may be echoed back in a
    4xx/5xx message (for example "campaign_ids not found: [<id>]"); that reveals nothing new. A
    successful response must never contain another organization's value, sent or not.
    """
    body = response.text
    sent = ""
    if response.status_code >= 400:
        sent = str(response.request.url) + response.request.content.decode("utf-8", "replace")
    leaked = sorted(value for value in other.identifiers() if value in body and value not in sent)
    assert not leaked, f"{response.request.method} {response.request.url} leaked {leaked}"


def campaign_csv(names: list[str], *, days: int = 21, scale: int = 1) -> bytes:
    """AI-06's proven 21-day shape (a spike on the last day), ending today in UTC."""
    end = datetime.now(UTC).date()
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        [
            "date",
            "campaign_name",
            "platform",
            "spend",
            "impressions",
            "clicks",
            "conversions",
            "revenue",
        ]
    )
    for name_index, name in enumerate(names):
        for offset in range(days):
            day = end - timedelta(days=days - offset - 1)
            last = offset == days - 1
            writer.writerow(
                [
                    day.isoformat(),
                    name,
                    "meta" if name_index % 2 == 0 else "google",
                    (400 if last else 100) * scale,
                    1000 * scale,
                    (1 if last else 50) * scale,
                    (1 if last else 5) * scale,
                    (1 if last else 300) * scale,
                ]
            )
    return stream.getvalue().encode()


def register_and_login(client: TestClient, label: str) -> tuple[str, str, str, UUID, UUID]:
    """Real API-01 path. Returns (email, org_name, token, user_id, org_id)."""
    tag = uuid4().hex[:10]
    email = f"qa05-{label}-{tag}@example.test"
    org_name = f"QA05 {label} org {tag}"
    response = client.post(
        "/api/auth/register",
        json={
            "name": f"QA05 {label}",
            "email": email,
            "password": PASSWORD,
            "organization_name": org_name,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    login = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return (
        email,
        org_name,
        str(login.json()["access_token"]),
        UUID(body["user"]["id"]),
        UUID(body["organization"]["id"]),
    )


def upload_campaigns(
    client: TestClient, headers: dict[str, str], names: list[str], *, scale: int = 1
) -> UUID:
    """Real CSV setup + upload path (CONN-01, ING-01). Returns the data source id."""
    setup = client.post("/api/connectors/setup", headers=headers)
    assert setup.status_code == 201, setup.text
    source_id = UUID(setup.json()["data_source_id"])
    upload = client.post(
        f"/api/connectors/csv/{source_id}/upload",
        headers=headers,
        files={"file": ("qa05.csv", campaign_csv(names, scale=scale), "text/csv")},
    )
    assert upload.status_code == 200, upload.text
    return source_id


@contextmanager
def no_sync_scheduling() -> Iterator[None]:
    """Keep the Worker from adding WORK-03 SYNC jobs during a test (same trick as WORK-04 tests)."""
    from sawakli.worker.scheduler import loop as loop_module

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(loop_module, "_last_sync_check", datetime.now(UTC) + timedelta(days=1))
        yield


def job_status(job_id: UUID) -> str:
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        return str(db.scalar(sa.text("SELECT status FROM jobs WHERE id=:id"), {"id": job_id}))


def assert_no_foreign_inflight(mine: Iterable[UUID], session_factory: Any = None) -> None:
    """The Worker claims ANY pending job. Refuse to drive it while jobs QA-05 did not create
    are in flight, so QA-05 never executes (or writes AI output for) another test's organization."""
    if session_factory is None:
        from sawakli.db.session import SessionLocal as session_factory
    own = [str(job) for job in mine]
    with session_factory() as db:
        foreign = db.scalar(
            sa.text(
                "SELECT count(*) FROM jobs WHERE status IN ('PENDING', 'RUNNING') "
                "AND NOT (CAST(id AS text) = ANY(:own))"
            ),
            {"own": own},
        )
    assert foreign == 0, (
        f"{foreign} in-flight job(s) not created by this QA-05 test exist; the Worker would "
        "process them. Run QA-05 on a fresh test database (QA-00 harness fresh-db)."
    )


def drain(job_ids: Iterable[UUID], *, max_ticks: int = 40) -> None:
    """Run the real Worker loop (one process, sequential ticks) until the jobs are terminal."""
    from sawakli.db.session import SessionLocal
    from sawakli.worker.scheduler import loop as loop_module

    pending = set(job_ids)
    assert_no_foreign_inflight(pending)
    with no_sync_scheduling():
        for _ in range(max_ticks):
            pending = {job for job in pending if job_status(job) not in TERMINAL}
            if not pending:
                return
            with SessionLocal() as db:
                loop_module.run_once(db)
    raise AssertionError(f"jobs not terminal after {max_ticks} Worker ticks: {pending}")


def collect_outputs(world: OrgWorld) -> None:
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        run = db.scalar(sa.text("SELECT model_run_id FROM jobs WHERE id=:id"), {"id": world.job_id})
        world.run_id = run
        world.job_status = job_status(world.job_id)
        if run is None:
            return

        def ids(sql: str) -> list[UUID]:
            return list(db.scalars(sa.text(sql), {"run": run}))

        world.recommendation_ids = ids("SELECT id FROM recommendations WHERE model_run_id=:run")
        world.anomaly_ids = ids("SELECT id FROM anomalies WHERE model_run_id=:run")
        world.forecast_ids = ids("SELECT id FROM forecasts WHERE model_run_id=:run")
        world.simulation_ids = ids(
            "SELECT s.id FROM action_simulations s JOIN recommendations r "
            "ON r.id = s.recommendation_id WHERE r.model_run_id=:run"
        )


def build_org(client: TestClient, label: str, *, scale: int = 1, analyse: bool = True) -> OrgWorld:
    email, org_name, token, user_id, org_id = register_and_login(client, label)
    headers = {"Authorization": f"Bearer {token}"}
    tag = uuid4().hex[:6]
    names = [f"QA05 {label} {tag} Search", f"QA05 {label} {tag} Social"]
    source_id = upload_campaigns(client, headers, names, scale=scale)
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        campaign_ids = list(
            db.scalars(
                sa.text("SELECT id FROM campaigns WHERE organization_id=:org ORDER BY name"),
                {"org": org_id},
            )
        )
    world = OrgWorld(
        label,
        org_id,
        org_name,
        user_id,
        email,
        token,
        source_id,
        campaign_ids,
        sorted(names),
        uuid4(),
        "NONE",
        None,
    )
    if analyse:
        refresh = client.post("/api/analysis/refresh", json={}, headers=headers)
        assert refresh.status_code == 202, refresh.text
        world.job_id = UUID(refresh.json()["job_id"])
        drain([world.job_id])
        collect_outputs(world)
    return world


def decidable_card(world: OrgWorld) -> tuple[UUID, str]:
    """A card of `world` that can still take a decision: (pending, approve) or (approved, done).

    The shared two-org fixture is used by several modules, so each picks a card by its current
    state instead of assuming no other test decided on it.
    """
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        rows = db.execute(
            sa.text("SELECT id, status FROM recommendations WHERE model_run_id=:r ORDER BY id"),
            {"r": world.run_id},
        ).all()
    for wanted, action in (("pending", "approve"), ("approved", "done")):
        for card, status in rows:
            if str(status) == wanted:
                return UUID(str(card)), action
    raise AssertionError(f"no decidable card left for {world.label}")


def cancel_inflight_jobs(world: OrgWorld) -> None:
    """Undo a test's own refresh on the shared fixture: cancel this organization's open jobs."""
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        db.execute(
            sa.text(
                "UPDATE jobs SET status='CANCELLED' WHERE organization_id=:o "
                "AND status IN ('PENDING', 'RUNNING')"
            ),
            {"o": world.org_id},
        )
        db.commit()


def delete_orgs(org_ids: Iterable[UUID], user_ids: Iterable[UUID]) -> None:
    """Remove only this test's organizations (cascade) and users.

    API-06 audit rows have no FK to organizations and block user deletion (ON DELETE RESTRICT),
    and the 0015 triggers refuse DELETE. Like API-06's own test cleanup, the user triggers are
    disabled inside this one transaction, only this test's rows are deleted, and the triggers
    are re-enabled before commit (DDL is transactional, so a failure rolls everything back).
    """
    from sawakli.db.session import SessionLocal

    org_list, user_list = list(org_ids), list(user_ids)
    with SessionLocal() as db:
        try:
            db.execute(sa.text("ALTER TABLE recommendation_audit_log DISABLE TRIGGER USER"))
            for org in org_list:
                db.execute(
                    sa.text("DELETE FROM recommendation_audit_log WHERE organization_id=:org"),
                    {"org": org},
                )
            db.execute(sa.text("ALTER TABLE recommendation_audit_log ENABLE TRIGGER USER"))
            for org in org_list:
                db.execute(sa.text("DELETE FROM organizations WHERE id=:org"), {"org": org})
            for user in user_list:
                db.execute(sa.text("DELETE FROM users WHERE id=:id"), {"id": user})
            db.commit()
        except Exception:
            db.rollback()
            raise


@pytest.fixture(scope="package")
def api(migrated_database: None) -> Generator[TestClient, None, None]:
    from sawakli.api.main import app

    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="package")
def two_orgs(api: TestClient) -> Generator[tuple[OrgWorld, OrgWorld], None, None]:
    """Organizations A and B with different data, a finished analysis run and AI outputs.

    Shared by the API isolation, mutation and leak-canary modules (built once per QA-05 run to
    keep CI time down). Modules that write to it restore what they change (cancel their own
    refresh job, remove planted rows), and checks compare against the database, not run order."""
    worlds: list[OrgWorld] = []
    try:
        worlds.append(build_org(api, "alpha", scale=1))
        worlds.append(build_org(api, "bravo", scale=7))
        alpha, bravo = worlds
        for world in worlds:
            # Positive control for the fixture itself: the real flow produced every output kind.
            assert world.job_status == "SUCCESS", world
            assert len(world.campaign_ids) == 2
            # At least two cards: mutation tests decide on the first and the last separately.
            assert len(world.recommendation_ids) >= 2 and world.anomaly_ids and world.forecast_ids
            assert len(world.simulation_ids) == 3 * len(world.recommendation_ids)
        assert not (alpha.identifiers() & bravo.identifiers())
        yield alpha, bravo
    finally:
        delete_orgs([w.org_id for w in worlds], [w.user_id for w in worlds])


def run_together(
    calls: list[Callable[[], Any]],
    *,
    timeout: float = 120.0,
    stop: threading.Event | None = None,
) -> list[Any]:
    """Start every call at the same instant (barrier) on its own thread; return results in order.

    On timeout, `stop` is set (loops check it) and the threads get 60 s more to exit before the
    test fails, so a hang does not leave live threads running into cleanup or later tests.
    """
    barrier = threading.Barrier(len(calls))
    results: list[Any] = [None] * len(calls)
    errors: list[BaseException] = []

    def runner(index: int, call: Callable[[], Any]) -> None:
        try:
            barrier.wait(timeout=timeout)
            results[index] = call()
        except BaseException as exc:  # noqa: BLE001 - re-raised below in the test thread
            errors.append(exc)

    threads = [
        threading.Thread(target=runner, args=(i, c), daemon=True) for i, c in enumerate(calls)
    ]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    if any(thread.is_alive() for thread in threads):
        if stop is not None:
            stop.set()
            for thread in threads:
                thread.join(60)
        still = sum(thread.is_alive() for thread in threads)
        raise AssertionError(
            f"threads still running after {timeout}s (possible deadlock); {still} did not stop"
        )
    if errors:
        raise errors[0]
    return results


# --------------------------------------------------------------------------------------------
# Restricted database logins (TEST_DATABASE_URL, FU-09)
# --------------------------------------------------------------------------------------------


def guarded_engine() -> Engine:
    scripts = str(Path(__file__).resolve().parents[4] / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from integration_harness import _require_disposable, _verify_connected

    url = sa.engine.make_url(os.environ["TEST_DATABASE_URL"])
    _require_disposable("TEST_DATABASE_URL", url, "_test")
    _verify_connected("TEST_DATABASE_URL", url, "_test")
    return sa.create_engine(url)


@pytest.fixture(scope="module")
def admin_engine(migrated_database: None) -> Generator[Engine, None, None]:
    engine = guarded_engine()
    try:
        yield engine
    finally:
        engine.dispose()


@contextmanager
def restricted_login(admin: Engine, *bundles: str) -> Iterator[Engine]:
    """A disposable LOGIN NOSUPERUSER NOBYPASSRLS role that inherits exactly `bundles`."""
    name = "qa05_" + uuid4().hex
    secret = uuid4().hex  # random, used once, never printed
    allowed = {
        "backend_role",
        "data_layer_role",
        "ai_layer_role",
        "connector_role",
        "worker_role",
        "readonly_role",
    }
    assert set(bundles) <= allowed, bundles
    with admin.begin() as db:
        # Generated identifiers only; DDL cannot take bound parameters.
        db.exec_driver_sql(
            f'CREATE ROLE "{name}" LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE '
            f"INHERIT PASSWORD '{secret}'"
        )
        for bundle in bundles:
            db.exec_driver_sql(f'GRANT {bundle} TO "{name}"')
    engine = sa.create_engine(admin.url.set(username=name, password=secret))
    try:
        with engine.connect() as db:
            attrs = db.execute(
                sa.text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ).one()
            assert tuple(attrs) == (False, False)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as db:
            db.exec_driver_sql(f'DROP OWNED BY "{name}"')
            db.exec_driver_sql(f'DROP ROLE "{name}"')


@dataclass
class DbOrg:
    org_id: UUID
    user_id: UUID
    source_id: UUID
    campaign_id: UUID
    run_id: UUID
    recommendation_id: UUID
    job_id: UUID


def seed_db_org(db: Session, label: str) -> DbOrg:
    """One org with at least one row in every org-owned table (superuser, TEST_DATABASE_URL)."""
    from sawakli.ai import pipeline
    from tests.fixtures.ai06 import seed_pipeline_case

    request = seed_pipeline_case(db)
    outcome = pipeline.run_pipeline(request, cancellation=lambda: False)
    assert (
        str(outcome.status.value if hasattr(outcome.status, "value") else outcome.status)
        == "SUCCESS"
    )
    org = request.organization_id
    source = db.scalar(sa.text("SELECT id FROM data_sources WHERE organization_id=:o"), {"o": org})
    campaign = db.scalar(sa.text("SELECT id FROM campaigns WHERE organization_id=:o"), {"o": org})
    recommendation = db.scalar(
        sa.text("SELECT id FROM recommendations WHERE organization_id=:o LIMIT 1"), {"o": org}
    )
    user = uuid4()
    db.execute(
        sa.text(
            "INSERT INTO users (id, email, hashed_password, name) "
            "VALUES (:id, :email, :hash, :name)"
        ),
        {
            "id": user,
            "email": f"qa05-db-{label}-{user.hex[:8]}@example.test",
            "hash": "qa05-canary-hash-" + label,
            "name": f"QA05 {label}",
        },
    )
    db.execute(
        sa.text(
            "INSERT INTO organization_members (user_id, organization_id, role) "
            "VALUES (:u, :o, 'owner')"
        ),
        {"u": user, "o": org},
    )
    db.execute(
        sa.text(
            "INSERT INTO oauth_connections (id, organization_id, data_source_id, platform, "
            "status) VALUES (:id, :o, :s, 'googleads', 'connected')"
        ),
        {"id": uuid4(), "o": org, "s": source},
    )
    db.execute(
        sa.text(
            "INSERT INTO connector_tokens (id, data_source_id, provider, "
            "access_token_encrypted) VALUES (:id, :s, 'googleads', :blob)"
        ),
        {"id": uuid4(), "s": source, "blob": b"qa05-canary-ciphertext"},
    )
    db.execute(
        sa.text(
            "INSERT INTO execution_logs (id, organization_id, user_id, recommendation_id, "
            "action, approval_reference) VALUES (:id, :o, :u, :r, 'approve', :ref)"
        ),
        {"id": uuid4(), "o": org, "u": user, "r": recommendation, "ref": uuid4()},
    )
    db.execute(
        sa.text(
            "INSERT INTO feature_daily (entity_id, metric_date) SELECT :c, CURRENT_DATE "
            "WHERE NOT EXISTS (SELECT 1 FROM feature_daily WHERE entity_id=:c)"
        ),
        {"c": campaign},
    )
    db.execute(
        sa.text(
            "INSERT INTO ga_events (organization_id, campaign_id, date, sessions, bounces) "
            "VALUES (:o, :c, CURRENT_DATE, 10, 1)"
        ),
        {"o": org, "c": campaign},
    )
    db.execute(
        sa.text(
            "INSERT INTO recommendation_audit_log (organization_id, recommendation_id, user_id, "
            "action, from_status, to_status) VALUES (:o, :r, :u, 'approve', 'pending', "
            "'approved')"
        ),
        {"o": org, "r": recommendation, "u": user},
    )
    db.commit()
    return DbOrg(org, user, source, campaign, request.model_run_id, recommendation, request.job_id)


def delete_db_orgs(admin: Engine, orgs: Iterable[DbOrg]) -> None:
    with admin.begin() as db:
        db.execute(sa.text("ALTER TABLE recommendation_audit_log DISABLE TRIGGER USER"))
        for org in orgs:
            db.execute(
                sa.text("DELETE FROM recommendation_audit_log WHERE organization_id=:o"),
                {"o": org.org_id},
            )
        db.execute(sa.text("ALTER TABLE recommendation_audit_log ENABLE TRIGGER USER"))
        for org in orgs:
            db.execute(sa.text("DELETE FROM organizations WHERE id=:o"), {"o": org.org_id})
            db.execute(sa.text("DELETE FROM users WHERE id=:u"), {"u": org.user_id})


@pytest.fixture(scope="module")
def db_orgs(admin_engine: Engine) -> Generator[tuple[DbOrg, DbOrg], None, None]:
    """Two orgs in TEST_DATABASE_URL with rows in every org-owned table."""
    from sqlalchemy.orm import sessionmaker

    from sawakli.ai import pipeline

    factory = sessionmaker(admin_engine)
    seeded: list[DbOrg] = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pipeline, "SessionLocal", factory)
        try:
            with factory() as db:
                seeded.append(seed_db_org(db, "a"))
                seeded.append(seed_db_org(db, "b"))
            yield seeded[0], seeded[1]
        finally:
            delete_db_orgs(admin_engine, seeded)


# --------------------------------------------------------------------------------------------
# Known-findings reporting (visible in CI logs) and the "registered scope never checked" guard
# --------------------------------------------------------------------------------------------

_EXECUTED_TESTS: set[str] = set()
_QA05_DIR = Path(__file__).resolve().parent


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Remember every QA-05 test function that ran (as 'tests/qa05/<file>::<function>')."""
    if report.when != "call":
        return
    path, _, name = report.nodeid.partition("::")
    if "qa05" in Path(path).parts:
        _EXECUTED_TESTS.add(f"tests/qa05/{Path(path).name}::{name.split('[', 1)[0]}")


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    from tests.qa05 import known_findings

    missing = known_findings.unchecked_scopes(_EXECUTED_TESTS)
    if missing:
        session.config.stash[_UNCHECKED] = missing
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


_UNCHECKED = pytest.StashKey[list[str]]()


def pytest_terminal_summary(terminalreporter: Any, exitstatus: int, config: pytest.Config) -> None:
    from tests.qa05 import known_findings

    real = known_findings.load()  # excludes the registry self-test's synthetic entries
    reported = sorted(
        {r for r in known_findings.REPORTED if r[4] in real}, key=lambda r: (int(r[0][1:]), r[4])
    )
    if reported:
        terminalreporter.section("QA-05 known findings (registered deviations, reported as FAIL)")
        for finding_id, title, owner, task, scope in reported:
            terminalreporter.write_line(
                f"KNOWN FAIL {finding_id}: {title}; owner {owner}; task {task}; scope {dict(scope)}"
            )
    missing = config.stash.get(_UNCHECKED, [])
    if missing:
        terminalreporter.section("QA-05 registry error: registered scope(s) never checked")
        for line in missing:
            terminalreporter.write_line(
                f"UNCHECKED {line} - the finding's tests ran but never checked this scope; "
                "fix the test or remove the scope from known-findings.json"
            )
