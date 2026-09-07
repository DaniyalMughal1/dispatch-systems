"""Test doubles for dispatch_api.travel — NOT for production use.

FakeTravelTimeProvider satisfies TravelTimeProvider structurally (via
typing.Protocol) using a straight-line haversine-distance estimate. This
exists only so constraint-function tests can avoid a real routing
dependency; apps/api/src/dispatch_api/travel.py never imports this module.
"""

import math

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.travel import TravelProviderIdentity, TravelTimeUnavailableError

_EARTH_RADIUS_METERS = 6_371_000
_ASSUMED_SPEED_METERS_PER_SECOND = 11.0  # ~40 km/h, a rough urban-driving average

FAKE_PROVIDER_IDENTITY = TravelProviderIdentity(
    provider_name="fake-haversine",
    provider_version="fake-v1",
    routing_mode="STRAIGHT_LINE",
)
"""Truthful metadata for this test double (docs/specs/proposal-history.md decision D4): a
straight-line estimate, explicitly not a routing engine. Persisted on routing snapshots
produced in the default test suite so no test ever records fabricated provider provenance."""


class FakeTravelTimeProvider:
    """Test double for TravelTimeProvider — deterministic, dependency-free,
    NOT remotely accurate (straight-line distance at a fixed assumed speed).

    Locations in `unavailable_locations` make get_travel_estimate raise
    TravelTimeUnavailableError, for exercising failure-handling paths.

    `duration_scale` multiplies every returned duration (distance is unchanged) -- a
    deterministic stand-in for "the same vendor returned different durations for the same
    pairs on a later day" (docs/specs/proposal-history.md section 9's drift regression). The
    identity reported by describe() deliberately does NOT change with the scale: the real
    2026-09-04 -> 2026-09-07 event was the same provider/version/mode answering differently.

    `call_count` counts get_travel_estimate calls so a test can assert a historical path never
    consulted this provider.
    """

    def __init__(
        self,
        unavailable_locations: frozenset[Location] = frozenset(),
        *,
        duration_scale: float = 1.0,
    ) -> None:
        if duration_scale <= 0:
            raise ValueError("duration_scale must be positive")
        self._unavailable_locations = unavailable_locations
        self._duration_scale = duration_scale
        self.call_count = 0

    def describe(self) -> TravelProviderIdentity:
        return FAKE_PROVIDER_IDENTITY

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        self.call_count += 1
        if origin in self._unavailable_locations or destination in self._unavailable_locations:
            raise TravelTimeUnavailableError(
                origin, destination, "location marked unavailable in FakeTravelTimeProvider"
            )
        distance_meters = _haversine_distance_meters(origin, destination)
        duration_seconds = int(
            distance_meters / _ASSUMED_SPEED_METERS_PER_SECOND * self._duration_scale
        )
        return TravelEstimate(
            duration_seconds=duration_seconds, distance_meters=int(distance_meters)
        )


def _haversine_distance_meters(a: Location, b: Location) -> float:
    lat1, lon1 = math.radians(a.latitude), math.radians(a.longitude)
    lat2, lon2 = math.radians(b.latitude), math.radians(b.longitude)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * _EARTH_RADIUS_METERS * math.asin(math.sqrt(h))
