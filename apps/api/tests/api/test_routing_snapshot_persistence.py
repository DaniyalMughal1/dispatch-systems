"""Routing snapshot persistence and transaction semantics (docs/specs/proposal-history.md
sections 5, 9; decisions D4, D6): every proposal-creation path persists exactly one snapshot in
the same transaction as the proposal, every failure path leaves no false success, and the
idempotency contract still resolves to the same proposal and its same immutable snapshot.
"""

import ast
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from dispatch_api.api.persistence.models import (
    AuditEventRow,
    IdempotencyRecordRow,
    ProposalRow,
    RoutingSnapshotRow,
)
from dispatch_api.models import Location, TravelEstimate
from dispatch_api.services.routing_snapshot import (
    ROUTING_SNAPSHOT_SCHEMA_VERSION,
    RecordingTravelTimeProvider,
    RoutingSnapshot,
    RoutingSnapshotInconsistentError,
    compute_routing_snapshot_fingerprint,
    routing_snapshot_from_canonical_json,
)
from dispatch_api.travel import TravelProviderIdentity, TravelTimeProvider
from tests.fakes import FAKE_PROVIDER_IDENTITY, FakeTravelTimeProvider

from .conftest import SeededCredential, small_request_body

_ROUTERS_DIR = Path(__file__).resolve().parents[2] / "src" / "dispatch_api" / "api" / "routers"

ClientFactory = Callable[[TravelTimeProvider], TestClient]


def _snapshot_rows(session: Session) -> list[RoutingSnapshotRow]:
    return session.query(RoutingSnapshotRow).all()


def _override_body(baseline: dict[str, Any]) -> dict[str, object]:
    return {
        "baseline_proposal_fingerprint": baseline["metadata"]["proposal_fingerprint"],
        "changes": [
            {
                "change_type": "trip_pickup_window",
                "trip_id": "trip-1",
                "new_pickup_window": {
                    "start": "2026-05-01T10:00:00+00:00",
                    "end": "2026-05-01T11:00:00+00:00",
                },
            }
        ],
        "reason": "test",
    }


# --- every proposal-creation path persists one snapshot ---------------------------------------


@pytest.mark.parametrize("path", ["/v1/schedules/generate", "/v1/schedules/simulate"])
def test_generate_and_simulate_persist_exactly_one_snapshot_per_proposal(
    client: TestClient, db_session: Session, path: str
) -> None:
    response = client.post(path, json=small_request_body())
    assert response.status_code == 201

    rows = _snapshot_rows(db_session)
    assert len(rows) == 1
    row = rows[0]
    assert str(row.proposal_id) == response.json()["proposal_id"]
    assert row.provider_name == FAKE_PROVIDER_IDENTITY.provider_name
    assert row.provider_version == FAKE_PROVIDER_IDENTITY.provider_version
    assert row.routing_mode == FAKE_PROVIDER_IDENTITY.routing_mode
    assert row.routing_snapshot_schema_version == ROUTING_SNAPSHOT_SCHEMA_VERSION
    assert row.leg_count >= 1  # at least the trip's own pickup->dropoff leg
    assert row.unavailable_leg_count == 0
    assert row.resolved_at is not None
    assert len(row.routing_snapshot_fingerprint) == 64


def test_override_derived_proposal_persists_its_own_snapshot(
    client: TestClient, db_session: Session
) -> None:
    baseline = client.post("/v1/schedules/generate", json=small_request_body()).json()
    response = client.post(
        f"/v1/schedules/{baseline['proposal_id']}/overrides/simulate",
        json=_override_body(baseline),
        headers={"Idempotency-Key": "override-snapshot-1"},
    )
    assert response.status_code == 201
    simulation_id = response.json()["simulation_proposal"]["proposal_id"]

    by_proposal = {str(row.proposal_id): row for row in _snapshot_rows(db_session)}
    assert set(by_proposal) == {baseline["proposal_id"], simulation_id}


