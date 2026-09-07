"""Routing snapshot: the exact resolved travel facts the deterministic scheduling core consumed
for one proposal (docs/specs/proposal-history.md sections 3-4).

Three pieces, all pure and network-free:

- RoutingSnapshot / RoutingLegSnapshot -- the typed, canonically ordered record, plus its
  separately versioned content-identity fingerprint (section 3.5). Leg identity is canonical
  coordinates only (Location.label is never part of routing semantics, matching the production
  provider's own cache key).
- RecordingTravelTimeProvider -- wraps the injected provider at the HTTP boundary and observes
  every get_travel_estimate outcome (success and TravelTimeUnavailableError alike) the optimizer,
  independent validator, and explanations layer consumed. Delegates prefetch() only when the
  inner provider batches, so Google matrix batching is preserved unchanged.
- SnapshotTravelTimeProvider -- serves a stored snapshot back to the same pipeline for historical
  replay. It holds no client, no configuration, no key: it is structurally unable to reach any
  live provider. A leg the replay requests that the snapshot never recorded is reported as
  missing, never fetched.

Nothing here decides feasibility, alters an estimate, or influences scheduling -- the recorder
returns exactly what the inner provider returned, and the snapshot provider returns exactly what
was recorded.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.travel import (
    BatchTravelTimeProvider,
    DescribedTravelTimeProvider,
    TravelProviderIdentity,
    TravelTimeProvider,
    TravelTimeUnavailableError,
)

from .canonical import canonicalize, sha256_hex

ROUTING_SNAPSHOT_SCHEMA_VERSION = "v1"
"""Explicit version for the routing-snapshot canonical shape and fingerprint preimage, included
in every routing_snapshot_fingerprint so a later change to what a snapshot records can never
silently claim the same identity as an old one. Independent of FINGERPRINT_SCHEMA_VERSION (the
input/proposal fingerprint format), COMPARISON_SCHEMA_VERSION, and the HTTP API version."""

RoutingLegKey = tuple[float, float, float, float]
"""(origin.latitude, origin.longitude, destination.latitude, destination.longitude) -- the
canonical identity of one directed leg. Labels are deliberately excluded."""


class RoutingSnapshotInconsistentError(Exception):
    """The same leg was observed with two different outcomes within one generation (possible
    only if the inner provider's negative cache expired mid-run and a later fetch succeeded). The
    core then consumed inputs no single snapshot can reproduce, so the generation must fail
    closed rather than persist a snapshot that is not what was consumed."""

    def __init__(self, key: RoutingLegKey) -> None:
        self.key = key
        super().__init__(f"leg {key!r} was observed with conflicting outcomes in one generation")


class RoutingSnapshotCorruptError(Exception):
    """A stored snapshot could not be reconstructed into a valid RoutingSnapshot, or its stored
    fingerprint does not equal the fingerprint recomputed from its own legs. Replay must fail
    closed on it (docs/specs/proposal-history.md section 4)."""


class TravelProviderUnidentifiedError(Exception):
    """The injected TravelTimeProvider does not implement DescribedTravelTimeProvider, so no
    truthful provider identity can be persisted. Persistence-generating paths fail closed before
    any scheduling work (decision D4); provenance is never fabricated."""


@dataclass(frozen=True)
class RoutingLegSnapshot:
    origin_latitude: float
    origin_longitude: float
    destination_latitude: float
    destination_longitude: float
    available: bool
    duration_seconds: int | None
    distance_meters: int | None
    unavailable_reason: str | None

    def __post_init__(self) -> None:
        if self.available:
            if self.duration_seconds is None or self.distance_meters is None:
                raise ValueError("an available leg must carry duration_seconds and distance_meters")
            if self.unavailable_reason is not None:
                raise ValueError("an available leg must not carry unavailable_reason")
            if self.duration_seconds < 0 or self.distance_meters < 0:
                raise ValueError("an available leg must carry non-negative duration/distance")
        else:
            if self.duration_seconds is not None or self.distance_meters is not None:
                raise ValueError(
                    "an unavailable leg must not carry duration_seconds/distance_meters"
                )
            if not self.unavailable_reason:
                raise ValueError("an unavailable leg must carry a non-empty unavailable_reason")

    @property
    def key(self) -> RoutingLegKey:
        return (
            self.origin_latitude,
            self.origin_longitude,
            self.destination_latitude,
            self.destination_longitude,
        )

    def estimate(self) -> TravelEstimate:
        assert self.available and self.duration_seconds is not None
        assert self.distance_meters is not None
        return TravelEstimate(
            duration_seconds=self.duration_seconds, distance_meters=self.distance_meters
        )


@dataclass(frozen=True)
class RoutingSnapshot:
    """Canonically ordered (by leg key), duplicate-free record of every leg consumed."""

    routing_snapshot_schema_version: str
    provider: TravelProviderIdentity
    legs: tuple[RoutingLegSnapshot, ...]

    def __post_init__(self) -> None:
        keys = [leg.key for leg in self.legs]
        if keys != sorted(keys):
            raise ValueError("RoutingSnapshot.legs must be sorted by canonical leg key")
        if len(set(keys)) != len(keys):
            raise ValueError("RoutingSnapshot.legs must not contain duplicate leg keys")

    @property
    def leg_count(self) -> int:
        return len(self.legs)

    @property
    def unavailable_leg_count(self) -> int:
        return sum(1 for leg in self.legs if not leg.available)


def leg_key(origin: Location, destination: Location) -> RoutingLegKey:
    return (origin.latitude, origin.longitude, destination.latitude, destination.longitude)


def build_routing_snapshot(
    provider: TravelProviderIdentity, legs: Iterable[RoutingLegSnapshot]
) -> RoutingSnapshot:
    """Sorts and validates; the only way a RoutingSnapshot is normally constructed."""
    ordered = tuple(sorted(legs, key=lambda leg: leg.key))
    return RoutingSnapshot(
        routing_snapshot_schema_version=ROUTING_SNAPSHOT_SCHEMA_VERSION,
        provider=provider,
        legs=ordered,
    )


# --- fingerprint (docs/specs/proposal-history.md section 3.5) -----------------------------------


def _leg_fingerprint_payload(leg: RoutingLegSnapshot) -> dict[str, object]:
    # unavailable_reason is deliberately excluded: transient-failure text is not stable, while
    # availability itself (which shaped the schedule) is.
    return {
        "origin_latitude": leg.origin_latitude,
        "origin_longitude": leg.origin_longitude,
        "destination_latitude": leg.destination_latitude,
        "destination_longitude": leg.destination_longitude,
        "available": leg.available,
        "duration_seconds": leg.duration_seconds,
        "distance_meters": leg.distance_meters,
    }


def compute_routing_snapshot_fingerprint(snapshot: RoutingSnapshot) -> str:
    """Content identity of the resolved routing inputs: schema version + provider identity +
    every consumed leg. Same facts from the same provider -> same fingerprint, regardless of
    process, request order, or cache state. Not a signature, not tamper evidence."""
    payload = {
        "routing_snapshot_schema_version": snapshot.routing_snapshot_schema_version,
        "provider": canonicalize(snapshot.provider),
        "legs": [_leg_fingerprint_payload(leg) for leg in snapshot.legs],
    }
    return sha256_hex(payload)


# --- canonical JSON <-> snapshot (persisted verbatim) --------------------------------------------


def routing_legs_to_canonical_json(snapshot: RoutingSnapshot) -> list[dict[str, object]]:
    payload = canonicalize(snapshot.legs)
    assert isinstance(payload, list)
    return payload


def _int_or_none(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RoutingSnapshotCorruptError(f"leg field {field!r} is not an integer")
    return value


def _float(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RoutingSnapshotCorruptError(f"leg field {field!r} is not a number")
    return float(value)


def routing_snapshot_from_canonical_json(
    *,
    routing_snapshot_schema_version: str,
    provider: TravelProviderIdentity,
    legs_json: object,
) -> RoutingSnapshot:
    """Reconstructs a stored snapshot. Any structural defect (wrong schema version, malformed
    leg, unsorted or duplicate legs) raises RoutingSnapshotCorruptError -- never a partial or
    "best effort" snapshot."""
    if routing_snapshot_schema_version != ROUTING_SNAPSHOT_SCHEMA_VERSION:
        raise RoutingSnapshotCorruptError(
            f"unsupported routing_snapshot_schema_version {routing_snapshot_schema_version!r}"
        )
    if not isinstance(legs_json, list):
        raise RoutingSnapshotCorruptError("canonical_legs_json is not a list")
    legs: list[RoutingLegSnapshot] = []
    for item in legs_json:
        if not isinstance(item, dict):
            raise RoutingSnapshotCorruptError("leg entry is not an object")
        try:
            available = item["available"]
            if not isinstance(available, bool):
                raise RoutingSnapshotCorruptError("leg field 'available' is not a boolean")
            reason = item.get("unavailable_reason")
            if reason is not None and not isinstance(reason, str):
                raise RoutingSnapshotCorruptError("leg field 'unavailable_reason' is not a string")
            legs.append(
                RoutingLegSnapshot(
                    origin_latitude=_float(item["origin_latitude"], "origin_latitude"),
                    origin_longitude=_float(item["origin_longitude"], "origin_longitude"),
                    destination_latitude=_float(
                        item["destination_latitude"], "destination_latitude"
                    ),
                    destination_longitude=_float(
                        item["destination_longitude"], "destination_longitude"
                    ),
                    available=available,
                    duration_seconds=_int_or_none(item.get("duration_seconds"), "duration_seconds"),
                    distance_meters=_int_or_none(item.get("distance_meters"), "distance_meters"),
                    unavailable_reason=reason,
                )
            )
        except KeyError as exc:
            raise RoutingSnapshotCorruptError(
                f"leg entry is missing field {exc.args[0]!r}"
            ) from exc
        except ValueError as exc:
            raise RoutingSnapshotCorruptError(str(exc)) from exc
    try:
        return RoutingSnapshot(
            routing_snapshot_schema_version=routing_snapshot_schema_version,
            provider=provider,
            legs=tuple(legs),
        )
    except ValueError as exc:
        raise RoutingSnapshotCorruptError(str(exc)) from exc


# --- recorder (generation time) ---------------------------------------------------------------


@dataclass(frozen=True)
class _Observation:
    available: bool
    duration_seconds: int | None
    distance_meters: int | None
    unavailable_reason: str | None

    def same_outcome(self, other: "_Observation") -> bool:
        # Two unavailable observations agree regardless of reason text; two available ones must
        # carry identical values.
        if self.available != other.available:
            return False
        if not self.available:
            return True
        return (
            self.duration_seconds == other.duration_seconds
            and self.distance_meters == other.distance_meters
        )


class RecordingTravelTimeProvider:
    """Observes and passes through. Never alters an estimate, never fabricates one, never
    raises anything the inner provider would not have raised."""

    def __init__(self, inner: TravelTimeProvider, identity: TravelProviderIdentity) -> None:
        self._inner = inner
        self._identity = identity
        self._observations: dict[RoutingLegKey, _Observation] = {}
        self._conflicts: set[RoutingLegKey] = set()

    @property
    def identity(self) -> TravelProviderIdentity:
        return self._identity

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        key = leg_key(origin, destination)
        try:
            estimate = self._inner.get_travel_estimate(origin, destination)
        except TravelTimeUnavailableError as exc:
            self._observe(
                key,
                _Observation(
                    available=False,
                    duration_seconds=None,
                    distance_meters=None,
                    unavailable_reason=exc.reason or "unavailable",
                ),
            )
            raise
        self._observe(
            key,
            _Observation(
                available=True,
                duration_seconds=estimate.duration_seconds,
                distance_meters=estimate.distance_meters,
                unavailable_reason=None,
            ),
        )
        return estimate

    def _observe(self, key: RoutingLegKey, observation: _Observation) -> None:
        existing = self._observations.get(key)
        if existing is None:
            self._observations[key] = observation
        elif not existing.same_outcome(observation):
            self._conflicts.add(key)

    def snapshot(self, *, resolved_at: datetime | None = None) -> RoutingSnapshot:
        """Finalizes the observations. Raises RoutingSnapshotInconsistentError if any leg was
        observed with conflicting outcomes (section 3.3's fail-closed rule)."""
        if self._conflicts:
            raise RoutingSnapshotInconsistentError(min(self._conflicts))
        legs = [
            RoutingLegSnapshot(
                origin_latitude=key[0],
                origin_longitude=key[1],
                destination_latitude=key[2],
                destination_longitude=key[3],
                available=obs.available,
                duration_seconds=obs.duration_seconds,
                distance_meters=obs.distance_meters,
                unavailable_reason=obs.unavailable_reason,
            )
            for key, obs in self._observations.items()
        ]
        return build_routing_snapshot(self._identity, legs)


class RecordingBatchTravelTimeProvider(RecordingTravelTimeProvider):
    """The recorder variant that ALSO satisfies BatchTravelTimeProvider, chosen only when the
    inner provider batches -- so optimizer.py's existing isinstance gate keeps calling
    prefetch() exactly as before. Prefetch warms the inner cache and records nothing: only a
    get_travel_estimate call is a consumption."""

    def __init__(self, inner: TravelTimeProvider, identity: TravelProviderIdentity) -> None:
        assert isinstance(inner, BatchTravelTimeProvider)
        super().__init__(inner, identity)
        self._batch_inner: BatchTravelTimeProvider = inner

    def prefetch(self, pairs: Iterable[tuple[Location, Location]]) -> None:
        self._batch_inner.prefetch(pairs)


def record_travel(provider: TravelTimeProvider) -> RecordingTravelTimeProvider:
    """Wraps `provider` in the right recorder. Raises TravelProviderUnidentifiedError if the
    provider cannot describe itself -- the caller must fail closed before scheduling work."""
    if not isinstance(provider, DescribedTravelTimeProvider):
        raise TravelProviderUnidentifiedError(
            f"{type(provider).__name__} does not implement DescribedTravelTimeProvider; a "
            "routing snapshot cannot record truthful provider identity"
        )
    identity = provider.describe()
    if isinstance(provider, BatchTravelTimeProvider):
        return RecordingBatchTravelTimeProvider(provider, identity)
    return RecordingTravelTimeProvider(provider, identity)


def now_utc() -> datetime:
    return datetime.now(UTC)


# --- snapshot-backed provider (replay time) ---------------------------------------------------


class SnapshotTravelTimeProvider:
    """Replays a stored snapshot. Deliberately does NOT implement DescribedTravelTimeProvider
    (a replay is never a persistable generation) and does NOT implement prefetch (there is
    nothing to fetch). Holds no client, config, or credential of any kind."""

    def __init__(self, snapshot: RoutingSnapshot) -> None:
        self._legs: dict[RoutingLegKey, RoutingLegSnapshot] = {
            leg.key: leg for leg in snapshot.legs
        }
        self._missing: dict[RoutingLegKey, None] = {}
        self.snapshot = snapshot

    @property
    def missing_legs(self) -> tuple[RoutingLegKey, ...]:
        """Legs the replayed pipeline requested that the snapshot never recorded, in first-seen
        order -- an implementation-drift signal (the current code asked for something the
        original generation never did)."""
        return tuple(self._missing)

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        key = leg_key(origin, destination)
        leg = self._legs.get(key)
        if leg is None:
            self._missing.setdefault(key, None)
            raise TravelTimeUnavailableError(
                origin, destination, "leg not present in the historical routing snapshot"
            )
        if not leg.available:
            raise TravelTimeUnavailableError(
                origin, destination, leg.unavailable_reason or "unavailable"
            )
        return leg.estimate()
