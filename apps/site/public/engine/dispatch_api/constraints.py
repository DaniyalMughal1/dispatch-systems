"""Hard-constraint checks (HC1-HC13) for the V1 scheduling problem.

Transcribed from the approved spec (GitHub issue #1). Pure, OR-Tools-independent
Python — this module must never import ortools or reference solver-specific
types. The future dispatch_api.optimizer package (not created yet) is
responsible for:
  - generating candidate Assignments to check
  - aggregating returned ConstraintViolations into SchedulingException objects
    across multiple pairings, including unassigned Trips

This module composes its own check_hc<N>_... functions for a SINGLE pairing
via evaluate_pairing_sequence (below) — calling the right check per candidate
and ordering/pairwise-walking a pairing's sequence to call HC8/HC9/HC10. It
does not decide which Trips go where, does not span multiple pairings, and
does not assemble a SchedulingResult — no schedule generation, no solver
variables, no objective functions live here.

Convention every check_hc<N>_... / check_trip_... function follows:
  - Returns None when the constraint is satisfied.
  - Returns a populated ConstraintViolation (correct ConstraintType, trip_id,
    and whichever of candidate_driver_id/candidate_vehicle_id are
    semantically relevant to THAT constraint) when violated.
  - Never raises for a business-rule violation — only TravelTimeUnavailableError
    propagates internally, until caught and translated into a
    ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE violation.

Four function categories, grouped by what data each HC actually needs (see
docs/ARCHITECTURE.md's Phase 3C decision log entry for the full rationale):

    Category A — static (HC1-5)
      Only need Trip/Vehicle/Driver — no Assignment or scheduled time at all.

    Category B — per-assignment (HC6, HC7, HC11, HC12)
      Need a candidate Assignment's scheduled_pickup_time/scheduled_dropoff_time.
      Each function's own parameters vary beyond that — HC6/HC7 need nothing
      else, HC11 needs driver+vehicle for their shift/availability windows,
      HC12 needs a TravelTimeProvider.

    Category C — sequence-level (HC8, HC9, HC10)
      Evaluate reachability across a driver-vehicle pairing's ordered
      sequence of trips for the day. HC8/HC10 take the pairing plus the
      first/last trip+assignment on it; HC9 is pairwise (prior trip/assignment,
      next trip/assignment) — iterating consecutive pairs across a pairing's
      full day is the future optimizer's job, not this module's.

    Category D — per-Trip feasibility (HC13, relocated)
      check_trip_max_ride_time_feasibility is NOT a per-assignment check like
      the others. HC12 already fixes ride duration to travel_estimate +
      dwell_time regardless of which candidate driver/vehicle/time is chosen,
      so HC13 is assignment-independent — evaluated once per Trip, before
      candidate assignment generation, rather than once per candidate. If a
      future routing model makes trip duration dependent on departure time,
      vehicle, pooling, or route sequence, HC13 may need to move back into
      per-assignment (Category B) or sequence-level (Category C) evaluation.
"""

import itertools
from dataclasses import dataclass
from datetime import timedelta
from typing import NamedTuple

from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    Driver,
    DriverId,
    DriverVehiclePairing,
    Location,
    TravelEstimate,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleTypeCompatibility,
)
from dispatch_api.travel import TravelTimeProvider, TravelTimeUnavailableError

HC12_TOLERANCE_SECONDS = 60
"""Rounding tolerance for HC12's travel-duration-consistency check.

Absorbs routing-estimate/arithmetic rounding without hiding real
inconsistencies. A module constant, not a runtime parameter — V1 has no
per-operator config surface yet (see docs/ARCHITECTURE.md's Phase 3C
decision log entry).
"""


