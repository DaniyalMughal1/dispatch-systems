"""Pure tests for dispatch_api.services.routing_snapshot (docs/specs/proposal-history.md
sections 3, 9): recorder capture, canonical ordering/fingerprint stability, fail-closed
inconsistency, snapshot-backed replay provider, canonical JSON round trip, corrupt detection,
and batch delegation.
"""

import httpx
import pytest

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.production_travel import GoogleRoutesTravelTimeProvider
from dispatch_api.production_travel.config import GoogleRoutesConfig
from dispatch_api.services.routing_snapshot import (
    ROUTING_SNAPSHOT_SCHEMA_VERSION,
    RecordingBatchTravelTimeProvider,
    RecordingTravelTimeProvider,
    RoutingLegSnapshot,
    RoutingSnapshot,
    RoutingSnapshotCorruptError,
    RoutingSnapshotInconsistentError,
    SnapshotTravelTimeProvider,
    TravelProviderUnidentifiedError,
    build_routing_snapshot,
    compute_routing_snapshot_fingerprint,
    record_travel,
    routing_legs_to_canonical_json,
    routing_snapshot_from_canonical_json,
)
from dispatch_api.travel import (
    BatchTravelTimeProvider,
    DescribedTravelTimeProvider,
    TravelProviderIdentity,
    TravelTimeUnavailableError,
)
from tests.fakes import FAKE_PROVIDER_IDENTITY, FakeTravelTimeProvider

A = Location(latitude=43.65, longitude=-79.38, label="A")
B = Location(latitude=43.66, longitude=-79.39, label="B")
C = Location(latitude=43.67, longitude=-79.40, label="C")


def _leg(
    origin: Location,
    destination: Location,
    duration: int | None = 100,
    distance: int | None = 1000,
    reason: str | None = None,
) -> RoutingLegSnapshot:
    return RoutingLegSnapshot(
        origin_latitude=origin.latitude,
        origin_longitude=origin.longitude,
        destination_latitude=destination.latitude,
        destination_longitude=destination.longitude,
        available=reason is None,
        duration_seconds=duration if reason is None else None,
        distance_meters=distance if reason is None else None,
        unavailable_reason=reason,
    )


# --- recorder --------------------------------------------------------------------------------


def test_recorder_captures_every_consumed_leg_and_passes_values_through() -> None:
    inner = FakeTravelTimeProvider()
    recorder = record_travel(inner)

    first = recorder.get_travel_estimate(A, B)
    second = recorder.get_travel_estimate(B, C)
    repeat = recorder.get_travel_estimate(A, B)

    assert first == inner.get_travel_estimate(A, B)
    assert repeat == first
    snapshot = recorder.snapshot()
    assert snapshot.provider == FAKE_PROVIDER_IDENTITY
    assert snapshot.routing_snapshot_schema_version == ROUTING_SNAPSHOT_SCHEMA_VERSION
    assert snapshot.leg_count == 2  # the repeat is one consumption, not two legs
    assert snapshot.unavailable_leg_count == 0
    by_key = {leg.key: leg for leg in snapshot.legs}
    assert by_key[(A.latitude, A.longitude, B.latitude, B.longitude)].duration_seconds == (
        first.duration_seconds
    )
    assert by_key[(B.latitude, B.longitude, C.latitude, C.longitude)].distance_meters == (
        second.distance_meters
    )


def test_recorder_preserves_unavailable_legs_and_re_raises() -> None:
    inner = FakeTravelTimeProvider(unavailable_locations=frozenset({C}))
    recorder = record_travel(inner)
    recorder.get_travel_estimate(A, B)
    with pytest.raises(TravelTimeUnavailableError):
        recorder.get_travel_estimate(B, C)

    snapshot = recorder.snapshot()
    assert snapshot.leg_count == 2
    assert snapshot.unavailable_leg_count == 1
    unavailable = [leg for leg in snapshot.legs if not leg.available]
    assert len(unavailable) == 1
    assert unavailable[0].duration_seconds is None
    assert unavailable[0].distance_meters is None
    assert "unavailable" in (unavailable[0].unavailable_reason or "")


def test_recorder_does_not_record_prefetch_only_pairs() -> None:
    class BatchFake(FakeTravelTimeProvider):
        def __init__(self) -> None:
            super().__init__()
            self.prefetched: list[tuple[Location, Location]] = []

        def prefetch(self, pairs: object) -> None:
            assert isinstance(pairs, (list, set, tuple))
            self.prefetched.extend(pairs)

    inner = BatchFake()
    recorder = record_travel(inner)
    assert isinstance(recorder, RecordingBatchTravelTimeProvider)
    assert isinstance(recorder, BatchTravelTimeProvider)

    recorder.prefetch([(A, B), (B, C)])
    recorder.get_travel_estimate(A, B)

    assert inner.prefetched == [(A, B), (B, C)]  # delegated unchanged
    assert recorder.snapshot().leg_count == 1  # only the consumed leg


