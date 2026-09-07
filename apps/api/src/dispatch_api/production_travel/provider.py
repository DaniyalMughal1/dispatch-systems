"""GoogleRoutesTravelTimeProvider -- the only class outside this package anything imports.

Satisfies dispatch_api.travel.TravelTimeProvider and, additively,
dispatch_api.travel.BatchTravelTimeProvider. Never imports dispatch_api.optimizer. No
Google-specific type ever crosses this class's public surface -- get_travel_estimate returns
the existing, unmodified TravelEstimate and raises the existing, unmodified
TravelTimeUnavailableError (docs/specs/travel-provider.md section 4).
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from time import monotonic
from time import sleep as real_sleep

import httpx

from dispatch_api.models import Location, TravelEstimate
from dispatch_api.travel import TravelProviderIdentity, TravelTimeUnavailableError

from .cache import TravelEstimateCache, cache_key
from .client import (
    GoogleRoutesClient,
    MalformedResponseError,
    PermanentRequestError,
    TransientRequestError,
)
from .config import GoogleRoutesConfig, load_config

PROVIDER_NAME = "google-routes"
PROVIDER_VERSION = "google-routes-v1"
ROUTING_MODE = "TRAFFIC_UNAWARE"
MAX_ELEMENTS_PER_REQUEST = 625
"""Google Compute Route Matrix's documented per-request element cap for non-transit,
non-TRAFFIC_AWARE_OPTIMAL requests -- re-verify before production launch (docs/specs/
travel-provider.md section 2)."""
RATE_LIMIT_ELEMENTS_PER_MINUTE = 3000
"""Google's documented Compute Route Matrix rate limit -- re-verify before production
launch."""


class _RateLimiter:
    """Paces outgoing element counts to stay under a per-minute quota via bounded sequential
    sleeps -- no concurrency, no async subsystem (docs/specs/travel-provider.md decision D5's
    explicit rate-limit rule). Shared between the single-pair and batch paths so neither can
    independently exceed the quota."""

    def __init__(
        self,
        elements_per_minute: int,
        *,
        sleep_fn: Callable[[float], None],
        now_fn: Callable[[], float],
    ) -> None:
        self._elements_per_minute = elements_per_minute
        self._sleep_fn = sleep_fn
        self._now_fn = now_fn
        self._window_start = now_fn()
        self._elements_in_window = 0

    def reserve(self, element_count: int, *, deadline: float | None = None) -> None:
        now = self._now_fn()
        if now - self._window_start >= 60.0:
            self._window_start = now
            self._elements_in_window = 0

        if self._elements_in_window + element_count > self._elements_per_minute:
            wait_seconds = 60.0 - (now - self._window_start)
            if deadline is not None:
                wait_seconds = min(wait_seconds, max(0.0, deadline - now))
            if wait_seconds > 0:
                self._sleep_fn(wait_seconds)
            self._window_start = self._now_fn()
            self._elements_in_window = 0

        self._elements_in_window += element_count


def _chunk(items: list[Location], size: int) -> Iterable[list[Location]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _canonical_pair_order(
    pair: tuple[Location, Location],
) -> tuple[float, float, str, float, float, str]:
    """Process-independent sort key for the pairs handed to prefetch().

    The optimizer enumerates travel pairs into a set, and Location's hash covers its str label,
    so set iteration order -- and therefore which pairs share one matrix request -- changed with
    each process's hash seed. Any whole-request failure (transport error, rejected request,
    prefetch budget exceeded) then marked a different subset of pairs unavailable from one run to
    the next, and two fresh-process runs of the same input against the live API produced
    different schedules (docs/PILOT_READINESS.md, "Live Google Routes attempt (2026-09-01)").
    Ordering by the pair's own coordinates makes the request sequence a function of the pair
    set alone. The label is only a tie-breaker; it never changes which pairs are requested.
    """
    origin, destination = pair
    return (
        origin.latitude,
        origin.longitude,
        origin.label or "",
        destination.latitude,
        destination.longitude,
        destination.label or "",
    )


class GoogleRoutesTravelTimeProvider:
    def __init__(
        self,
        config: GoogleRoutesConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = real_sleep,
        now_fn: Callable[[], float] = monotonic,
        rate_limit_elements_per_minute: int = RATE_LIMIT_ELEMENTS_PER_MINUTE,
    ) -> None:
        self._config = config if config is not None else load_config()
        self._client = GoogleRoutesClient(
            self._config.api_key,
            timeout_seconds=self._config.timeout_seconds,
            transport=transport,
            sleep_fn=sleep_fn,
        )
        self._cache = TravelEstimateCache(
            self._config.cache_ttl_seconds,
            self._config.negative_cache_ttl_seconds,
            now_fn=now_fn,
        )
        self._now_fn = now_fn
        self._rate_limiter = _RateLimiter(
            rate_limit_elements_per_minute, sleep_fn=sleep_fn, now_fn=now_fn
        )

    def close(self) -> None:
        self._client.close()

    def describe(self) -> TravelProviderIdentity:
        """dispatch_api.travel.DescribedTravelTimeProvider: the same module constants the
        cache key and the shadow-pilot report already use, now persisted on every routing
        snapshot (docs/specs/proposal-history.md decision D4)."""
        return TravelProviderIdentity(
            provider_name=PROVIDER_NAME,
            provider_version=PROVIDER_VERSION,
            routing_mode=ROUTING_MODE,
        )

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        key = cache_key(origin, destination, ROUTING_MODE, PROVIDER_VERSION)
        cached = self._cache.get_positive(key)
        if cached is not None:
            return cached

        if not self._cache.is_negative(key):
            self._rate_limiter.reserve(1)
            self._fetch_and_cache_chunk(origin, [destination])

        cached = self._cache.get_positive(key)
        if cached is not None:
            return cached
        reason = self._cache.negative_reason(key) or "no route available"
        raise TravelTimeUnavailableError(origin, destination, reason)

    def prefetch(self, pairs: Iterable[tuple[Location, Location]]) -> None:
        """Batches `pairs` into as few matrix requests as possible (grouped by shared
        origin, chunked to MAX_ELEMENTS_PER_REQUEST), populating the cache so a subsequent
        get_travel_estimate loop hits a warm cache instead of the network. Bounded by
        config.max_operation_seconds -- once exceeded, every not-yet-fetched pair is
        negatively cached so a later get_travel_estimate call fails fast rather than
        re-attempting individually or hanging. Never fabricates a value for a pair it could
        not resolve in time. The request sequence depends only on the set of pairs, never on
        the order they arrive in (see _canonical_pair_order)."""
        deadline = self._now_fn() + self._config.max_operation_seconds
        grouped = self._dedupe_and_group(sorted(pairs, key=_canonical_pair_order))

        for origin, destinations in grouped.items():
            for chunk in _chunk(destinations, MAX_ELEMENTS_PER_REQUEST):
                if self._now_fn() >= deadline:
                    self._negative_cache_all(origin, chunk, "prefetch budget exceeded")
                    continue
                self._rate_limiter.reserve(len(chunk), deadline=deadline)
                self._fetch_and_cache_chunk(origin, chunk)

    def _dedupe_and_group(
        self, pairs: Iterable[tuple[Location, Location]]
    ) -> dict[Location, list[Location]]:
        grouped: dict[Location, list[Location]] = defaultdict(list)
        seen: dict[Location, set[Location]] = defaultdict(set)
        for origin, destination in pairs:
            key = cache_key(origin, destination, ROUTING_MODE, PROVIDER_VERSION)
            if self._cache.get_positive(key) is not None or self._cache.is_negative(key):
                continue
            if destination in seen[origin]:
                continue
            seen[origin].add(destination)
            grouped[origin].append(destination)
        return grouped

    def _fetch_and_cache_chunk(self, origin: Location, destinations: list[Location]) -> None:
        try:
            cells = self._client.compute_route_matrix([origin], destinations)
        except TransientRequestError as exc:
            self._negative_cache_all(origin, destinations, f"transient failure: {exc}")
            return
        except PermanentRequestError as exc:
            self._negative_cache_all(origin, destinations, f"request rejected: {exc}")
            return
        except MalformedResponseError as exc:
            self._negative_cache_all(origin, destinations, f"malformed response: {exc}")
            return

        by_destination_index = {c.destination_index: c for c in cells if c.origin_index == 0}
        for index, destination in enumerate(destinations):
            key = cache_key(origin, destination, ROUTING_MODE, PROVIDER_VERSION)
            cell = by_destination_index.get(index)
            if cell is None:
                self._cache.set_negative(key, "missing matrix cell")
            elif not cell.ok:
                self._cache.set_negative(key, cell.reason or "route not found")
            else:
                assert cell.duration_seconds is not None
                assert cell.distance_meters is not None
                self._cache.set_positive(
                    key,
                    TravelEstimate(
                        duration_seconds=cell.duration_seconds, distance_meters=cell.distance_meters
                    ),
                )

    def _negative_cache_all(
        self, origin: Location, destinations: list[Location], reason: str
    ) -> None:
        for destination in destinations:
            key = cache_key(origin, destination, ROUTING_MODE, PROVIDER_VERSION)
            self._cache.set_negative(key, reason)
