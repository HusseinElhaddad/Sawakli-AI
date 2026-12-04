"""QA-05 WS3 (DoD-2): secrets never leave the API.

A known password hash and a known token ciphertext are planted for the caller's own
organization. Every authenticated GET route and the CSV export are then called as that user,
and neither canary (nor any hash/ciphertext-looking field) may appear in any response.
The response schemas must expose no password, hash, encrypted-token or raw-payload field;
the login `access_token` is the one expected credential in a response.
"""

from __future__ import annotations

import re
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from tests.qa05.conftest import OrgWorld, cancel_inflight_jobs, decidable_card

HASH_CANARY = "$2b$12$QA05canaryHASHqa05canaryHASHqa05canaryHASHqa05cana"
TOKEN_CANARY = b"QA05-token-ciphertext-canary"
TODAY = datetime.now(UTC).date()
RANGE = {
    "from": (TODAY - timedelta(days=40)).isoformat(),
    "to": (TODAY + timedelta(days=2)).isoformat(),
}


@pytest.fixture(scope="module")
def planted(two_orgs: tuple[OrgWorld, OrgWorld]) -> Generator[OrgWorld, None, None]:
    """Plant the canaries in the shared organization A; remove exactly what was planted."""
    world = two_orgs[0]
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        # A second user of the same organization carries the hash canary, so the caller's own
        # login keeps working. The caller's org also gets an encrypted-token row.
        other_user = uuid4()
        db.execute(
            sa.text(
                "INSERT INTO users (id, email, hashed_password, name) "
                "VALUES (:id, :e, :h, 'QA05 canary colleague')"
            ),
            {
                "id": other_user,
                "e": f"qa05-canary-{other_user.hex[:8]}@example.test",
                "h": HASH_CANARY,
            },
        )
        db.execute(
            sa.text(
                "INSERT INTO organization_members (user_id, organization_id, role) "
                "VALUES (:u, :o, 'member')"
            ),
            {"u": other_user, "o": world.org_id},
        )
        token_row = uuid4()
        db.execute(
            sa.text(
                "INSERT INTO connector_tokens (id, data_source_id, provider, "
                "access_token_encrypted, refresh_token_encrypted) "
                "VALUES (:id, :s, 'googleads', :t, :t)"
            ),
            {"id": token_row, "s": world.source_id, "t": TOKEN_CANARY},
        )
        db.commit()
    try:
        yield world
    finally:
        cancel_inflight_jobs(world)
        with SessionLocal() as db:
            db.execute(sa.text("DELETE FROM connector_tokens WHERE id=:id"), {"id": token_row})
            db.execute(
                sa.text("DELETE FROM organization_members WHERE user_id=:u"), {"u": other_user}
            )
            db.execute(sa.text("DELETE FROM users WHERE id=:u"), {"u": other_user})
            db.commit()


def _get_routes(world: OrgWorld) -> list[tuple[str, dict[str, str] | None]]:
    c = world.campaign_ids[0]
    return [
        ("/api/auth/me", None),
        (f"/api/orgs/{world.org_id}/campaigns", None),
        (f"/api/orgs/{world.org_id}/campaigns/{c}", None),
        (f"/api/orgs/{world.org_id}/campaigns/{c}/metrics", RANGE),
        (f"/api/orgs/{world.org_id}/export", RANGE),
        ("/api/ai/status", None),
        ("/api/forecasts", None),
        ("/api/anomalies", None),
        ("/api/recommendations", None),
        (f"/api/recommendations/{world.recommendation_ids[0]}/simulations", None),
        ("/api/jobs", None),
        (f"/api/jobs/{world.job_id}/status", None),
    ]


def test_no_secret_appears_in_any_get_response_or_the_export(
    api: TestClient, planted: OrgWorld
) -> None:
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:  # positive control: the canaries really are in the database
        assert (
            db.scalar(
                sa.text("SELECT count(*) FROM users WHERE hashed_password=:h"), {"h": HASH_CANARY}
            )
            == 1
        )
        assert (
            db.scalar(
                sa.text("SELECT count(*) FROM connector_tokens WHERE access_token_encrypted=:t"),
                {"t": TOKEN_CANARY},
            )
            == 1
        )

    token_text = TOKEN_CANARY.decode()
    bcrypt_like = re.compile(r"\$2[aby]\$\d\d\$")
    for path, params in _get_routes(planted):
        response = api.get(path, params=params, headers=planted.headers)
        assert response.status_code == 200, f"{path}: {response.status_code}"
        assert response.content, path  # non-empty body, so the check is not vacuous
        body = response.text
        assert HASH_CANARY not in body and token_text not in body, path
        assert not bcrypt_like.search(body), f"{path} returned a bcrypt-looking value"
        assert "hashed_password" not in body and "_encrypted" not in body, path


def test_no_secret_appears_in_auth_or_write_responses(api: TestClient, planted: OrgWorld) -> None:
    """Register, login, setup, upload and decision responses are scanned the same way."""
    from tests.qa05.conftest import PASSWORD, campaign_csv

    token_text = TOKEN_CANARY.decode()
    bcrypt_like = re.compile(r"\$2[aby]\$\d\d\$")
    card, action = decidable_card(planted)
    setup = api.post("/api/connectors/setup", headers=planted.headers)
    responses = {
        "login": api.post("/api/auth/login", json={"email": planted.email, "password": PASSWORD}),
        "setup": setup,
        "upload": api.post(
            f"/api/connectors/csv/{planted.source_id}/upload",
            headers=planted.headers,
            files={
                "file": ("x.csv", campaign_csv([planted.campaign_names[0]], days=2), "text/csv")
            },
        ),
        "decision": api.post(
            f"/api/recommendations/{card}/decision",
            json={"action": action},
            headers=planted.headers,
        ),
    }
    for name, response in responses.items():
        assert response.status_code in {200, 201}, f"{name}: {response.status_code}"
        body = response.text
        assert body, name  # positive control: a real response body was scanned
        assert HASH_CANARY not in body and token_text not in body, name
        assert not bcrypt_like.search(body), f"{name} returned a bcrypt-looking value"
        assert PASSWORD not in body, f"{name} echoed the password"
        assert "hashed_password" not in body and "_encrypted" not in body, name


def test_openapi_exposes_no_secret_fields() -> None:
    from sawakli.api.main import app

    schemas = app.openapi()["components"]["schemas"]
    found = sorted(
        f"{name}.{prop}"
        for name, schema in schemas.items()
        for prop in schema.get("properties", {})
        if re.search(r"pass|hash|token|secret|payload|encrypt|raw", prop, re.I)
    )
    # Requests carry the user's password in; the login response carries the session token out.
    assert found == [
        "LoginRequest.password",
        "LoginResponse.access_token",
        "LoginResponse.token_type",
        "RegisterRequest.password",
    ]