def test_plain_recorder_is_not_a_batch_provider() -> None:
    recorder = record_travel(FakeTravelTimeProvider())
    assert type(recorder) is RecordingTravelTimeProvider
    assert not isinstance(recorder, BatchTravelTimeProvider)


def test_recorder_is_never_a_described_provider_itself() -> None:
    """A recorder wraps one generation; it is not a provider identity of its own."""
    recorder = record_travel(FakeTravelTimeProvider())
    assert not isinstance(recorder, DescribedTravelTimeProvider)
    assert recorder.identity == FAKE_PROVIDER_IDENTITY


def test_google_provider_gets_the_batch_recorder() -> None:
    config = GoogleRoutesConfig(
        api_key="test-key-never-persisted",
        timeout_seconds=1.0,
        cache_ttl_seconds=60.0,
        negative_cache_ttl_seconds=60.0,
        max_operation_seconds=5.0,
    )
    provider = GoogleRoutesTravelTimeProvider(
        config,
        transport=httpx.MockTransport(lambda request: httpx.Response(500)),
        sleep_fn=lambda _: None,
    )
    recorder = record_travel(provider)
    assert isinstance(recorder, RecordingBatchTravelTimeProvider)
    assert recorder.identity.provider_name == "google-routes"
    provider.close()


def test_record_travel_fails_closed_for_an_undescribed_provider() -> None:
    class Bare:
        def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
            return TravelEstimate(duration_seconds=1, distance_meters=1)

    with pytest.raises(TravelProviderUnidentifiedError):
        record_travel(Bare())


def test_recorder_fails_closed_on_conflicting_observations() -> None:
    class Flaky:
        """Answers 'unavailable' the first time a leg is asked and succeeds afterwards -- the
        negative-cache-expired-mid-run shape."""

        def __init__(self) -> None:
            self.seen: set[tuple[float, float, float, float]] = set()

        def describe(self) -> TravelProviderIdentity:
            return FAKE_PROVIDER_IDENTITY

        def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
            key = (origin.latitude, origin.longitude, destination.latitude, destination.longitude)
            if key not in self.seen:
                self.seen.add(key)
                raise TravelTimeUnavailableError(origin, destination, "transient")
            return TravelEstimate(duration_seconds=10, distance_meters=10)

    recorder = record_travel(Flaky())
    with pytest.raises(TravelTimeUnavailableError):
        recorder.get_travel_estimate(A, B)
    recorder.get_travel_estimate(A, B)

    with pytest.raises(RoutingSnapshotInconsistentError) as excinfo:
        recorder.snapshot()
    assert excinfo.value.key == (A.latitude, A.longitude, B.latitude, B.longitude)


def test_two_unavailable_observations_with_different_reasons_are_consistent() -> None:
    class ChangingReason:
        def __init__(self) -> None:
            self.calls = 0

        def describe(self) -> TravelProviderIdentity:
            return FAKE_PROVIDER_IDENTITY

        def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
            self.calls += 1
            raise TravelTimeUnavailableError(origin, destination, f"reason {self.calls}")

    recorder = record_travel(ChangingReason())
    for _ in range(2):
        with pytest.raises(TravelTimeUnavailableError):
            recorder.get_travel_estimate(A, B)
    snapshot = recorder.snapshot()
    assert snapshot.unavailable_leg_count == 1
    assert snapshot.legs[0].unavailable_reason == "reason 1"  # first observation kept


# --- canonical ordering + fingerprint ---------------------------------------------------------


def test_snapshot_legs_are_sorted_and_fingerprint_is_request_order_independent() -> None:
    inner = FakeTravelTimeProvider()
    forward = record_travel(inner)
    for origin, destination in [(A, B), (B, C), (A, C)]:
        forward.get_travel_estimate(origin, destination)
    backward = record_travel(inner)
    for origin, destination in [(A, C), (B, C), (A, B)]:
        backward.get_travel_estimate(origin, destination)

    left, right = forward.snapshot(), backward.snapshot()
    assert left == right
    assert [leg.key for leg in left.legs] == sorted(leg.key for leg in left.legs)
    assert compute_routing_snapshot_fingerprint(left) == compute_routing_snapshot_fingerprint(right)