def test_snapshot_records_every_consumed_leg_and_round_trips_to_the_same_fingerprint(
    client: TestClient, db_session: Session
) -> None:
    body = small_request_body()
    response = client.post("/v1/schedules/generate", json=body)
    assert response.status_code == 201
    row = _snapshot_rows(db_session)[0]

    restored = routing_snapshot_from_canonical_json(
        routing_snapshot_schema_version=row.routing_snapshot_schema_version,
        provider=TravelProviderIdentity(row.provider_name, row.provider_version, row.routing_mode),
        legs_json=row.canonical_legs_json,
    )
    assert compute_routing_snapshot_fingerprint(restored) == row.routing_snapshot_fingerprint
    assert restored.leg_count == row.leg_count
    keys = {leg.key for leg in restored.legs}
    # The tiny request's own leg (pickup -> dropoff) and the depot leg (start -> pickup) were
    # consumed by the optimizer/validator; both must be in the snapshot.
    assert (43.65, -79.38, 43.66, -79.39) in keys
    assert (43.645, -79.375, 43.65, -79.38) in keys
    for leg in restored.legs:
        assert (
            leg.available and leg.duration_seconds is not None and leg.distance_meters is not None
        )
        expected = FakeTravelTimeProvider().get_travel_estimate(
            Location(leg.origin_latitude, leg.origin_longitude),
            Location(leg.destination_latitude, leg.destination_longitude),
        )
        assert leg.duration_seconds == expected.duration_seconds
        assert leg.distance_meters == expected.distance_meters


def test_unavailable_legs_are_preserved_in_the_snapshot(
    client_factory: ClientFactory, db_session: Session
) -> None:
    dropoff = Location(latitude=43.66, longitude=-79.39)
    provider = FakeTravelTimeProvider(unavailable_locations=frozenset({dropoff}))
    client = client_factory(provider)

    response = client.post("/v1/schedules/generate", json=small_request_body())
    assert response.status_code == 201
    assert response.json()["schedule"]["assignments"] == []  # the only trip could not route

    row = _snapshot_rows(db_session)[0]
    assert row.unavailable_leg_count >= 1
    legs = cast(list[dict[str, object]], row.canonical_legs_json)
    unavailable = [leg for leg in legs if leg["available"] is False]
    assert unavailable
    assert all(
        leg["duration_seconds"] is None and leg["distance_meters"] is None for leg in unavailable
    )
    assert all("unavailable" in str(leg["unavailable_reason"]) for leg in unavailable)


def test_snapshot_persists_no_credential_or_label_material(
    client_factory: ClientFactory, db_session: Session
) -> None:
    class Labelled(FakeTravelTimeProvider):
        pass

    client = client_factory(Labelled())
    body = small_request_body()
    trips = cast(list[dict[str, Any]], body["trips"])
    trips[0]["pickup_location"]["label"] = "SECRET-LABEL-TEXT"
    response = client.post("/v1/schedules/generate", json=body)
    assert response.status_code == 201

    row = _snapshot_rows(db_session)[0]
    serialized = json.dumps(row.canonical_legs_json)
    assert "SECRET-LABEL-TEXT" not in serialized
    assert "label" not in serialized
    for forbidden in ("api_key", "Authorization", "X-Goog", "key="):
        assert forbidden not in serialized
    legs = cast(list[dict[str, object]], row.canonical_legs_json)
    assert set(legs[0]) == {
        "origin_latitude",
        "origin_longitude",
        "destination_latitude",
        "destination_longitude",
        "available",
        "duration_seconds",
        "distance_meters",
        "unavailable_reason",
    }


