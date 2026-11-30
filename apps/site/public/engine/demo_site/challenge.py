"""You vs. CP-SAT: turn a visitor's hand-made assignment into a schedule and judge it.

The visitor decides which van serves which trips, and in what order. `plan_times` gives each van's
trips, in that order, the earliest times its route allows (never before a pickup window opens,
never after it closes), and
`dispatch_api.independent_validator.validate_schedule` -- the same validator that guards every
solver proposal -- decides whether the result is legal. `schedule_metrics` scores any schedule,
the visitor's or the solver's, with one function, so both sides are measured the same way.

`plan_times` is presentation glue, not a solver: it never reorders, drops or repairs anything, and
whatever it produces is checked by the validator. Runs in Pyodide (standard library and
`dispatch_api.models` / `travel` / `constraints` / `independent_validator` only).
"""

from datetime import timedelta
from typing import Any

from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import (
    Assignment,
    Location,
    SchedulingException,
    SchedulingRequest,
    SchedulingResult,
    TripId,
    VehicleId,
)
from dispatch_api.travel import TravelTimeProvider, TravelTimeUnavailableError

from .lanes import lane_segments
from .travel import MatrixTravelTimeProvider

Json = dict[str, Any]


def _seconds(provider: TravelTimeProvider, a: Location, b: Location) -> int:
    try:
        return provider.get_travel_estimate(a, b).duration_seconds
    except TravelTimeUnavailableError:
        return 0  # the validator reports TRAVEL_ESTIMATE_UNAVAILABLE for this leg


def plan_times(
    request: SchedulingRequest, provider: TravelTimeProvider, lanes: dict[str, list[str]]
) -> SchedulingResult:
    trips = {t.trip_id: t for t in request.trips}
    drivers = {d.driver_id: d for d in request.drivers}
    vehicles = {v.vehicle_id: v for v in request.vehicles}
    assigned: set[str] = set()
    assignments: list[Assignment] = []
    for pairing in request.pairings:
        driver = drivers[pairing.driver_id]
        vehicle = vehicles[pairing.vehicle_id]
        clock = max(driver.shift.start, vehicle.availability_window.start)
        here = pairing.start_location
        for trip_id in lanes.get(pairing.vehicle_id, []):
            trip = trips[TripId(trip_id)]
            arrival = clock + timedelta(seconds=_seconds(provider, here, trip.pickup_location))
            pickup = min(max(arrival, trip.pickup_window.start), trip.pickup_window.end)
            ride = _seconds(provider, trip.pickup_location, trip.dropoff_location)
            dropoff = pickup + timedelta(seconds=(trip.dwell_time_minutes or 0) * 60 + ride)
            assignments.append(
                Assignment(
                    trip_id=trip.trip_id,
                    driver_id=pairing.driver_id,
                    vehicle_id=VehicleId(pairing.vehicle_id),
                    scheduled_pickup_time=pickup,
                    scheduled_dropoff_time=dropoff,
                )
            )
            assigned.add(trip_id)
            clock, here = dropoff, trip.dropoff_location
    # A trip the visitor did not place is simply unscheduled. No reason is invented for it.
    exceptions = [
        SchedulingException(trip_id=t.trip_id, violated_constraints=[])
        for t in request.trips
        if t.trip_id not in assigned
    ]
    return SchedulingResult(
        operating_day=request.operating_day, assignments=assignments, exceptions=exceptions
    )


def schedule_metrics(
    request: SchedulingRequest, provider: TravelTimeProvider, result: SchedulingResult
) -> Json:
    """The SO1/SO2 objective values plus descriptive travel figures for any schedule."""
    trips = {t.trip_id: t for t in request.trips}
    pairings = {p.vehicle_id: p for p in request.pairings}
    lateness: list[int] = []
    for a in result.assignments:
        appointment = trips[a.trip_id].appointment_time
        if appointment is not None:
            lateness.append(max(0, int((a.scheduled_dropoff_time - appointment).total_seconds())))
    empty_seconds = empty_meters = loaded_seconds = 0
    for vehicle_id, pairing in pairings.items():
        mine = sorted(
            (a for a in result.assignments if a.vehicle_id == vehicle_id),
            key=lambda a: (a.scheduled_pickup_time, a.scheduled_dropoff_time, str(a.trip_id)),
        )
        here = pairing.start_location
        for a in mine:
            trip = trips[a.trip_id]
            try:
                leg = provider.get_travel_estimate(here, trip.pickup_location)
                empty_seconds += leg.duration_seconds
                empty_meters += leg.distance_meters
            except TravelTimeUnavailableError:
                pass
            loaded_seconds += int(
                (a.scheduled_dropoff_time - a.scheduled_pickup_time).total_seconds()
            )
            here = trip.dropoff_location
        if mine and pairing.end_location is not None:
            try:
                leg = provider.get_travel_estimate(here, pairing.end_location)
                empty_seconds += leg.duration_seconds
                empty_meters += leg.distance_meters
            except TravelTimeUnavailableError:
                pass
    return {
        "scheduled_count": len(result.assignments),
        "total_trip_count": len(request.trips),
        "total_appointment_lateness_seconds": sum(lateness),
        "max_appointment_lateness_seconds": max(lateness, default=0),
        "late_trip_count": sum(1 for value in lateness if value > 0),
        "vehicles_used_count": len({a.vehicle_id for a in result.assignments}),
        "empty_travel_seconds": empty_seconds,
        "empty_travel_meters": empty_meters,
        "rider_aboard_seconds": loaded_seconds,
    }


def evaluate(
    request: SchedulingRequest, provider: MatrixTravelTimeProvider, lanes: dict[str, list[str]]
) -> Json:
    """Plan times for the visitor's lanes, validate independently, and score."""
    result = plan_times(request, provider, lanes)
    validation = validate_schedule(request, result, provider)
    return {
        "valid": validation.valid,
        "assignments": [
            {
                "trip": a.trip_id,
                "vehicle": a.vehicle_id,
                "pickup": int(a.scheduled_pickup_time.timestamp()),
                "dropoff": int(a.scheduled_dropoff_time.timestamp()),
            }
            for a in result.assignments
        ],
        "violations": [
            {
                "code": v.code.value,
                "trip": v.trip_id,
                "vehicle": v.vehicle_id,
                "constraint": None
                if v.source_violation is None
                else v.source_violation.constraint_type.value,
                "message": v.message,
            }
            for v in validation.violations
        ],
        "metrics": schedule_metrics(request, provider, result),
        "lanes": lane_segments(request, result.assignments, provider)[0],
    }
