"""QA-05 WS1 (DoD-1): bad credentials get 401 on a protected route of every router.

Positive control in the same test: the same request with the organization's valid token is
not rejected (2xx, or the route's own 404 for a random id, which only happens after auth).
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from jose import jwt

from tests.qa05.conftest import OrgWorld, build_org, delete_orgs


@pytest.fixture(scope="module")
def orgs(api: TestClient) -> Generator[tuple[OrgWorld, OrgWorld], None, None]:
    """The caller's organization and a second, real organization the caller is not a member of."""
    worlds: list[OrgWorld] = []
    try:
        worlds.append(build_org(api, "auth", analyse=False))
        worlds.append(build_org(api, "stranger", analyse=False))
        yield worlds[0], worlds[1]
    finally:
        delete_orgs([w.org_id for w in worlds], [w.user_id for w in worlds])


def _b64(data: dict[str, object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _claims(world: OrgWorld, **override: object) -> dict[str, object]:
    claims: dict[str, object] = {
        "sub": str(world.user_id),
        "org_id": str(world.org_id),
        "exp": datetime.now(UTC) + timedelta(minutes=10),
    }
    claims.update(override)
    return claims


def bad_headers(world: OrgWorld, stranger: OrgWorld) -> dict[str, dict[str, str]]:
    from sawakli.core.config import settings

    secret = settings.jwt_secret
    exp = int((datetime.now(UTC) + timedelta(minutes=10)).timestamp())
    unsigned = (
        _b64({"alg": "none", "typ": "JWT"})
        + "."
        + _b64({"sub": str(world.user_id), "org_id": str(world.org_id), "exp": exp})
        + "."
    )
    return {
        "missing": {},
        "malformed": {"Authorization": "Bearer not-a-jwt"},
        "wrong_scheme": {"Authorization": f"Basic {world.token}"},
        "wrong_signature": {
            "Authorization": "Bearer " + jwt.encode(_claims(world), secret + "-other", "HS256")
        },
        "expired": {
            "Authorization": "Bearer "
            + jwt.encode(
                _claims(world, exp=datetime.now(UTC) - timedelta(minutes=1)), secret, "HS256"
            )
        },
        "alg_none": {"Authorization": f"Bearer {unsigned}"},
        "unknown_user": {
            # Correctly signed, but for a user that does not exist.
            "Authorization": "Bearer "
            + jwt.encode(_claims(world, sub=str(uuid4())), secret, "HS256")
        },
        "not_a_member": {
            # Correctly signed for a REAL user and a REAL organization, but the user is not a
            # member of that organization: only the membership check can reject this.
            "Authorization": "Bearer "
            + jwt.encode(_claims(world, org_id=str(stranger.org_id)), secret, "HS256")
        },
    }


Call = Callable[[TestClient, OrgWorld, dict[str, str]], httpx.Response]

ROUTERS: dict[str, tuple[Call, set[int]]] = {
    "auth": (lambda c, w, h: c.get("/api/auth/me", headers=h), {200}),
    "campaigns": (lambda c, w, h: c.get(f"/api/orgs/{w.org_id}/campaigns", headers=h), {200}),
    "export": (
        lambda c, w, h: c.get(
            f"/api/orgs/{w.org_id}/export",
            params={"from": "2026-01-01", "to": "2026-01-31"},
            headers=h,
        ),
        {200},
    ),
    "ai_outputs": (lambda c, w, h: c.get("/api/forecasts", headers=h), {200}),
    "recommendation_decisions": (
        lambda c, w, h: c.post(
            f"/api/recommendations/{uuid4()}/decision", json={"action": "approve"}, headers=h
        ),
        {404},
    ),
    "connectors": (lambda c, w, h: c.post("/api/connectors/setup", headers=h), {201}),
    "jobs": (lambda c, w, h: c.get("/api/jobs", headers=h), {200}),
    "analysis": (lambda c, w, h: c.post("/api/analysis/refresh", json={}, headers=h), {202}),
}

CASES = [
    "missing",
    "malformed",
    "wrong_scheme",
    "wrong_signature",
    "expired",
    "alg_none",
    "unknown_user",
    "not_a_member",
]


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("router", sorted(ROUTERS))
def test_bad_credentials_are_401(
    api: TestClient, orgs: tuple[OrgWorld, OrgWorld], router: str, case: str
) -> None:
    org, stranger = orgs
    call, ok_statuses = ROUTERS[router]

    good = call(api, org, org.headers)  # positive control: auth itself passes
    assert good.status_code in ok_statuses, good.text

    bad = call(api, org, bad_headers(org, stranger)[case])
    assert bad.status_code == 401, f"{router}/{case}: {bad.status_code} {bad.text}"
    assert bad.json() == {"detail": "Not authenticated"}
