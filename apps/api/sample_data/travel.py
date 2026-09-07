"""Deterministic synthetic travel-time provider for sample datasets -- NOT for production use.

Independent of apps/api/tests/fakes.py's FakeTravelTimeProvider by design: sample-data code must
never import from apps/api/tests/ (docs/specs/sample-datasets.md decision D2 / the approved
dependency rule -- tests may import sample_data, never the reverse). This implements the same
straight-line-distance-at-a-fixed-speed model for the same reason FakeTravelTimeProvider does:
deterministic, dependency-free, good enough to exercise real scheduling logic without claiming to
be a real routing engine.
"""

import math

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.travel import TravelProviderIdentity, TravelTimeUnavailableError

_EARTH_RADIUS_METERS = 6_371_000
_ASSUMED_SPEED_METERS_PER_SECOND = 11.0  # ~40 km/h, a rough urban-driving average

SAMPLE_PROVIDER_IDENTITY = TravelProviderIdentity(
    provider_name="sample-haversine",
    provider_version="sample-v1",
    routing_mode="STRAIGHT_LINE",
)
"""Truthful metadata for this synthetic provider (docs/specs/proposal-history.md decision D4)
-- a routing snapshot recorded from it says so explicitly, never claiming a real routing
engine."""


class SampleTravelTimeProvider:
    """Structurally satisfies dispatch_api.travel.TravelTimeProvider. Deterministic,
    dependency-free, NOT remotely accurate (straight-line distance at a fixed assumed speed).

    Locations in `unavailable_locations` make get_travel_estimate raise
    TravelTimeUnavailableError, for exercising the TRAVEL_ESTIMATE_UNAVAILABLE explanation case.
    """

    def __init__(self, unavailable_locations: frozenset[Location] = frozenset()) -> None:
        self._unavailable_locations = unavailable_locations

    def describe(self) -> TravelProviderIdentity:
        return SAMPLE_PROVIDER_IDENTITY

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        if origin in self._unavailable_locations or destination in self._unavailable_locations:
            raise TravelTimeUnavailableError(
                origin, destination, "location marked unavailable in SampleTravelTimeProvider"
            )
        distance_meters = _haversine_distance_meters(origin, destination)
        duration_seconds = int(distance_meters / _ASSUMED_SPEED_METERS_PER_SECOND)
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
