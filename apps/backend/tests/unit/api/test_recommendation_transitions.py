"""Integration tests for API-06. They need the Postgres test database."""

from __future__ import annotations

from collections.abc import Generator
from typing import NamedTuple
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from sawakli.api.services import recommendation_decisions as svc

# ASSUMPTION: match the way your other test files import from conftest.
from tests.conftest import auth_header, insert_campaign, login_user, register_user


class Org(NamedTuple):
    id: UUID
    headers: dict[str, str]


# Organizations created by the current test. Cleanup touches only their rows.
_ORG_IDS: list[UUID] = []


def _assert_test_database(db_session: Session) -> None:
    """Safety: never run (or clean) outside a test database."""
    db_name = db_session.scalar(text("SELECT current_database()"))
    assert str(db_name).endswith("_test"), f"refusing to run against database {db_name}"


@pytest.fixture(autouse=True)
def _clean_audit_log(client: TestClient, db_session: Session) -> Generator[None, None, None]:
    """Empty the audit table before `client` teardown deletes users.

    Audit rows block that delete (FK RESTRICT), and the triggers block deleting
    audit rows, so the triggers are switched off for this cleanup only.

    The database-name check runs at setup, so a misconfigured database fails
    before the test writes anything, instead of leaving audit rows behind.
    """
    _assert_test_database(db_session)  # fail before the test writes anything
    try:
        yield
    finally:
        db_session.rollback()  # release locks held by this test's reads
        _assert_test_database(db_session)

        db_session.execute(text("ALTER TABLE recommendation_audit_log DISABLE TRIGGER USER"))
        try:
            for org_id in _ORG_IDS:
                db_session.execute(
                    text("DELETE FROM recommendation_audit_log WHERE organization_id = :org"),
                    {"org": org_id},
                )
        finally:
            db_session.execute(text("ALTER TABLE recommendation_audit_log ENABLE TRIGGER USER"))

        # Remove seeded rows so the `client` teardown can delete the organizations.
        for org_id in _ORG_IDS:
            for table in ("recommendations", "model_runs", "campaigns", "data_sources"):
                db_session.execute(
                    text(f"DELETE FROM {table} WHERE organization_id = :org"), {"org": org_id}
                )
        db_session.commit()
        _ORG_IDS.clear()


def make_org(client: TestClient, db_session: Session) -> Org:
    from sawakli.db.models.organization_member import OrganizationMember
    from sawakli.db.models.user import User

    email = f"{uuid4().hex}@example.com"
    password = "Str0ng-test-password!"
    register_user(
        client, name="Tester", email=email, password=password, organization_name=uuid4().hex
    )
    # ASSUMPTION: the login response key is "access_token".
    token = str(login_user(client, email=email, password=password)["access_token"])
    # ASSUMPTION: these ORM attribute names.
    org_id = db_session.scalar(
        select(OrganizationMember.organization_id)
        .join(User, User.id == OrganizationMember.user_id)
        .where(User.email == email)
    )
    assert org_id is not None
    _ORG_IDS.append(org_id)
    return Org(org_id, auth_header(token))


def seed_recommendation(db_session: Session, org_id: UUID, status: str = "pending") -> UUID:
    """Insert a campaign, a model run and one recommendation card."""
    campaign_id = insert_campaign(db_session, org_id)
    run_id = uuid4()  # model_runs.id has no database default
    db_session.execute(
        text("INSERT INTO model_runs (id, organization_id) VALUES (:id, :org)"),
        {"id": run_id, "org": org_id},
    )
    rec_id = uuid4()
    db_session.execute(
        text(
            "INSERT INTO recommendations "
            "(id, model_run_id, organization_id, campaign_id, problem, status) "
            "VALUES (:id, :run, :org, :campaign, 'Test problem', "
            "CAST(:status AS recommendation_status_enum))"
        ),
        {"id": rec_id, "run": run_id, "org": org_id, "campaign": campaign_id, "status": status},
    )
    db_session.commit()
    return rec_id


def status_of(db_session: Session, rec_id: UUID) -> str:
    value = db_session.scalar(
        text("SELECT status FROM recommendations WHERE id = :id"), {"id": rec_id}
    )
    return str(value)