def resolve_travel_estimate(
    origin: Location,
    destination: Location,
    travel_time_provider: TravelTimeProvider,
    *,
    trip_id: TripId,
    candidate_driver_id: DriverId | None,
    candidate_vehicle_id: VehicleId | None,
) -> TravelEstimate | ConstraintViolation:
    """Resolve a travel estimate, translating a provider failure into a
    structured ConstraintViolation instead of letting the exception escape.

    Shared by every HC check that needs a travel estimate (HC8, HC9, HC10,
    HC12, and the relocated HC13) so the TravelTimeUnavailableError ->
    ConstraintViolation translation logic lives in exactly one place. Also
    used directly by dispatch_api.optimizer for its own travel-time
    precomputation pass, so the CP-SAT model's failure translation matches
    this module's exactly.
    """
    try:
        return travel_time_provider.get_travel_estimate(origin, destination)
    except TravelTimeUnavailableError as exc:
        return ConstraintViolation(
            constraint_type=ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE,
            trip_id=trip_id,
            message=f"No travel estimate for {origin!r} -> {destination!r}: {exc.reason}",
            candidate_driver_id=candidate_driver_id,
            candidate_vehicle_id=candidate_vehicle_id,
        )


# --- Category A: static (HC1-5) --------------------------------------------


def check_hc1_seat_capacity(trip: Trip, vehicle: Vehicle) -> ConstraintViolation | None:
    """HC1: trip.passenger_count <= vehicle.seat_capacity."""
    if trip.passenger_count <= vehicle.seat_capacity:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.SEAT_CAPACITY_EXCEEDED,
        trip_id=trip.trip_id,
        message=(
            f"trip.passenger_count ({trip.passenger_count}) exceeds "
            f"vehicle.seat_capacity ({vehicle.seat_capacity})"
        ),
        candidate_vehicle_id=vehicle.vehicle_id,
    )


def check_hc2_wheelchair_capacity(trip: Trip, vehicle: Vehicle) -> ConstraintViolation | None:
    """HC2: trip.wheelchair_passenger_count <= vehicle.wheelchair_capacity."""
    if trip.wheelchair_passenger_count <= vehicle.wheelchair_capacity:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.WHEELCHAIR_CAPACITY_EXCEEDED,
        trip_id=trip.trip_id,
        message=(
            f"trip.wheelchair_passenger_count ({trip.wheelchair_passenger_count}) exceeds "
            f"vehicle.wheelchair_capacity ({vehicle.wheelchair_capacity})"
        ),
        candidate_vehicle_id=vehicle.vehicle_id,
    )


def check_hc3_vehicle_type_compatibility(
    trip: Trip, vehicle: Vehicle, compatibility: VehicleTypeCompatibility
) -> ConstraintViolation | None:
    """HC3: trip.required_vehicle_type in compatibility[vehicle.vehicle_type].

    A missing compatibility entry entirely is an IV8 input-validation
    failure, not an HC3 case — this function assumes IV8 already passed.
    """
    if trip.required_vehicle_type in compatibility[vehicle.vehicle_type]:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.VEHICLE_TYPE_INCOMPATIBLE,
        trip_id=trip.trip_id,
        message=(
            f"trip.required_vehicle_type ({trip.required_vehicle_type.name}) is not "
            f"compatible with vehicle.vehicle_type ({vehicle.vehicle_type.name})"
        ),
        candidate_vehicle_id=vehicle.vehicle_id,
    )


def check_hc4_driver_vehicle_eligibility(
    trip: Trip, driver: Driver, vehicle: Vehicle
) -> ConstraintViolation | None:
    """HC4: vehicle.vehicle_type in driver.qualified_vehicle_types.

    trip is required for ConstraintViolation.trip_id context even though the
    comparison itself doesn't reference any Trip field.
    """
    if vehicle.vehicle_type in driver.qualified_vehicle_types:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.DRIVER_VEHICLE_QUALIFICATION_MISMATCH,
        trip_id=trip.trip_id,
        message=(
            f"driver {driver.driver_id!r} is not qualified to operate "
            f"vehicle.vehicle_type ({vehicle.vehicle_type.name})"
        ),
        candidate_driver_id=driver.driver_id,
        candidate_vehicle_id=vehicle.vehicle_id,
    )


