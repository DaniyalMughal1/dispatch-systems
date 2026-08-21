"""Hard-constraint check interfaces (HC1-HC13) for the V1 scheduling problem.

Transcribed from the approved spec (GitHub issue #1). This slice defines
SIGNATURES ONLY — every check_hc... function below raises NotImplementedError.
Real logic lands in the next Phase 3C slice (see docs/ARCHITECTURE.md's
Phase 3C decision log entry for what was decided and why while designing
this).

Optimizer module boundary: this module is pure, OR-Tools-independent Python —
it must never import ortools or reference solver-specific types. The future
dispatch_api.optimizer package (not created yet) is the ONLY intended caller
of these functions. It is responsible for:
  - generating candidate Assignments to check
  - calling the relevant check_hc<N>_... functions per candidate
  - ordering pairing sequences and calling HC8/HC9/HC10 across consecutive
    trips on the same DriverVehiclePairing
  - aggregating returned ConstraintViolations into SchedulingException objects

This module does none of that itself — no schedule generation, no solver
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

from dispatch_api.models import (
    Assignment,
    ConstraintViolation,
    Driver,
    DriverVehiclePairing,
    Trip,
    Vehicle,
    VehicleTypeCompatibility,
)
from dispatch_api.travel import TravelTimeProvider

HC12_TOLERANCE_SECONDS = 60
"""Rounding tolerance for HC12's travel-duration-consistency check.

Absorbs routing-estimate/arithmetic rounding without hiding real
inconsistencies. A module constant, not a runtime parameter — V1 has no
per-operator config surface yet (see docs/ARCHITECTURE.md's Phase 3C
decision log entry).
"""


# --- Category A: static (HC1-5) --------------------------------------------


def check_hc1_seat_capacity(trip: Trip, vehicle: Vehicle) -> ConstraintViolation | None:
    """HC1: trip.passenger_count <= vehicle.seat_capacity."""
    raise NotImplementedError("HC1 logic lands in the next Phase 3C slice")


def check_hc2_wheelchair_capacity(trip: Trip, vehicle: Vehicle) -> ConstraintViolation | None:
    """HC2: trip.wheelchair_passenger_count <= vehicle.wheelchair_capacity."""
    raise NotImplementedError("HC2 logic lands in the next Phase 3C slice")


def check_hc3_vehicle_type_compatibility(
    trip: Trip, vehicle: Vehicle, compatibility: VehicleTypeCompatibility
) -> ConstraintViolation | None:
    """HC3: trip.required_vehicle_type in compatibility[vehicle.vehicle_type].

    A missing compatibility entry entirely is an IV8 input-validation
    failure, not an HC3 case — this function assumes IV8 already passed.
    """
    raise NotImplementedError("HC3 logic lands in the next Phase 3C slice")


def check_hc4_driver_vehicle_eligibility(
    trip: Trip, driver: Driver, vehicle: Vehicle
) -> ConstraintViolation | None:
    """HC4: vehicle.vehicle_type in driver.qualified_vehicle_types.

    trip is required for ConstraintViolation.trip_id context even though the
    comparison itself doesn't reference any Trip field.
    """
    raise NotImplementedError("HC4 logic lands in the next Phase 3C slice")


def check_hc5_driver_qualification(trip: Trip, driver: Driver) -> ConstraintViolation | None:
    """HC5: trip.required_driver_qualifications subset-of driver.qualifications."""
    raise NotImplementedError("HC5 logic lands in the next Phase 3C slice")


# --- Category B: per-assignment (HC6, HC7, HC11, HC12) ---------------------


def check_hc6_pickup_window(trip: Trip, assignment: Assignment) -> ConstraintViolation | None:
    """HC6: assignment.scheduled_pickup_time falls within trip.pickup_window."""
    raise NotImplementedError("HC6 logic lands in the next Phase 3C slice")


def check_hc7_dropoff_window(trip: Trip, assignment: Assignment) -> ConstraintViolation | None:
    """HC7: if trip.dropoff_window is set, assignment.scheduled_dropoff_time falls within it."""
    raise NotImplementedError("HC7 logic lands in the next Phase 3C slice")


def check_hc11_resource_usable_window(
    trip: Trip, assignment: Assignment, driver: Driver, vehicle: Vehicle
) -> ConstraintViolation | None:
    """HC11: pickup and dropoff instants fall within both driver.shift and
    vehicle.availability_window.

    HC8/HC9/HC10 remain separately responsible for start-of-day, inter-trip,
    and end-of-day travel *reachability* — this only checks the instants
    themselves are inside the usable window.
    """
    raise NotImplementedError("HC11 logic lands in the next Phase 3C slice")


def check_hc12_travel_duration_consistency(
    trip: Trip, assignment: Assignment, travel_time_provider: TravelTimeProvider
) -> ConstraintViolation | None:
    """HC12: scheduled_dropoff_time == scheduled_pickup_time +
    (trip.dwell_time_minutes ?? 0) * 60 + travel_estimate(pickup, dropoff).duration_seconds,
    within HC12_TOLERANCE_SECONDS.

    Catches TravelTimeUnavailableError internally and translates it into a
    ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE violation.
    """
    raise NotImplementedError("HC12 logic lands in the next Phase 3C slice")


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
    raise NotImplementedError("HC8 logic lands in the next Phase 3C slice")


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
    day of assignments is the future optimizer's responsibility, not this
    function's. Violation is reported against next_trip (the side whose
    pickup is at risk). Catches TravelTimeUnavailableError internally and
    translates it into a ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE violation.
    """
    raise NotImplementedError("HC9 logic lands in the next Phase 3C slice")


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
    raise NotImplementedError("HC10 logic lands in the next Phase 3C slice")


# --- Category D: per-Trip feasibility (HC13, relocated) --------------------


def check_trip_max_ride_time_feasibility(
    trip: Trip, travel_time_provider: TravelTimeProvider
) -> ConstraintViolation | None:
    """HC13 (relocated): if trip.max_ride_minutes is set, the Trip's fixed
    required duration — travel_estimate(pickup, dropoff).duration_seconds +
    (trip.dwell_time_minutes ?? 0) * 60 — must be <= max_ride_minutes.

    Evaluated once per Trip, not once per candidate assignment (see this
    module's docstring, Category D). Catches TravelTimeUnavailableError
    internally and translates it into a ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE
    violation.
    """
    raise NotImplementedError("HC13 logic lands in the next Phase 3C slice")
