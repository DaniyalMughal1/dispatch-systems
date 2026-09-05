"""Deterministic travel-time providers for the validation corpus.

All SYNTHETIC or DISPATCH_TEST_ONLY routing -- none of these know anything about real roads.
They exist so a scenario can pin travel seconds exactly (threshold - 1 / threshold / threshold + 1
tests need exact control), express asymmetric roads, inject vendor-style failures, and observe
the request sequence the optimizer issues. `dispatch_api.travel` never imports this module.
"""

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.travel import TravelTimeUnavailableError

Pair = tuple[Location, Location]


class MatrixTravelTimeProvider:
    """Explicit (origin, destination) -> TravelEstimate table.

    - Asymmetric by construction: (a, b) and (b, a) are separate entries unless `symmetric`
      mirrored them at build time.
    - A pair that is not in the table raises TravelTimeUnavailableError unless `fallback` is
      given; nothing is ever guessed.
    - `unavailable_pairs` and `unavailable_locations` inject explicit failures on top of the
      table (a vendor `ROUTE_NOT_FOUND`, a bad coordinate).
    - `calls` records every lookup in order so a test can assert request sequence, cache
      hit/miss behaviour, or that a leg was never requested.
    """

    def __init__(
        self,
        entries: Mapping[Pair, TravelEstimate],
        *,
        fallback: Callable[[Location, Location], TravelEstimate] | None = None,
        unavailable_pairs: frozenset[Pair] = frozenset(),
        unavailable_locations: frozenset[Location] = frozenset(),
    ) -> None:
        self._entries = dict(entries)
        self._fallback = fallback
        self._unavailable_pairs = unavailable_pairs
        self._unavailable_locations = unavailable_locations
        self.calls: list[Pair] = []

    @classmethod
    def from_seconds(
        cls,
        seconds: Mapping[Pair, int],
        *,
        symmetric: bool = False,
        meters_per_second: float = 10.0,
        default_seconds: int | None = None,
        fallback: Callable[[Location, Location], TravelEstimate] | None = None,
        unavailable_pairs: frozenset[Pair] = frozenset(),
        unavailable_locations: frozenset[Location] = frozenset(),
    ) -> "MatrixTravelTimeProvider":
        """`default_seconds` gives every unlisted pair a fixed duration (still an explicit,
        documented value -- never a guess derived from coordinates)."""
        if default_seconds is not None:
            default_estimate = TravelEstimate(
                duration_seconds=default_seconds,
                distance_meters=int(round(default_seconds * meters_per_second)),
            )
            fallback = lambda _o, _d: default_estimate  # noqa: E731
        entries: dict[Pair, TravelEstimate] = {}
        for (origin, destination), duration in seconds.items():
            estimate = TravelEstimate(
                duration_seconds=duration,
                distance_meters=int(round(duration * meters_per_second)),
            )
            entries[(origin, destination)] = estimate
            if symmetric:
                entries.setdefault((destination, origin), estimate)
        return cls(
            entries,
            fallback=fallback,
            unavailable_pairs=unavailable_pairs,
            unavailable_locations=unavailable_locations,
        )

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        self.calls.append((origin, destination))
        if origin in self._unavailable_locations or destination in self._unavailable_locations:
            raise TravelTimeUnavailableError(origin, destination, "location marked unavailable")
        if (origin, destination) in self._unavailable_pairs:
            raise TravelTimeUnavailableError(origin, destination, "pair marked unavailable")
        estimate = self._entries.get((origin, destination))
        if estimate is not None:
            return estimate
        if self._fallback is not None:
            return self._fallback(origin, destination)
        raise TravelTimeUnavailableError(origin, destination, "pair not in travel matrix")


@dataclass(frozen=True)
class PlanePoint:
    x_km: float
    y_km: float