def check_hc5_driver_qualification(trip: Trip, driver: Driver) -> ConstraintViolation | None:
    """HC5: trip.required_driver_qualifications subset-of driver.qualifications."""
    missing = trip.required_driver_qualifications - driver.qualifications
    if not missing:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.TRIP_DRIVER_QUALIFICATION_MISMATCH,
        trip_id=trip.trip_id,
        message=(
            f"driver {driver.driver_id!r} is missing required qualifications: "
            f"{sorted(q.name for q in missing)}"
        ),
        candidate_driver_id=driver.driver_id,
    )


# --- Category B: per-assignment (HC6, HC7, HC11, HC12) ---------------------


def check_hc6_pickup_window(trip: Trip, assignment: Assignment) -> ConstraintViolation | None:
    """HC6: assignment.scheduled_pickup_time falls within trip.pickup_window."""
    window = trip.pickup_window
    if window.start <= assignment.scheduled_pickup_time <= window.end:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.OUTSIDE_PICKUP_WINDOW,
        trip_id=trip.trip_id,
        message=(
            f"scheduled_pickup_time ({assignment.scheduled_pickup_time.isoformat()}) falls "
            f"outside trip.pickup_window ({window.start.isoformat()} - {window.end.isoformat()})"
        ),
        candidate_driver_id=assignment.driver_id,
        candidate_vehicle_id=assignment.vehicle_id,
    )


def check_hc7_dropoff_window(trip: Trip, assignment: Assignment) -> ConstraintViolation | None:
    """HC7: if trip.dropoff_window is set, assignment.scheduled_dropoff_time falls within it."""
    if trip.dropoff_window is None:
        return None
    window = trip.dropoff_window
    if window.start <= assignment.scheduled_dropoff_time <= window.end:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.OUTSIDE_DROPOFF_WINDOW,
        trip_id=trip.trip_id,
        message=(
            f"scheduled_dropoff_time ({assignment.scheduled_dropoff_time.isoformat()}) falls "
            f"outside trip.dropoff_window ({window.start.isoformat()} - {window.end.isoformat()})"
        ),
        candidate_driver_id=assignment.driver_id,
        candidate_vehicle_id=assignment.vehicle_id,
    )


def check_hc11_resource_usable_window(
    trip: Trip, assignment: Assignment, driver: Driver, vehicle: Vehicle
) -> ConstraintViolation | None:
    """HC11: pickup and dropoff instants fall within both driver.shift and
    vehicle.availability_window.

    HC8/HC9/HC10 remain separately responsible for start-of-day, inter-trip,
    and end-of-day travel *reachability* — this only checks the instants
    themselves are inside the usable window.
    """
    for instant in (assignment.scheduled_pickup_time, assignment.scheduled_dropoff_time):
        for window in (driver.shift, vehicle.availability_window):
            if not (window.start <= instant <= window.end):
                return ConstraintViolation(
                    constraint_type=ConstraintType.OUTSIDE_RESOURCE_WINDOW,
                    trip_id=trip.trip_id,
                    message=(
                        f"instant ({instant.isoformat()}) falls outside usable window "
                        f"({window.start.isoformat()} - {window.end.isoformat()})"
                    ),
                    candidate_driver_id=driver.driver_id,
                    candidate_vehicle_id=vehicle.vehicle_id,
                )
    return None


def check_hc12_travel_duration_consistency(
    trip: Trip, assignment: Assignment, travel_time_provider: TravelTimeProvider
) -> ConstraintViolation | None:
    """HC12: scheduled_dropoff_time == scheduled_pickup_time +
    (trip.dwell_time_minutes ?? 0) * 60 + travel_estimate(pickup, dropoff).duration_seconds,
    within HC12_TOLERANCE_SECONDS.

    Catches TravelTimeUnavailableError internally and translates it into a
    ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE violation.
    """
    estimate = resolve_travel_estimate(
        trip.pickup_location,
        trip.dropoff_location,
        travel_time_provider,
        trip_id=trip.trip_id,
        candidate_driver_id=assignment.driver_id,
        candidate_vehicle_id=assignment.vehicle_id,
    )
    if isinstance(estimate, ConstraintViolation):
        return estimate

    dwell_seconds = (trip.dwell_time_minutes or 0) * 60
    expected_dropoff = assignment.scheduled_pickup_time + timedelta(
        seconds=dwell_seconds + estimate.duration_seconds
    )
    drift_seconds = abs((assignment.scheduled_dropoff_time - expected_dropoff).total_seconds())
    if drift_seconds <= HC12_TOLERANCE_SECONDS:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.TRAVEL_DURATION_MISMATCH,
        trip_id=trip.trip_id,
        message=(
            f"scheduled_dropoff_time ({assignment.scheduled_dropoff_time.isoformat()}) drifts "
            f"{drift_seconds:.0f}s from the expected dropoff ({expected_dropoff.isoformat()}), "
            f"beyond HC12_TOLERANCE_SECONDS ({HC12_TOLERANCE_SECONDS})"
        ),
        candidate_driver_id=assignment.driver_id,
        candidate_vehicle_id=assignment.vehicle_id,
    )