def audit_rows(db_session: Session, rec_id: UUID) -> list[tuple[str, str, str]]:
    rows = db_session.execute(
        text(
            "SELECT action, from_status, to_status FROM recommendation_audit_log "
            "WHERE recommendation_id = :id"
        ),
        {"id": rec_id},
    )
    return [(str(r.action), str(r.from_status), str(r.to_status)) for r in rows]


def post_decision(client: TestClient, org: Org, rec_id: UUID, action: str):  # type: ignore[no-untyped-def]
    return client.post(
        f"/api/recommendations/{rec_id}/decision", json={"action": action}, headers=org.headers
    )


@pytest.mark.parametrize(
    ("start", "action", "end"),
    [
        ("pending", "approve", "approved"),
        ("pending", "reject", "rejected"),
        ("approved", "done", "marked_done"),
    ],
)
def test_valid_move_writes_one_audit_row(
    client: TestClient, db_session: Session, start: str, action: str, end: str
) -> None:
    org = make_org(client, db_session)
    rec_id = seed_recommendation(db_session, org.id, start)

    response = post_decision(client, org, rec_id, action)

    assert response.status_code == 200, response.text
    assert response.json()["card"]["status"] == end
    assert status_of(db_session, rec_id) == end
    assert audit_rows(db_session, rec_id) == [(action, start, end)]


def test_invalid_move_is_409_and_writes_nothing(client: TestClient, db_session: Session) -> None:
    org = make_org(client, db_session)
    rec_id = seed_recommendation(db_session, org.id)

    response = post_decision(client, org, rec_id, "done")

    assert response.status_code == 409
    assert response.json() == {"detail": "transition_not_allowed"}
    assert status_of(db_session, rec_id) == "pending"
    assert audit_rows(db_session, rec_id) == []


def test_other_orgs_card_is_404(client: TestClient, db_session: Session) -> None:
    owner = make_org(client, db_session)
    outsider = make_org(client, db_session)
    rec_id = seed_recommendation(db_session, owner.id)

    response = post_decision(client, outsider, rec_id, "approve")

    assert response.status_code == 404
    assert response.json() == {"detail": "recommendation_not_found"}
    assert status_of(db_session, rec_id) == "pending"
    assert audit_rows(db_session, rec_id) == []


def test_failed_audit_insert_rolls_back_status(client: TestClient, db_session: Session) -> None:
    org = make_org(client, db_session)
    rec_id = seed_recommendation(db_session, org.id)

    # A user id that does not exist breaks the audit insert (foreign key).
    with pytest.raises(IntegrityError):
        svc.decide(db_session, org.id, uuid4(), rec_id, "approve", None)

    assert status_of(db_session, rec_id) == "pending"
    assert audit_rows(db_session, rec_id) == []


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE recommendation_audit_log SET note = 'changed'",
        "DELETE FROM recommendation_audit_log",
        "TRUNCATE recommendation_audit_log",
    ],
)
def test_audit_log_cannot_be_changed(
    client: TestClient, db_session: Session, statement: str
) -> None:
    org = make_org(client, db_session)
    rec_id = seed_recommendation(db_session, org.id)
    assert post_decision(client, org, rec_id, "approve").status_code == 200

    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text(statement))
    db_session.rollback()

    assert audit_rows(db_session, rec_id) == [("approve", "pending", "approved")]


def test_concurrent_change_is_409(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = make_org(client, db_session)
    rec_id = seed_recommendation(db_session, org.id)

    class RacingTransitions(dict[tuple[str, str], str]):
        # Runs after the service read the status and before it updates.
        def get(self, key, default=None):  # type: ignore[no-untyped-def, override]
            db_session.execute(
                text("UPDATE recommendations SET status = 'rejected' WHERE id = :id"),
                {"id": rec_id},
            )
            db_session.commit()
            return super().get(key, default)

    monkeypatch.setattr(svc, "TRANSITIONS", RacingTransitions(svc.TRANSITIONS))

    response = post_decision(client, org, rec_id, "approve")

    assert response.status_code == 409
    assert response.json() == {"detail": "concurrent_change"}
    assert status_of(db_session, rec_id) == "rejected"
    assert audit_rows(db_session, rec_id) == []


def test_extra_body_field_is_422(client: TestClient, db_session: Session) -> None:
    org = make_org(client, db_session)

    response = client.post(
        f"/api/recommendations/{uuid4()}/decision",
        json={"action": "approve", "organization_id": str(uuid4())},
        headers=org.headers,
    )

    assert response.status_code == 422
