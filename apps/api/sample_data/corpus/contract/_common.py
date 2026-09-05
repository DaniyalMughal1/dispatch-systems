"""Shared helpers for contract fixtures."""

from collections.abc import Callable
from datetime import datetime

from dispatch_api.explanations import UnscheduledReasonCode as R
from dispatch_api.models import (
    Assignment,
    Location,
    SchedulingRequest,
    SchedulingResult,
    TimeWindow,
    TripId,
)

from ..builders import Fleet, Plane, at, window
from ..provenance import Provenance, test_only_provenance
from ..providers import MatrixTravelTimeProvider

Check = Callable[[SchedulingRequest, SchedulingResult], None]

FULL_DAY: TimeWindow = window(at(6), at(20))


def provenance(name: str, notes: str = "") -> Provenance:
    return test_only_provenance(f"contract fixture {name}", notes=notes)


def one_pairing(
    plane: Plane,
    *,
    name: str = "a",
    start: Location | None = None,
    end: Location | None = None,
    shift: TimeWindow | None = None,
    availability: TimeWindow | None = None,
) -> tuple[Fleet, Location]:
    depot = start if start is not None else plane.loc(0.0, 0.0, "depot")
    fleet = Fleet()
    fleet.add(
        name,
        depot,
        end=end,
        shift=shift or FULL_DAY,
        availability=availability or FULL_DAY,
    )
    return fleet, depot


def matrix(
    seconds: dict[tuple[Location, Location], int],
    *,
    default_seconds: int | None = 600,
    symmetric: bool = True,
    unavailable_pairs: frozenset[tuple[Location, Location]] = frozenset(),
    unavailable_locations: frozenset[Location] = frozenset(),
) -> MatrixTravelTimeProvider:
    return MatrixTravelTimeProvider.from_seconds(
        seconds,
        symmetric=symmetric,
        default_seconds=default_seconds,
        unavailable_pairs=unavailable_pairs,
        unavailable_locations=unavailable_locations,
    )


def assignment_of(result: SchedulingResult, trip_id: str) -> Assignment:
    for assignment in result.assignments:
        if assignment.trip_id == TripId(trip_id):
            return assignment
    raise AssertionError(f"trip {trip_id!r} is not scheduled")


def pickup_at(trip_id: str, instant: datetime) -> Check:
    def check(_request: SchedulingRequest, result: SchedulingResult) -> None:
        actual = assignment_of(result, trip_id).scheduled_pickup_time
        assert actual == instant, f"{trip_id}: pickup {actual.isoformat()} != {instant.isoformat()}"

    return check


def dropoff_at(trip_id: str, instant: datetime) -> Check:
    def check(_request: SchedulingRequest, result: SchedulingResult) -> None:
        actual = assignment_of(result, trip_id).scheduled_dropoff_time
        assert actual == instant, (
            f"{trip_id}: dropoff {actual.isoformat()} != {instant.isoformat()}"
        )

    return check


def dropoff_within(trip_id: str, start: datetime, end: datetime) -> Check:
    def check(_request: SchedulingRequest, result: SchedulingResult) -> None:
        actual = assignment_of(result, trip_id).scheduled_dropoff_time
        assert start <= actual <= end, f"{trip_id}: dropoff {actual.isoformat()} not in range"

    return check


def assigned_to(trip_id: str, vehicle_id: str) -> Check:
    def check(_request: SchedulingRequest, result: SchedulingResult) -> None:
        actual = assignment_of(result, trip_id).vehicle_id
        assert actual == vehicle_id, f"{trip_id}: on {actual!r}, expected {vehicle_id!r}"

    return check


NO_FEASIBLE = frozenset({R.NO_FEASIBLE_PAIRING})
CONTENTION = frozenset({R.GLOBAL_SCHEDULING_CONTENTION})