# --- Category C: sequence-level (HC8, HC9, HC10) ----------------------------


def check_hc8_start_of_day_reachability(
    pairing: DriverVehiclePairing,
    trip: Trip,
    assignment: Assignment,
    driver: Driver,
    vehicle: Vehicle,
    travel_time_provider: TravelTimeProvider,
) -> ConstraintViolation | None:
    """HC8: for a pairing's first assigned Trip, departure from
    pairing.start_location must not need to precede
    max(driver.shift.start, vehicle.availability_window.start).

    Catches TravelTimeUnavailableError internally and translates it into a
    ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE violation.
    """
    estimate = resolve_travel_estimate(
        pairing.start_location,
        trip.pickup_location,
        travel_time_provider,
        trip_id=trip.trip_id,
        candidate_driver_id=driver.driver_id,
        candidate_vehicle_id=vehicle.vehicle_id,
    )
    if isinstance(estimate, ConstraintViolation):
        return estimate

    required_departure = assignment.scheduled_pickup_time - timedelta(
        seconds=estimate.duration_seconds
    )
    window_start = max(driver.shift.start, vehicle.availability_window.start)
    if required_departure >= window_start:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.START_OF_DAY_UNREACHABLE,
        trip_id=trip.trip_id,
        message=(
            f"required departure from pairing.start_location ({required_departure.isoformat()}) "
            f"precedes the usable window start ({window_start.isoformat()})"
        ),
        candidate_driver_id=driver.driver_id,
        candidate_vehicle_id=vehicle.vehicle_id,
    )


def check_hc9_inter_trip_reachability(
    prior_trip: Trip,
    prior_assignment: Assignment,
    next_trip: Trip,
    next_assignment: Assignment,
    travel_time_provider: TravelTimeProvider,
) -> ConstraintViolation | None:
    """HC9: for consecutive assigned Trips A then B on the same pairing,
    B.scheduled_pickup_time >= A.scheduled_dropoff_time +
    travel_estimate(A.dropoff, B.pickup).duration_seconds.

    Pairwise by design — iterating consecutive pairs across a pairing's full
    day of assignments is the future optimizer's job, not this function's.
    Violation is reported against next_trip (the side whose pickup is at
    risk). Catches TravelTimeUnavailableError internally and translates it
    into a ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE violation.
    """
    estimate = resolve_travel_estimate(
        prior_trip.dropoff_location,
        next_trip.pickup_location,
        travel_time_provider,
        trip_id=next_trip.trip_id,
        candidate_driver_id=next_assignment.driver_id,
        candidate_vehicle_id=next_assignment.vehicle_id,
    )
    if isinstance(estimate, ConstraintViolation):
        return estimate

    required_pickup = prior_assignment.scheduled_dropoff_time + timedelta(
        seconds=estimate.duration_seconds
    )
    if next_assignment.scheduled_pickup_time >= required_pickup:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.INTER_TRIP_UNREACHABLE,
        trip_id=next_trip.trip_id,
        message=(
            f"next_assignment.scheduled_pickup_time "
            f"({next_assignment.scheduled_pickup_time.isoformat()}) precedes the required "
            f"pickup time after travel from the prior trip's dropoff "
            f"({required_pickup.isoformat()})"
        ),
        candidate_driver_id=next_assignment.driver_id,
        candidate_vehicle_id=next_assignment.vehicle_id,
    )


