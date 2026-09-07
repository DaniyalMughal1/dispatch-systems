"""Authentication failure and success behavior (docs/specs/access-control.md sections 4, 16).

Every failure mode -- no header, malformed scheme, empty token, wrong prefix, unknown token,
disabled token -- must return the identical 401 UNAUTHENTICATED envelope so nothing reveals
whether a token or an organization exists; a valid credential for either organization works;
/healthz stays open; responses never carry a hash or lookup detail.
"""

import secrets
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dispatch_api.api.auth import TOKEN_PREFIX
from dispatch_api.api.persistence.models import ApiCredentialRow, AuditEventRow

from .conftest import ClientFor, SeededCredential, small_request_body

_PROTECTED_ROUTES: list[tuple[str, str, dict[str, Any]]] = [
    ("POST", "/v1/schedules/generate", {"json": {}}),
    ("POST", "/v1/schedules/simulate", {"json": {}}),
    ("POST", "/v1/schedules/compare", {"json": {}}),
    ("POST", "/v1/schedules/11111111-1111-1111-1111-111111111111/overrides/simulate", {"json": {}}),
    ("POST", "/v1/schedules/11111111-1111-1111-1111-111111111111/approve", {"json": {}}),
    ("POST", "/v1/schedules/11111111-1111-1111-1111-111111111111/exports", {"json": {}}),
    ("GET", "/v1/schedules/11111111-1111-1111-1111-111111111111", {}),
    ("GET", "/v1/schedules", {}),
    ("POST", "/v1/imports/csv", {"files": {"trips": ("trips.csv", b"a,b\n", "text/csv")}}),
]


def _assert_uniform_401(response: Any) -> dict[str, Any]:
    assert response.status_code == 401, response.text
    assert response.headers.get("WWW-Authenticate") == "Bearer"
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert error["code"] == "UNAUTHENTICATED"
    assert error["message"] == "authentication required"
    assert error["details"] is None
    assert error["correlation_id"]
    return dict(error)


@pytest.mark.parametrize("method,path,kwargs", _PROTECTED_ROUTES)
def test_every_v1_route_rejects_a_request_with_no_credential(
    anonymous_client: TestClient, method: str, path: str, kwargs: dict[str, Any]
) -> None:
    response = anonymous_client.request(method, path, **kwargs)
    _assert_uniform_401(response)


@pytest.mark.parametrize(
    "authorization",
    [
        "Basic dXNlcjpwYXNz",
        "Token dsk_abcdefghijklmnopqrstuvwxyz",
        "Bearer",
        "Bearer ",
        "Bearer    ",
        "Bearer not-a-dispatch-token",
        "Bearer dsk_",
        f"Bearer {TOKEN_PREFIX}{secrets.token_urlsafe(32)}",  # well-formed, unknown
        "Bearer 0" * 8,
    ],
    ids=[
        "basic-scheme",
        "token-scheme",
        "bearer-no-token",
        "bearer-empty",
        "bearer-blank",
        "wrong-prefix",
        "prefix-only",
        "unknown-token",
        "garbage",
    ],
)
def test_malformed_or_unknown_credentials_all_yield_the_same_401(
    anonymous_client: TestClient, authorization: str
) -> None:
    response = anonymous_client.get("/v1/schedules", headers={"Authorization": authorization})
    _assert_uniform_401(response)
    presented = authorization.split(" ", 1)[-1].strip()
    if presented:
        assert presented not in response.text  # the presented secret is never echoed


def test_disabled_credential_fails_exactly_like_an_unknown_one(
    client_for: ClientFor, org_a: SeededCredential, db_session: Session
) -> None:
    client = client_for(org_a)
    assert client.get("/v1/schedules").status_code == 200

    row = db_session.get(ApiCredentialRow, org_a.credential_id)
    assert row is not None
    row.disabled_at = datetime.now(UTC)
    db_session.commit()

    disabled = client.get("/v1/schedules")
    unknown = client.get(
        "/v1/schedules",
        headers={"Authorization": f"Bearer {TOKEN_PREFIX}{secrets.token_urlsafe(32)}"},
    )
    disabled_error = _assert_uniform_401(disabled)
    unknown_error = _assert_uniform_401(unknown)
    del disabled_error["correlation_id"], unknown_error["correlation_id"]
    assert disabled_error == unknown_error


def test_valid_credentials_for_both_organizations_authenticate(
    client: TestClient, client_b: TestClient
) -> None:
    assert client.get("/v1/schedules").status_code == 200
    assert client_b.get("/v1/schedules").status_code == 200
    created = client.post("/v1/schedules/generate", json=small_request_body())
    assert created.status_code == 201


def test_healthz_stays_open(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unauthenticated_requests_write_no_audit_row_and_leak_no_lookup_detail(
    anonymous_client: TestClient, db_session: Session, org_a: SeededCredential
) -> None:
    before = db_session.query(AuditEventRow).count()
    response = anonymous_client.post("/v1/schedules/generate", json=small_request_body())
    _assert_uniform_401(response)
    db_session.expire_all()
    assert db_session.query(AuditEventRow).count() == before
    lowered = response.text.lower()
    for forbidden in ("hash", "credential", "organization", "sha256", "token_hash", "disabled"):
        assert forbidden not in lowered
    assert org_a.token not in response.text


def test_correlation_id_is_echoed_on_401(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/v1/schedules", headers={"Correlation-ID": "corr-auth-1"})
    assert response.status_code == 401
    assert response.headers["Correlation-ID"] == "corr-auth-1"
    assert response.json()["error"]["correlation_id"] == "corr-auth-1"


def test_openapi_documents_the_bearer_scheme_without_exposing_anything(
    anonymous_client: TestClient,
) -> None:
    schema = anonymous_client.get("/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert any(v.get("scheme") == "bearer" for v in schemes.values())
