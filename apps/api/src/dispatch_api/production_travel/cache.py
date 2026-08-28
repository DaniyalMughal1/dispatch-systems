"""In-process, in-memory TTL cache for travel estimates.

Positive entries (a real successful estimate) and negative entries (a confirmed unavailable
route) get separate, independently configurable TTLs. Scoped to one provider instance's
lifetime -- never persisted across process restarts, never distributed (docs/specs/
travel-provider.md section 7/I -- avoids premature distributed-cache infrastructure).
Not thread-safe, matching the rest of this synchronous, single-process scheduling
architecture.
"""

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

from dispatch_api.models import Location, TravelEstimate

CacheKey = tuple[float, float, float, float, str, str]
"""(origin.latitude, origin.longitude, destination.latitude, destination.longitude,
routing_mode, provider_version). `Location.label` is deliberately excluded (never affects the
real route). Departure time is deliberately excluded -- V1 uses static/TRAFFIC_UNAWARE
duration only (docs/specs/travel-provider.md decision D2); if traffic-awareness is ever
approved later, departure time (bucketed) would need to join this key."""


def cache_key(
    origin: Location, destination: Location, routing_mode: str, provider_version: str
) -> CacheKey:
    return (
        origin.latitude,
        origin.longitude,
        destination.latitude,
        destination.longitude,
        routing_mode,
        provider_version,
    )


@dataclass(frozen=True)
class _PositiveEntry:
    estimate: TravelEstimate
    expires_at: float


@dataclass(frozen=True)
class _NegativeEntry:
    reason: str
    expires_at: float


class TravelEstimateCache:
    def __init__(
        self,
        positive_ttl_seconds: float,
        negative_ttl_seconds: float,
        *,
        now_fn: Callable[[], float] = monotonic,
    ) -> None:
        self._positive_ttl_seconds = positive_ttl_seconds
        self._negative_ttl_seconds = negative_ttl_seconds
        self._now_fn = now_fn
        self._positive: dict[CacheKey, _PositiveEntry] = {}
        self._negative: dict[CacheKey, _NegativeEntry] = {}

    def get_positive(self, key: CacheKey) -> TravelEstimate | None:
        entry = self._positive.get(key)
        if entry is None or entry.expires_at <= self._now_fn():
            return None
        return entry.estimate

    def is_negative(self, key: CacheKey) -> bool:
        entry = self._negative.get(key)
        return entry is not None and entry.expires_at > self._now_fn()

    def negative_reason(self, key: CacheKey) -> str | None:
        entry = self._negative.get(key)
        if entry is None or entry.expires_at <= self._now_fn():
            return None
        return entry.reason

    def set_positive(self, key: CacheKey, estimate: TravelEstimate) -> None:
        self._positive[key] = _PositiveEntry(
            estimate=estimate, expires_at=self._now_fn() + self._positive_ttl_seconds
        )
        self._negative.pop(key, None)

    def set_negative(self, key: CacheKey, reason: str) -> None:
        self._negative[key] = _NegativeEntry(
            reason=reason, expires_at=self._now_fn() + self._negative_ttl_seconds
        )
        self._positive.pop(key, None)