def check_hc10_end_of_day_reachability(
    pairing: DriverVehiclePairing,
    trip: Trip,
    assignment: Assignment,
    driver: Driver,
    vehicle: Vehicle,
    travel_time_provider: TravelTimeProvider,
) -> ConstraintViolation | None:
    """HC10: only when pairing.end_location is set — for the last assigned
    Trip, return to end_location must complete at/before
    min(driver.shift.end, vehicle.availability_window.end).

    Catches TravelTimeUnavailableError internally and translates it into a
    ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE violation.
    """
    if pairing.end_location is None:
        return None

    estimate = resolve_travel_estimate(
        trip.dropoff_location,
        pairing.end_location,
        travel_time_provider,
        trip_id=trip.trip_id,
        candidate_driver_id=driver.driver_id,
        candidate_vehicle_id=vehicle.vehicle_id,
    )
    if isinstance(estimate, ConstraintViolation):
        return estimate

    required_return = assignment.scheduled_dropoff_time + timedelta(
        seconds=estimate.duration_seconds
    )
    window_end = min(driver.shift.end, vehicle.availability_window.end)
    if required_return <= window_end:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.END_OF_DAY_UNREACHABLE,
        trip_id=trip.trip_id,
        message=(
            f"required return to pairing.end_location ({required_return.isoformat()}) exceeds "
            f"the usable window end ({window_end.isoformat()})"
        ),
        candidate_driver_id=driver.driver_id,
        candidate_vehicle_id=vehicle.vehicle_id,
    )


# --- Category D: per-Trip feasibility (HC13, relocated) --------------------


def check_trip_max_ride_time_feasibility(
    trip: Trip, travel_time_provider: TravelTimeProvider
) -> ConstraintViolation | None:
    """HC13 (relocated): if trip.max_ride_minutes is set, the Trip's fixed
    required duration — travel_estimate(pickup, dropoff).duration_seconds +
    (trip.dwell_time_minutes ?? 0) * 60 — must be <= max_ride_minutes minus
    HC12_TOLERANCE_SECONDS.

    Evaluated once per Trip, not once per candidate assignment (see this
    module's docstring, Category D). Catches TravelTimeUnavailableError
    internally and translates it into a ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    violation.
    """
    if trip.max_ride_minutes is None:
        return None

    estimate = resolve_travel_estimate(
        trip.pickup_location,
        trip.dropoff_location,
        travel_time_provider,
        trip_id=trip.trip_id,
        candidate_driver_id=None,
        candidate_vehicle_id=None,
    )
    if isinstance(estimate, ConstraintViolation):
        return estimate

    dwell_seconds = (trip.dwell_time_minutes or 0) * 60
    nominal_duration_seconds = estimate.duration_seconds + dwell_seconds
    # Subtract HC12_TOLERANCE_SECONDS: HC12 permits the actual scheduled
    # dropoff to drift up to that many seconds later than this nominal
    # duration and still be a legal assignment. Without this margin, a trip
    # could pass this precheck yet have its real, HC12-legal assignment
    # exceed max_ride_minutes by up to HC12_TOLERANCE_SECONDS with nothing
    # else catching it — this constraint exists specifically to protect
    # riders from excessive ride time, so the precheck must be sound against
    # every assignment HC12 would actually allow, not just the nominal one.
    max_duration_seconds = trip.max_ride_minutes * 60 - HC12_TOLERANCE_SECONDS
    if nominal_duration_seconds <= max_duration_seconds:
        return None
    return ConstraintViolation(
        constraint_type=ConstraintType.MAX_RIDE_TIME_EXCEEDED,
        trip_id=trip.trip_id,
        message=(
            f"nominal ride duration ({nominal_duration_seconds}s) exceeds the allowed budget "
            f"of {max_duration_seconds}s (max_ride_minutes*60 = {trip.max_ride_minutes * 60}s "
            f"minus HC12_TOLERANCE_SECONDS = {HC12_TOLERANCE_SECONDS}s)"
        ),
    )


