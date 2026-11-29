"""Travel-time capability abstraction consumed by the constraint layer.

dispatch_api.constraints depends on this Protocol, never on a concrete routing
backend. Real implementations (live API call, precomputed matrix) and test
doubles both satisfy TravelTimeProvider structurally — no inheritance
required. The integration mechanism itself is not decided here (see
docs/ARCHITECTURE.md's Phase 3C decision log entry).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from dispatch_api.models import Location, TravelEstimate


@dataclass(frozen=True)
class TravelProviderIdentity:
    """Truthful, provider-supplied description of what produced a set of travel estimates
    (docs/specs/proposal-history.md section 3.2). Persisted verbatim on every routing snapshot
    so a historical proposal can say which provider, version, and routing mode it consumed.
    Never fabricated: a provider that cannot describe itself simply does not implement
    DescribedTravelTimeProvider, and persistence-generating paths fail closed."""

    provider_name: str
    provider_version: str
    routing_mode: str

    def __post_init__(self) -> None:
        for field_name in ("provider_name", "provider_version", "routing_mode"):
            value = getattr(self, field_name)
            if not value or not value.strip():
                raise ValueError(f"TravelProviderIdentity.{field_name} must not be blank")


class TravelTimeUnavailableError(Exception):
    """Raised by a TravelTimeProvider when it cannot produce an estimate.

    Carries origin/destination/reason so a catching constraint function can
    build a human-explainable ConstraintViolation.message per CLAUDE.md §6,
    rather than a bare "estimate unavailable".
    """

    def __init__(self, origin: Location, destination: Location, reason: str) -> None:
        self.origin = origin
        self.destination = destination
        self.reason = reason
        super().__init__(f"No travel estimate {origin!r} -> {destination!r}: {reason}")


@runtime_checkable
class TravelTimeProvider(Protocol):
    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        """Return a travel estimate between two Locations.

        Raises TravelTimeUnavailableError if no estimate can be produced (e.g.
        routing API failure, coordinates outside coverage, missing matrix
        entry). Callers in constraints.py must catch this and translate it
        into a structured ConstraintViolation — never let it propagate and
        crash scheduling.
        """
        ...


@runtime_checkable
class BatchTravelTimeProvider(Protocol):
    """Additive, optional capability a TravelTimeProvider MAY also implement (docs/specs/
    travel-provider.md decision D5) so a caller can warm the provider's cache for many
    (origin, destination) pairs via as few matrix/batch requests as the provider supports,
    before a series of individual get_travel_estimate calls.

    dispatch_api.optimizer checks `isinstance(provider, BatchTravelTimeProvider)` before
    calling prefetch() -- a strict no-op for any provider that does not implement this
    (FakeTravelTimeProvider, SampleTravelTimeProvider). Only
    dispatch_api.production_travel.GoogleRoutesTravelTimeProvider implements it today.
    """

    def prefetch(self, pairs: Iterable[tuple[Location, Location]]) -> None:
        """Best-effort warm the provider's cache for every (origin, destination) pair in
        `pairs`. Never raises for an individual unresolvable pair -- a failed, missing, or
        not-yet-attempted pair simply remains uncached (or becomes negatively cached),
        surfacing later as a TravelTimeUnavailableError from a subsequent
        get_travel_estimate call for that exact pair, exactly as if prefetch had never been
        called at all. Never fabricates a value for a pair it could not resolve.
        """
        ...


@runtime_checkable
class DescribedTravelTimeProvider(Protocol):
    """Additive, optional capability a TravelTimeProvider MAY also implement (docs/specs/
    proposal-history.md decision D4) so the routing-snapshot recorder can persist truthful
    provider metadata. The core scheduling contract (get_travel_estimate) is unchanged; this
    Protocol exists only so provenance is supplied by the provider itself rather than assumed.
    """

    def describe(self) -> TravelProviderIdentity:
        """Return this provider's stable identity. Must be a constant fact about the
        implementation (name, implementation/API version, routing mode), never a per-request
        value."""
        ...
