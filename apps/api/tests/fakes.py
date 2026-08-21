"""Test doubles for dispatch_api.travel — NOT for production use.

FakeTravelTimeProvider satisfies TravelTimeProvider structurally (via
typing.Protocol) using a straight-line haversine-distance estimate. This
exists only so constraint-function tests can avoid a real routing
dependency; apps/api/src/dispatch_api/travel.py never imports this module.
"""

import math

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.travel import TravelTimeUnavailableError

_EARTH_RADIUS_METERS = 6_371_000
_ASSUMED_SPEED_METERS_PER_SECOND = 11.0  # ~40 km/h, a rough urban-driving average


class FakeTravelTimeProvider:
    """Test double for TravelTimeProvider — deterministic, dependency-free,
    NOT remotely accurate (straight-line distance at a fixed assumed speed).

    Locations in `unavailable_locations` make get_travel_estimate raise
    TravelTimeUnavailableError, for exercising failure-handling paths.
    """

    def __init__(self, unavailable_locations: frozenset[Location] = frozenset()) -> None:
        self._unavailable_locations = unavailable_locations

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        if origin in self._unavailable_locations or destination in self._unavailable_locations:
            raise TravelTimeUnavailableError(
                origin, destination, "location marked unavailable in FakeTravelTimeProvider"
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