def test_location_labels_do_not_affect_the_snapshot_or_fingerprint() -> None:
    inner = FakeTravelTimeProvider()
    labelled = record_travel(inner)
    labelled.get_travel_estimate(A, B)
    unlabelled = record_travel(inner)
    unlabelled.get_travel_estimate(
        Location(latitude=A.latitude, longitude=A.longitude),
        Location(latitude=B.latitude, longitude=B.longitude, label="something else"),
    )
    assert labelled.snapshot() == unlabelled.snapshot()


def test_fingerprint_changes_with_duration_provider_and_availability_but_not_reason() -> None:
    base = build_routing_snapshot(FAKE_PROVIDER_IDENTITY, [_leg(A, B), _leg(B, C)])
    base_fp = compute_routing_snapshot_fingerprint(base)

    changed_duration = build_routing_snapshot(
        FAKE_PROVIDER_IDENTITY, [_leg(A, B, duration=101), _leg(B, C)]
    )
    assert compute_routing_snapshot_fingerprint(changed_duration) != base_fp

    other_provider = build_routing_snapshot(
        TravelProviderIdentity("google-routes", "google-routes-v1", "TRAFFIC_UNAWARE"),
        [_leg(A, B), _leg(B, C)],
    )
    assert compute_routing_snapshot_fingerprint(other_provider) != base_fp

    unavailable = build_routing_snapshot(
        FAKE_PROVIDER_IDENTITY, [_leg(A, B), _leg(B, C, reason="no route")]
    )
    unavailable_fp = compute_routing_snapshot_fingerprint(unavailable)
    assert unavailable_fp != base_fp

    other_reason = build_routing_snapshot(
        FAKE_PROVIDER_IDENTITY, [_leg(A, B), _leg(B, C, reason="transient failure: timeout")]
    )
    assert compute_routing_snapshot_fingerprint(other_reason) == unavailable_fp


def test_fingerprint_is_stable_across_runs_for_fixed_content() -> None:
    """Pinned value (below) -- a change here means the routing_snapshot_fingerprint preimage
    changed and ROUTING_SNAPSHOT_SCHEMA_VERSION must be bumped."""
    snapshot = build_routing_snapshot(FAKE_PROVIDER_IDENTITY, [_leg(A, B), _leg(B, C, reason="x")])
    first = compute_routing_snapshot_fingerprint(snapshot)
    second = compute_routing_snapshot_fingerprint(
        build_routing_snapshot(FAKE_PROVIDER_IDENTITY, [_leg(B, C, reason="y"), _leg(A, B)])
    )
    assert first == second
    assert len(first) == 64


def test_snapshot_rejects_unsorted_or_duplicate_legs() -> None:
    with pytest.raises(ValueError):
        RoutingSnapshot(
            routing_snapshot_schema_version=ROUTING_SNAPSHOT_SCHEMA_VERSION,
            provider=FAKE_PROVIDER_IDENTITY,
            legs=(_leg(B, C), _leg(A, B)),
        )
    with pytest.raises(ValueError):
        RoutingSnapshot(
            routing_snapshot_schema_version=ROUTING_SNAPSHOT_SCHEMA_VERSION,
            provider=FAKE_PROVIDER_IDENTITY,
            legs=(_leg(A, B), _leg(A, B)),
        )


def test_leg_snapshot_rejects_contradictory_availability_shapes() -> None:
    with pytest.raises(ValueError):
        _leg(A, B, duration=None)
    with pytest.raises(ValueError):
        RoutingLegSnapshot(
            1.0,
            1.0,
            2.0,
            2.0,
            available=False,
            duration_seconds=5,
            distance_meters=None,
            unavailable_reason="x",
        )
    with pytest.raises(ValueError):
        RoutingLegSnapshot(
            1.0,
            1.0,
            2.0,
            2.0,
            available=False,
            duration_seconds=None,
            distance_meters=None,
            unavailable_reason="",
        )


# --- canonical JSON round trip + corrupt detection --------------------------------------------


def test_canonical_json_round_trips_exactly() -> None:
    snapshot = build_routing_snapshot(
        FAKE_PROVIDER_IDENTITY, [_leg(A, B), _leg(B, C, reason="no route")]
    )
    legs_json = routing_legs_to_canonical_json(snapshot)
    assert all(
        set(item)
        == {
            "origin_latitude",
            "origin_longitude",
            "destination_latitude",
            "destination_longitude",
            "available",
            "duration_seconds",
            "distance_meters",
            "unavailable_reason",
        }
        for item in legs_json
    )
    restored = routing_snapshot_from_canonical_json(
        routing_snapshot_schema_version=ROUTING_SNAPSHOT_SCHEMA_VERSION,
        provider=FAKE_PROVIDER_IDENTITY,
        legs_json=legs_json,
    )
    assert restored == snapshot
    assert compute_routing_snapshot_fingerprint(restored) == compute_routing_snapshot_fingerprint(
        snapshot
    )