def test_two_generations_with_identical_routing_own_separate_rows_with_equal_fingerprints(
    client: TestClient, db_session: Session
) -> None:
    first = client.post("/v1/schedules/generate", json=small_request_body()).json()
    second = client.post("/v1/schedules/generate", json=small_request_body()).json()
    assert first["proposal_id"] != second["proposal_id"]

    rows = {str(row.proposal_id): row for row in _snapshot_rows(db_session)}
    assert set(rows) == {first["proposal_id"], second["proposal_id"]}
    assert (
        rows[first["proposal_id"]].routing_snapshot_fingerprint
        == rows[second["proposal_id"]].routing_snapshot_fingerprint
    )
    assert (
        rows[first["proposal_id"]].routing_snapshot_id
        != rows[second["proposal_id"]].routing_snapshot_id
    )


# --- transaction failures: no false success -------------------------------------------------


def _assert_nothing_persisted(db_session: Session) -> None:
    assert db_session.query(ProposalRow).count() == 0
    assert db_session.query(RoutingSnapshotRow).count() == 0
    assert db_session.query(AuditEventRow).filter(AuditEventRow.outcome == "success").count() == 0


@pytest.mark.parametrize(
    "target",
    [
        "dispatch_api.api.routers.schedules.insert_routing_snapshot",
        "dispatch_api.api.routers.schedules.insert_proposal",
        "dispatch_api.api.routers.schedules.insert_audit_event",
    ],
    ids=["snapshot-write-fails", "proposal-write-fails", "audit-write-fails"],
)
def test_generate_write_failure_rolls_back_proposal_and_snapshot_together(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    org_a: SeededCredential,
    target: str,
) -> None:
    def failing(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage")

    monkeypatch.setattr(target, failing)
    response = client.post(
        "/v1/schedules/generate", json=small_request_body(), headers={"Idempotency-Key": "k-fail"}
    )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PERSISTENCE_FAILED"
    _assert_nothing_persisted(db_session)
    record = db_session.get(
        IdempotencyRecordRow, (org_a.organization_id, "k-fail", "/v1/schedules/generate")
    )
    assert record is not None and record.settled is False

    # A retry after the outage re-runs the whole operation and persists proposal + snapshot.
    monkeypatch.undo()
    retry = client.post(
        "/v1/schedules/generate", json=small_request_body(), headers={"Idempotency-Key": "k-fail"}
    )
    assert retry.status_code == 201
    db_session.expire_all()
    assert db_session.query(ProposalRow).count() == 1
    assert db_session.query(RoutingSnapshotRow).count() == 1


@pytest.mark.parametrize(
    "target",
    [
        "dispatch_api.api.routers.overrides.insert_routing_snapshot",
        "dispatch_api.api.routers.overrides.insert_proposal",
    ],
    ids=["snapshot-write-fails", "proposal-write-fails"],
)
def test_override_write_failure_rolls_back_the_derived_proposal_and_its_snapshot(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session, target: str
) -> None:
    baseline = client.post("/v1/schedules/generate", json=small_request_body()).json()
    assert db_session.query(RoutingSnapshotRow).count() == 1

    def failing(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage")

    monkeypatch.setattr(target, failing)
    response = client.post(
        f"/v1/schedules/{baseline['proposal_id']}/overrides/simulate",
        json=_override_body(baseline),
        headers={"Idempotency-Key": "override-fail"},
    )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PERSISTENCE_FAILED"
    db_session.expire_all()
    assert db_session.query(ProposalRow).count() == 1  # only the baseline survives
    assert db_session.query(RoutingSnapshotRow).count() == 1
    assert (
        db_session.query(AuditEventRow)
        .filter(AuditEventRow.event_type == "manual_override_simulated")
        .count()
        == 0
    )


def test_undescribed_provider_fails_closed_before_any_scheduling_work(
    monkeypatch: pytest.MonkeyPatch, client_factory: ClientFactory, db_session: Session
) -> None:
    class Bare:
        def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
            return TravelEstimate(duration_seconds=60, distance_meters=600)

    calls: list[object] = []

    def spy(*args: object, **kwargs: object) -> None:
        calls.append(args)
        raise AssertionError("service layer must not be reached")

    monkeypatch.setattr("dispatch_api.api.routers.schedules.generate_schedule", spy)
    client = client_factory(Bare())

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "TRAVEL_PROVIDER_UNIDENTIFIED"
    assert calls == []
    _assert_nothing_persisted(db_session)
    failures = db_session.query(AuditEventRow).filter(AuditEventRow.outcome == "failure").all()
    assert [row.error_code for row in failures] == ["TRAVEL_PROVIDER_UNIDENTIFIED"]


def test_inconsistent_observations_fail_closed_and_persist_nothing(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session
) -> None:
    """The recorder's own conflict detection is unit-tested in tests/test_routing_snapshot.py;
    this proves the router's handling of it: the computed result is discarded, the client gets
    ROUTING_SNAPSHOT_INCONSISTENT, and nothing is persisted except a failure audit row."""

    class ConflictingRecorder(RecordingTravelTimeProvider):
        def snapshot(self, *, resolved_at: datetime | None = None) -> RoutingSnapshot:
            raise RoutingSnapshotInconsistentError((0.0, 0.0, 1.0, 1.0))

    monkeypatch.setattr(
        "dispatch_api.api.routers.schedules.record_travel",
        lambda provider: ConflictingRecorder(provider, FAKE_PROVIDER_IDENTITY),
    )
    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "ROUTING_SNAPSHOT_INCONSISTENT"
    _assert_nothing_persisted(db_session)
    failures = db_session.query(AuditEventRow).filter(AuditEventRow.outcome == "failure").all()
    assert [row.error_code for row in failures] == ["ROUTING_SNAPSHOT_INCONSISTENT"]


# --- idempotency still resolves to the same proposal and its same snapshot -----------------


def test_idempotent_replay_returns_the_same_proposal_and_never_touches_the_provider_again(
    client_factory: ClientFactory, db_session: Session
) -> None:
    provider = FakeTravelTimeProvider()
    client = client_factory(provider)
    headers = {"Idempotency-Key": "same-key"}

    first = client.post("/v1/schedules/generate", json=small_request_body(), headers=headers)
    assert first.status_code == 201
    calls_after_first = provider.call_count
    snapshot_before = _snapshot_rows(db_session)[0]
    fingerprint_before = snapshot_before.routing_snapshot_fingerprint
    legs_before = json.dumps(snapshot_before.canonical_legs_json, sort_keys=True)

    second = client.post("/v1/schedules/generate", json=small_request_body(), headers=headers)

    assert second.status_code == 201
    assert second.json() == first.json()
    assert provider.call_count == calls_after_first  # short-circuited before generation
    db_session.expire_all()
    rows = _snapshot_rows(db_session)
    assert len(rows) == 1
    assert str(rows[0].proposal_id) == first.json()["proposal_id"]
    assert rows[0].routing_snapshot_fingerprint == fingerprint_before
    assert json.dumps(rows[0].canonical_legs_json, sort_keys=True) == legs_before


# --- static tripwire: no proposal-creation path may skip the snapshot ---------------------


def _functions_calling(tree: ast.Module, name: str) -> set[str]:
    hits: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for child in ast.walk(node):
                if (
                    isinstance(child, ast.Call)
                    and isinstance(child.func, ast.Name)
                    and child.func.id == name
                ):
                    hits.add(node.name)
    return hits


def test_every_function_that_inserts_a_proposal_also_inserts_its_routing_snapshot() -> None:
    """A third proposal-creation path added later cannot silently skip the snapshot
    (docs/specs/proposal-history.md section 9)."""
    found_any = False
    for path in _ROUTERS_DIR.glob("*.py"):
        tree = ast.parse(path.read_text())
        inserting = _functions_calling(tree, "insert_proposal")
        snapshotting = _functions_calling(tree, "insert_routing_snapshot")
        found_any = found_any or bool(inserting)
        assert inserting <= snapshotting, (
            f"{path.name}: {sorted(inserting - snapshotting)} insert a proposal without a "
            "routing snapshot"
        )
    assert found_any
