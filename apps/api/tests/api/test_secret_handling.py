"""Raw bearer tokens never persist or leak (docs/specs/access-control.md section 17): not in any
database row, audit payload, API response, exception message, log record, or generated export
artifact. Only the SHA-256 hash is stored. Also covers the bootstrap CLI, which is the one place
a raw token is ever produced.
"""

import json
import logging
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api.auth import TOKEN_PREFIX, hash_api_token
from dispatch_api.api.persistence.legacy import LEGACY_ORGANIZATION_ID, LEGACY_ORGANIZATION_NAME
from dispatch_api.api.persistence.models import ApiCredentialRow
from scripts.bootstrap_api_credential import bootstrap
from scripts.bootstrap_api_credential import main as bootstrap_main

from .conftest import SeededCredential, small_request_body


def _every_row_as_text(session: Session) -> str:
    """Every column of every table, rendered to text, so a leaked token anywhere is caught."""
    bind = session.get_bind()
    chunks: list[str] = []
    for table in inspect(bind).get_table_names():
        for row in session.execute(text(f'SELECT * FROM "{table}"')).mappings():
            chunks.append(json.dumps({k: str(v) for k, v in row.items()}, sort_keys=True))
    return "\n".join(chunks)


def _run_full_flow(client: TestClient) -> list[Any]:
    """Generate -> approve -> export -> GET detail -> list, collecting every response."""
    created = client.post("/v1/schedules/generate", json=small_request_body())
    assert created.status_code == 201
    proposal = created.json()
    approved = client.post(
        f"/v1/schedules/{proposal['proposal_id']}/approve",
        json={
            "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
            "note": "secret handling flow",
        },
        headers={"Idempotency-Key": "secret-approve"},
    )
    assert approved.status_code == 201
    exported = client.post(
        f"/v1/schedules/{proposal['proposal_id']}/exports",
        json={
            "expected_proposal_fingerprint": proposal["metadata"]["proposal_fingerprint"],
            "expected_input_fingerprint": proposal["metadata"]["input_fingerprint"],
        },
        headers={"Idempotency-Key": "secret-export"},
    )
    assert exported.status_code == 200
    detail = client.get(f"/v1/schedules/{proposal['proposal_id']}")
    listed = client.get("/v1/schedules")
    return [created, approved, exported, detail, listed]


def test_only_the_hash_is_persisted(org_a: SeededCredential, db_session: Session) -> None:
    row = db_session.get(ApiCredentialRow, org_a.credential_id)
    assert row is not None
    assert row.token_hash == hash_api_token(org_a.token)
    assert len(row.token_hash) == 64 and row.token_hash != org_a.token
    assert org_a.token.startswith(TOKEN_PREFIX)
    assert org_a.token not in _every_row_as_text(db_session)


def test_raw_token_appears_in_no_row_response_artifact_or_log(
    client: TestClient,
    org_a: SeededCredential,
    org_b: SeededCredential,
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    responses = _run_full_flow(client)

    for response in responses:
        assert org_a.token not in response.text
        assert org_a.token not in str(dict(response.headers))
        assert org_b.token not in response.text
    zip_bytes = responses[2].content
    assert org_a.token.encode() not in zip_bytes

    db_session.expire_all()
    dump = _every_row_as_text(db_session)
    assert org_a.token not in dump
    assert org_b.token not in dump
    assert hash_api_token(org_a.token) in dump  # the hash is what is stored

    assert org_a.token not in caplog.text
    assert org_b.token not in caplog.text


def test_raw_token_never_appears_in_error_paths(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    anonymous_client: TestClient,
    org_a: SeededCredential,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    def failing(*args: object, **kwargs: object) -> None:
        raise RuntimeError(f"simulated outage while holding {org_a.token}")

    monkeypatch.setattr("dispatch_api.api.routers.schedules.insert_proposal", failing)
    failed = client.post("/v1/schedules/generate", json=small_request_body())
    assert failed.status_code == 500
    assert failed.json()["error"]["code"] == "PERSISTENCE_FAILED"
    assert org_a.token not in failed.text
    assert "simulated outage" not in failed.text  # no raw exception text either

    rejected = anonymous_client.get(
        "/v1/schedules", headers={"Authorization": f"Bearer {org_a.token}x"}
    )
    assert rejected.status_code == 401
    assert org_a.token not in rejected.text
    assert org_a.token not in caplog.text


# --- bootstrap CLI --------------------------------------------------------------------------------


def test_bootstrap_cli_prints_the_token_once_and_stores_only_its_hash(
    db_url: str,
    migrated_session_factory: sessionmaker[Session],
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = bootstrap_main(
        ["--organization-name", "cli-org", "--actor-id", "cli-actor", "--database-url", db_url]
    )
    assert code == 0
    record = json.loads(capsys.readouterr().out)
    assert set(record) == {
        "organization_id",
        "organization_name",
        "organization_created",
        "credential_id",
        "actor_id",
        "token",
    }
    assert record["organization_created"] == "true"
    assert record["token"].startswith(TOKEN_PREFIX)

    session = migrated_session_factory()
    try:
        row = session.get(ApiCredentialRow, uuid.UUID(record["credential_id"]))
        assert row is not None
        assert row.token_hash == hash_api_token(record["token"])
        assert row.actor_id == "cli-actor"
        assert record["token"] not in _every_row_as_text(session)
    finally:
        session.close()

    # A second credential for the same organization reuses it -- never a duplicate tenant.
    second = bootstrap(organization_name="cli-org", actor_id="cli-actor-2", database_url=db_url)
    assert second["organization_id"] == record["organization_id"]
    assert second["organization_created"] == "false"
    assert second["token"] != record["token"]


def test_bootstrap_for_the_legacy_organization_reuses_the_migrated_row(
    db_url: str, migrated_session_factory: sessionmaker[Session]
) -> None:
    record = bootstrap(
        organization_name=LEGACY_ORGANIZATION_NAME, actor_id="legacy-reader", database_url=db_url
    )
    assert record["organization_id"] == str(LEGACY_ORGANIZATION_ID)
    assert record["organization_created"] == "false"


def test_bootstrap_rejects_blank_inputs(
    db_url: str, migrated_session_factory: sessionmaker[Session]
) -> None:
    with pytest.raises(ValueError):
        bootstrap(organization_name="  ", actor_id="x", database_url=db_url)
    with pytest.raises(ValueError):
        bootstrap(organization_name="x", actor_id="", database_url=db_url)