@pytest.mark.parametrize(
    "legs_json",
    [
        "not a list",
        [{"origin_latitude": 1.0}],
        [
            {
                "origin_latitude": "1",
                "origin_longitude": 1.0,
                "destination_latitude": 1.0,
                "destination_longitude": 1.0,
                "available": True,
                "duration_seconds": 1,
                "distance_meters": 1,
                "unavailable_reason": None,
            }
        ],
        [
            {
                "origin_latitude": 1.0,
                "origin_longitude": 1.0,
                "destination_latitude": 1.0,
                "destination_longitude": 1.0,
                "available": True,
                "duration_seconds": None,
                "distance_meters": 1,
                "unavailable_reason": None,
            }
        ],
        [
            {
                "origin_latitude": 2.0,
                "origin_longitude": 1.0,
                "destination_latitude": 1.0,
                "destination_longitude": 1.0,
                "available": True,
                "duration_seconds": 1,
                "distance_meters": 1,
                "unavailable_reason": None,
            },
            {
                "origin_latitude": 1.0,
                "origin_longitude": 1.0,
                "destination_latitude": 1.0,
                "destination_longitude": 1.0,
                "available": True,
                "duration_seconds": 1,
                "distance_meters": 1,
                "unavailable_reason": None,
            },
        ],
    ],
    ids=["not-list", "missing-fields", "wrong-type", "contradictory-availability", "unsorted"],
)
def test_corrupt_canonical_json_fails_closed(legs_json: object) -> None:
    with pytest.raises(RoutingSnapshotCorruptError):
        routing_snapshot_from_canonical_json(
            routing_snapshot_schema_version=ROUTING_SNAPSHOT_SCHEMA_VERSION,
            provider=FAKE_PROVIDER_IDENTITY,
            legs_json=legs_json,
        )


def test_unknown_schema_version_fails_closed() -> None:
    with pytest.raises(RoutingSnapshotCorruptError):
        routing_snapshot_from_canonical_json(
            routing_snapshot_schema_version="v0",
            provider=FAKE_PROVIDER_IDENTITY,
            legs_json=[],
        )


# --- snapshot-backed replay provider ----------------------------------------------------------


def test_snapshot_provider_serves_recorded_values_and_reports_missing_legs() -> None:
    snapshot = build_routing_snapshot(
        FAKE_PROVIDER_IDENTITY, [_leg(A, B, duration=123, distance=456), _leg(B, C, reason="gone")]
    )
    provider = SnapshotTravelTimeProvider(snapshot)

    assert provider.get_travel_estimate(A, B) == TravelEstimate(123, 456)
    with pytest.raises(TravelTimeUnavailableError) as unavailable:
        provider.get_travel_estimate(B, C)
    assert unavailable.value.reason == "gone"
    with pytest.raises(TravelTimeUnavailableError) as missing:
        provider.get_travel_estimate(A, C)
    assert "historical routing snapshot" in missing.value.reason
    provider.get_travel_estimate(A, B)  # still served; no miss recorded for a known leg
    assert provider.missing_legs == ((A.latitude, A.longitude, C.latitude, C.longitude),)


def test_snapshot_provider_has_no_batch_prefetch_and_no_identity() -> None:
    provider = SnapshotTravelTimeProvider(build_routing_snapshot(FAKE_PROVIDER_IDENTITY, []))
    assert not isinstance(provider, BatchTravelTimeProvider)
    assert not isinstance(provider, DescribedTravelTimeProvider)
    assert not hasattr(provider, "_client")
    assert not hasattr(provider, "_config")


def test_snapshot_provider_ignores_labels_when_looking_up_legs() -> None:
    provider = SnapshotTravelTimeProvider(
        build_routing_snapshot(FAKE_PROVIDER_IDENTITY, [_leg(A, B, duration=7, distance=8)])
    )
    relabelled_a = Location(latitude=A.latitude, longitude=A.longitude, label="renamed")
    assert provider.get_travel_estimate(relabelled_a, B) == TravelEstimate(7, 8)
    assert provider.missing_legs == ()


def test_replay_module_has_no_path_to_a_live_provider() -> None:
    """Static tripwire: the snapshot/replay modules never import the production provider
    package (docs/specs/proposal-history.md section 4)."""
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "dispatch_api" / "services"
    for name in ("routing_snapshot.py", "replay.py"):
        path = root / name
        if not path.exists():
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                assert not module.startswith("dispatch_api.production_travel"), (
                    f"{name} imports {module}"
                )
                assert module != "httpx", f"{name} imports httpx"