class PlanarTravelTimeProvider:
    """Euclidean travel on a flat plane at a constant speed.

    Locations are registered with their plane coordinates (`points`), so the lat/lon on the
    Location is display-only (DERIVED) and the matrix never depends on a geodesic round trip.
    Duration is rounded to whole seconds. Used by the generative scenarios (SYNTHETIC) and the
    Cordeau DARP adaptation, whose instances define travel time as Euclidean distance on a
    [-10, 10] km square at 1 km per minute.
    """

    def __init__(
        self,
        points: Mapping[Location, PlanePoint],
        *,
        meters_per_second: float,
        unavailable_locations: frozenset[Location] = frozenset(),
        unavailable_pairs: frozenset[Pair] = frozenset(),
    ) -> None:
        self._points = dict(points)
        self._meters_per_second = meters_per_second
        self._unavailable_locations = unavailable_locations
        self._unavailable_pairs = unavailable_pairs
        self.calls: list[Pair] = []

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        self.calls.append((origin, destination))
        if origin in self._unavailable_locations or destination in self._unavailable_locations:
            raise TravelTimeUnavailableError(origin, destination, "location marked unavailable")
        if (origin, destination) in self._unavailable_pairs:
            raise TravelTimeUnavailableError(origin, destination, "pair marked unavailable")
        a = self._points.get(origin)
        b = self._points.get(destination)
        if a is None or b is None:
            raise TravelTimeUnavailableError(origin, destination, "location not on the plane")
        distance_m = math.hypot(a.x_km - b.x_km, a.y_km - b.y_km) * 1000.0
        return TravelEstimate(
            duration_seconds=int(round(distance_m / self._meters_per_second)),
            distance_meters=int(round(distance_m)),
        )


class FailingTravelTimeProvider:
    """Every lookup raises `error` -- a provider that is entirely down, or one whose transport
    times out. `error` is any exception instance: a TravelTimeUnavailableError models the
    contract's explicit failure path; anything else models an unexpected crash the contract
    says must never become a fabricated estimate."""

    def __init__(self, error: Exception) -> None:
        self._error = error
        self.calls: list[Pair] = []

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        self.calls.append((origin, destination))
        raise self._error


class CountingFailureProvider:
    """Delegates to `inner` but fails the N-th ... M-th lookups (0-based, inclusive range) --
    a partial-batch failure, or a provider that dies mid-run."""

    def __init__(
        self,
        inner: MatrixTravelTimeProvider | PlanarTravelTimeProvider,
        *,
        fail_from: int,
        fail_to: int,
        error_factory: Callable[[Location, Location], Exception] | None = None,
    ) -> None:
        self._inner = inner
        self._fail_from = fail_from
        self._fail_to = fail_to
        self._error_factory = error_factory
        self.calls: list[Pair] = []

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        index = len(self.calls)
        self.calls.append((origin, destination))
        if self._fail_from <= index <= self._fail_to:
            if self._error_factory is not None:
                raise self._error_factory(origin, destination)
            raise TravelTimeUnavailableError(origin, destination, f"injected failure #{index}")
        return self._inner.get_travel_estimate(origin, destination)


class CachingBatchProvider:
    """A BatchTravelTimeProvider-shaped wrapper: `prefetch` warms a cache in the order the
    optimizer enumerates pairs (which a test may shuffle via `prefetch_order`), and per-lookup
    calls record whether they hit the cache. Lets a scenario prove that schedule output is
    independent of prefetch order and of cache hit/miss combinations."""

    def __init__(
        self,
        inner: MatrixTravelTimeProvider | PlanarTravelTimeProvider,
        *,
        prefetch_order: Callable[[list[Pair]], list[Pair]] | None = None,
    ) -> None:
        self._inner = inner
        self._prefetch_order = prefetch_order
        self._cache: dict[Pair, TravelEstimate] = {}
        self.prefetched: list[Pair] = []
        self.hits = 0
        self.misses = 0

    def prefetch(self, pairs: Iterable[Pair]) -> None:
        ordered = list(pairs)
        if self._prefetch_order is not None:
            ordered = self._prefetch_order(ordered)
        for origin, destination in ordered:
            self.prefetched.append((origin, destination))
            try:
                self._cache[(origin, destination)] = self._inner.get_travel_estimate(
                    origin, destination
                )
            except TravelTimeUnavailableError:
                continue  # best-effort: never fabricate, let the per-lookup path raise

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        cached = self._cache.get((origin, destination))
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        estimate = self._inner.get_travel_estimate(origin, destination)
        self._cache[(origin, destination)] = estimate
        return estimate