# --- Single-pairing sequence evaluator --------------------------------------


class ScheduledTrip(NamedTuple):
    """A Trip paired with its candidate Assignment within one pairing's
    ordered sequence, for evaluate_pairing_sequence."""

    trip: Trip
    assignment: Assignment


@dataclass(frozen=True)
class SequenceOrderError:
    """Non-raising signal that a sequence passed to evaluate_pairing_sequence
    was not in valid chronological order.

    Mirrors the TravelEstimate | ConstraintViolation union resolve_travel_estimate
    already returns — this module never raises for a non-capability problem,
    only TravelTimeUnavailableError propagates internally (see this module's
    docstring), so an out-of-order sequence gets a structured, inspectable
    result instead of an exception.
    """

    message: str


def evaluate_pairing_sequence(
    pairing: DriverVehiclePairing,
    driver: Driver,
    vehicle: Vehicle,
    sequence: list[ScheduledTrip],
    compatibility: VehicleTypeCompatibility,
    travel_time_provider: TravelTimeProvider,
) -> list[ConstraintViolation] | SequenceOrderError:
    """Evaluate HC1-HC12 (excluding HC13 — a per-Trip precheck evaluated
    before candidate generation, not per-assignment; see check_trip_max_ride_time_feasibility's
    own docstring) for one driver-vehicle pairing's ordered candidate sequence
    of Trips for the day.

    `sequence` must be non-decreasing by scheduled_pickup_time (equal pickup
    times are allowed through this check — HC9 is what determines whether an
    equal-or-tight sequence is actually feasible, not this ordering
    precondition). Returns SequenceOrderError if any entry's pickup time is
    strictly before the previous entry's.

    Does not decide which Trips get assigned to this pairing or in what
    order — sequence is caller-provided (the future optimizer's job). An
    empty sequence returns no violations (an unused pairing is valid V1
    output — no utilization requirement).

    Collects every violation from every check across the whole sequence —
    never short-circuits on the first failure — so a caller sees the
    complete picture for one candidate sequence in a single pass.
    """
    for current, following in itertools.pairwise(sequence):
        if following.assignment.scheduled_pickup_time < current.assignment.scheduled_pickup_time:
            return SequenceOrderError(
                "sequence is not chronologically ordered: entry "
                f"(trip {following.trip.trip_id!r}, pickup "
                f"{following.assignment.scheduled_pickup_time.isoformat()}) precedes "
                f"(trip {current.trip.trip_id!r}, pickup "
                f"{current.assignment.scheduled_pickup_time.isoformat()})"
            )

    violations: list[ConstraintViolation] = []

    for trip, assignment in sequence:
        for violation in (
            check_hc1_seat_capacity(trip, vehicle),
            check_hc2_wheelchair_capacity(trip, vehicle),
            check_hc3_vehicle_type_compatibility(trip, vehicle, compatibility),
            check_hc4_driver_vehicle_eligibility(trip, driver, vehicle),
            check_hc5_driver_qualification(trip, driver),
            check_hc6_pickup_window(trip, assignment),
            check_hc7_dropoff_window(trip, assignment),
            check_hc11_resource_usable_window(trip, assignment, driver, vehicle),
            check_hc12_travel_duration_consistency(trip, assignment, travel_time_provider),
        ):
            if violation is not None:
                violations.append(violation)

    if sequence:
        first = sequence[0]
        hc8_violation = check_hc8_start_of_day_reachability(
            pairing, first.trip, first.assignment, driver, vehicle, travel_time_provider
        )
        if hc8_violation is not None:
            violations.append(hc8_violation)

        last = sequence[-1]
        hc10_violation = check_hc10_end_of_day_reachability(
            pairing, last.trip, last.assignment, driver, vehicle, travel_time_provider
        )
        if hc10_violation is not None:
            violations.append(hc10_violation)

    for prior, following in itertools.pairwise(sequence):
        hc9_violation = check_hc9_inter_trip_reachability(
            prior.trip, prior.assignment, following.trip, following.assignment, travel_time_provider
        )
        if hc9_violation is not None:
            violations.append(hc9_violation)

    return violations
