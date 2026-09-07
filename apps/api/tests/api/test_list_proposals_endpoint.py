"""GET /v1/schedules (docs/specs/proposal-history.md section 7.2, decision D10): bounded,
newest-first summaries with an optional operating_day filter and a truncated flag; no cursor,
no search, no writes.
"""

from typing import Any, cast

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dispatch_api.api.persistence.models import RoutingSnapshotRow
from tests.fakes import FAKE_PROVIDER_IDENTITY

from .conftest import small_request_body
from .test_get_proposal_endpoint import _approve, _generate, _row_counts


def _list(client: TestClient, **params: object) -> dict[str, Any]:
    response = client.get("/v1/schedules", params=cast(dict[str, Any], params))
    assert response.status_code == 200, response.text
    return cast(dict[str, Any], response.json())


def _other_day_body() -> dict[str, object]:
    body = small_request_body()
    text = str(body).replace("2026-05-01", "2026-05-02")
    import ast

    return cast(dict[str, object], ast.literal_eval(text))


def test_list_returns_summaries_newest_first_with_counts_and_approval_state(
    client: TestClient, db_session: Session
) -> None:
    first = _generate(client)
    second = _generate(client)
    _approve(client, second, key="approve-second")

    listed = _list(client)
    assert listed["limit"] == 50
    assert listed["truncated"] is False
    ids = [p["proposal_id"] for p in listed["proposals"]]
    assert ids == [second["proposal_id"], first["proposal_id"]]

    newest = listed["proposals"][0]
    assert newest["kind"] == "generated"
    assert newest["proposal_version"] == 1
    assert newest["operating_day"] == "2026-05-01"
    assert newest["objective_set"] == "dispatch-scheduling-so1-so2-v1"
    assert newest["input_fingerprint"] == second["metadata"]["input_fingerprint"]
    assert newest["proposal_fingerprint"] == second["metadata"]["proposal_fingerprint"]
    assert newest["scheduled_count"] == 1
    assert newest["unscheduled_count"] == 0
    assert newest["total_trip_count"] == 1
    assert newest["approval_status"] == "approved"
    assert newest["approval_id"]
    assert newest["provider_name"] == FAKE_PROVIDER_IDENTITY.provider_name
    assert newest["provider_version"] == FAKE_PROVIDER_IDENTITY.provider_version
    assert newest["routing_mode"] == FAKE_PROVIDER_IDENTITY.routing_mode
    snapshot_rows = {str(r.proposal_id): r for r in db_session.query(RoutingSnapshotRow).all()}
    assert newest["routing_snapshot_fingerprint"] == (
        snapshot_rows[second["proposal_id"]].routing_snapshot_fingerprint
    )

    oldest = listed["proposals"][1]
    assert oldest["approval_status"] == "not_approved"
    assert oldest["approval_id"] is None


def test_list_filters_by_operating_day(client: TestClient) -> None:
    may_first = _generate(client)
    other = client.post("/v1/schedules/generate", json=_other_day_body())
    assert other.status_code == 201

    listed = _list(client, operating_day="2026-05-01")
    assert [p["proposal_id"] for p in listed["proposals"]] == [may_first["proposal_id"]]
    assert _list(client, operating_day="2026-05-02")["proposals"][0]["operating_day"] == (
        "2026-05-02"
    )
    assert _list(client, operating_day="2026-05-03")["proposals"] == []


def test_list_is_bounded_and_reports_truncation(client: TestClient) -> None:
    for _ in range(3):
        _generate(client)

    page = _list(client, limit=2)
    assert page["limit"] == 2
    assert len(page["proposals"]) == 2
    assert page["truncated"] is True

    full = _list(client, limit=3)
    assert len(full["proposals"]) == 3
    assert full["truncated"] is False


def test_list_rejects_out_of_range_limits(client: TestClient) -> None:
    for bad in (0, 201, -1):
        response = client.get("/v1/schedules", params={"limit": bad})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"
    assert client.get("/v1/schedules", params={"operating_day": "yesterday"}).status_code == 422


def test_list_includes_legacy_proposals_with_null_provider_fields(
    client: TestClient, db_session: Session
) -> None:
    created = _generate(client)
    db_session.query(RoutingSnapshotRow).delete()
    db_session.commit()

    listed = _list(client)
    assert len(listed["proposals"]) == 1
    row = listed["proposals"][0]
    assert row["proposal_id"] == created["proposal_id"]
    assert row["routing_snapshot_fingerprint"] is None
    assert row["provider_name"] is None
    assert row["provider_version"] is None
    assert row["routing_mode"] is None
    assert row["scheduled_count"] == 1


def test_list_empty_database_returns_empty_page(client: TestClient) -> None:
    assert _list(client) == {"proposals": [], "limit": 50, "truncated": False}


def test_list_writes_nothing(client: TestClient, db_session: Session) -> None:
    _generate(client)
    before = _row_counts(db_session)
    _list(client)
    _list(client, operating_day="2026-05-01", limit=1)
    assert _row_counts(db_session) == before
