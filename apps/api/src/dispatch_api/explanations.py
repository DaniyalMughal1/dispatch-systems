"""Deterministic scheduling explanation facts (docs/specs/explanations.md).

Strictly downstream of dispatch_api.optimizer.schedule(): explain_result() consumes an
already-produced SchedulingResult and never influences it — it never changes optimizer inputs,
objectives, feasibility, or results. No LLM is involved anywhere in this module. Every fact is
derived either from applicability logic over data the deterministic core already produced, from a
fresh call to the same HC1-5 check functions constraints.py already exposes, or from a second,
unmodified call to schedule() itself (never a duplicated re-implementation of any HC formula).
"""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from enum import Enum

from dispatch_api.constraints import (
    check_hc1_seat_capacity,
    check_hc2_wheelchair_capacity,
    check_hc3_vehicle_type_compatibility,
    check_hc4_driver_vehicle_eligibility,
    check_hc5_driver_qualification,
)
from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    Driver,
    DriverId,
    DriverVehiclePairing,
    SchedulingRequest,
    SchedulingResult,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
)
from dispatch_api.optimizer import schedule
from dispatch_api.travel import TravelTimeProvider


class ScheduledFactCode(Enum):
    """Positive, satisfied-form facts for a scheduled trip. See docs/specs/explanations.md
    section 3 for the exact HC1-HC13 mapping and section 4 for the SO1/SO2 facts."""

    SEAT_CAPACITY_SATISFIED = "seat_capacity_satisfied"  # HC1
    WHEELCHAIR_CAPACITY_SATISFIED = "wheelchair_capacity_satisfied"  # HC2
    VEHICLE_TYPE_COMPATIBLE = "vehicle_type_compatible"  # HC3
    DRIVER_VEHICLE_QUALIFIED = "driver_vehicle_qualified"  # HC4
    TRIP_DRIVER_QUALIFIED = "trip_driver_qualified"  # HC5
    PICKUP_WINDOW_SATISFIED = "pickup_window_satisfied"  # HC6
    DROPOFF_WINDOW_SATISFIED = "dropoff_window_satisfied"  # HC7, conditional
    START_OF_DAY_REACHABLE = "start_of_day_reachable"  # HC8, conditional
    INTER_TRIP_REACHABLE = "inter_trip_reachable"  # HC9, conditional
    END_OF_DAY_REACHABLE = "end_of_day_reachable"  # HC10, conditional
    RESOURCE_WINDOW_SATISFIED = "resource_window_satisfied"  # HC11
    TRAVEL_DURATION_CONSISTENT = "travel_duration_consistent"  # HC12
    MAX_RIDE_TIME_SATISFIED = "max_ride_time_satisfied"  # HC13, conditional
    ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE = "assignment_in_max_coverage_schedule"  # SO1
    APPOINTMENT_LATENESS = "appointment_lateness"  # SO2, conditional


class UnscheduledReasonCode(Enum):
    """Reasons a trip was not scheduled. See docs/specs/explanations.md section 5 for the
    NO_FEASIBLE_PAIRING vs GLOBAL_SCHEDULING_CONTENTION distinction."""

    INSUFFICIENT_SEAT_CAPACITY = "insufficient_seat_capacity"  # HC1
    INSUFFICIENT_WHEELCHAIR_CAPACITY = "insufficient_wheelchair_capacity"  # HC2
    NO_COMPATIBLE_VEHICLE = "no_compatible_vehicle"  # HC3
    NO_QUALIFIED_DRIVER_FOR_VEHICLE = "no_qualified_driver_for_vehicle"  # HC4
    TRIP_QUALIFICATION_UNMET = "trip_qualification_unmet"  # HC5
    MAX_RIDE_TIME_INFEASIBLE = "max_ride_time_infeasible"  # HC13
    TRAVEL_ESTIMATE_UNAVAILABLE = "travel_estimate_unavailable"
    NO_FEASIBLE_PAIRING = "no_feasible_pairing"  # confirmed infeasible even alone
    GLOBAL_SCHEDULING_CONTENTION = "global_scheduling_contention"  # confirmed feasible alone


@dataclass(frozen=True)
class ScheduledTripFact:
    code: ScheduledFactCode
    trip_id: TripId
    candidate_driver_id: DriverId | None
    candidate_vehicle_id: VehicleId | None
    lateness_seconds: int | None = None


@dataclass(frozen=True)
class UnscheduledTripReason:
    code: UnscheduledReasonCode
    trip_id: TripId
    candidate_driver_id: DriverId | None
    candidate_vehicle_id: VehicleId | None
    source_violation: ConstraintViolation | None


@dataclass(frozen=True)
class AssignmentExplanation:
    trip_id: TripId
    facts: list[ScheduledTripFact]


@dataclass(frozen=True)
class ExceptionExplanation:
    trip_id: TripId
    reasons: list[UnscheduledTripReason]


@dataclass(frozen=True)
class SchedulingExplanation:
    operating_day: date
    assignment_explanations: list[AssignmentExplanation]
    exception_explanations: list[ExceptionExplanation]


class ExplanationInternalError(Exception):
    """Raised when a SchedulingException carries a ConstraintType this module does not know how
    to explain — a modeling-assumption bug (optimizer.py started emitting a violation type this
    module was never updated for), never a legitimate explanation gap. Mirrors
    dispatch_api.optimizer.OptimizerInternalError's fail-loud convention."""


_STATIC_CHECK_TO_REASON: dict[ConstraintType, UnscheduledReasonCode] = {
    ConstraintType.SEAT_CAPACITY_EXCEEDED: UnscheduledReasonCode.INSUFFICIENT_SEAT_CAPACITY,
    ConstraintType.WHEELCHAIR_CAPACITY_EXCEEDED: (
        UnscheduledReasonCode.INSUFFICIENT_WHEELCHAIR_CAPACITY
    ),
    ConstraintType.VEHICLE_TYPE_INCOMPATIBLE: UnscheduledReasonCode.NO_COMPATIBLE_VEHICLE,
    ConstraintType.DRIVER_VEHICLE_QUALIFICATION_MISMATCH: (
        UnscheduledReasonCode.NO_QUALIFIED_DRIVER_FOR_VEHICLE
    ),
    ConstraintType.TRIP_DRIVER_QUALIFICATION_MISMATCH: (
        UnscheduledReasonCode.TRIP_QUALIFICATION_UNMET
    ),
}

_DIRECT_PASSTHROUGH: dict[ConstraintType, UnscheduledReasonCode] = {
    ConstraintType.MAX_RIDE_TIME_EXCEEDED: UnscheduledReasonCode.MAX_RIDE_TIME_INFEASIBLE,
    ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE: UnscheduledReasonCode.TRAVEL_ESTIMATE_UNAVAILABLE,
}


def explain_result(
    request: SchedulingRequest,
    result: SchedulingResult,
    travel_time_provider: TravelTimeProvider,
) -> SchedulingExplanation:
    """Derive typed explanation facts for every assignment and exception in `result`.

    `request` must be the same (or an equivalent) SchedulingRequest passed to the schedule() call
    that produced `result` -- this function re-derives context (pairings, drivers, vehicles) from
    it but never re-validates or re-decides anything schedule() already decided.
    """
    trip_by_id = {trip.trip_id: trip for trip in request.trips}
    driver_by_id = {driver.driver_id: driver for driver in request.drivers}
    vehicle_by_id = {vehicle.vehicle_id: vehicle for vehicle in request.vehicles}

    return SchedulingExplanation(
        operating_day=result.operating_day,
        assignment_explanations=_explain_assignments(request, result, trip_by_id),
        exception_explanations=_explain_exceptions(
            request, result, trip_by_id, driver_by_id, vehicle_by_id, travel_time_provider
        ),
    )


def _explain_assignments(
    request: SchedulingRequest,
    result: SchedulingResult,
    trip_by_id: dict[TripId, Trip],
) -> list[AssignmentExplanation]:
    pairing_by_vehicle_id = {pairing.vehicle_id: pairing for pairing in request.pairings}

    by_vehicle: dict[VehicleId, list[Assignment]] = defaultdict(list)
    for assignment in result.assignments:
        by_vehicle[assignment.vehicle_id].append(assignment)

    position: dict[TripId, tuple[bool, bool]] = {}
    for assignments in by_vehicle.values():
        ordered = sorted(
            assignments,
            key=lambda a: (a.scheduled_pickup_time, a.scheduled_dropoff_time, str(a.trip_id)),
        )
        last_index = len(ordered) - 1
        for index, assignment in enumerate(ordered):
            position[assignment.trip_id] = (index == 0, index == last_index)

    explanations: list[AssignmentExplanation] = []
    for assignment in result.assignments:
        trip = trip_by_id[assignment.trip_id]
        pairing = pairing_by_vehicle_id[assignment.vehicle_id]
        is_first, is_last = position[assignment.trip_id]
        explanations.append(
            AssignmentExplanation(
                trip_id=trip.trip_id,
                facts=_scheduled_facts_for(trip, assignment, pairing, is_first, is_last),
            )
        )
    return explanations


def _scheduled_facts_for(
    trip: Trip,
    assignment: Assignment,
    pairing: DriverVehiclePairing,
    is_first: bool,
    is_last: bool,
) -> list[ScheduledTripFact]:
    def fact(code: ScheduledFactCode, *, lateness_seconds: int | None = None) -> ScheduledTripFact:
        return ScheduledTripFact(
            code=code,
            trip_id=trip.trip_id,
            candidate_driver_id=assignment.driver_id,
            candidate_vehicle_id=assignment.vehicle_id,
            lateness_seconds=lateness_seconds,
        )

    facts = [
        fact(ScheduledFactCode.SEAT_CAPACITY_SATISFIED),
        fact(ScheduledFactCode.WHEELCHAIR_CAPACITY_SATISFIED),
        fact(ScheduledFactCode.VEHICLE_TYPE_COMPATIBLE),
        fact(ScheduledFactCode.DRIVER_VEHICLE_QUALIFIED),
        fact(ScheduledFactCode.TRIP_DRIVER_QUALIFIED),
        fact(ScheduledFactCode.PICKUP_WINDOW_SATISFIED),
    ]
    if trip.dropoff_window is not None:
        facts.append(fact(ScheduledFactCode.DROPOFF_WINDOW_SATISFIED))
    if is_first:
        facts.append(fact(ScheduledFactCode.START_OF_DAY_REACHABLE))
    else:
        facts.append(fact(ScheduledFactCode.INTER_TRIP_REACHABLE))
    if pairing.end_location is not None and is_last:
        facts.append(fact(ScheduledFactCode.END_OF_DAY_REACHABLE))
    facts.append(fact(ScheduledFactCode.RESOURCE_WINDOW_SATISFIED))
    facts.append(fact(ScheduledFactCode.TRAVEL_DURATION_CONSISTENT))
    if trip.max_ride_minutes is not None:
        facts.append(fact(ScheduledFactCode.MAX_RIDE_TIME_SATISFIED))

    facts.append(fact(ScheduledFactCode.ASSIGNMENT_IN_MAX_COVERAGE_SCHEDULE))

    if trip.appointment_time is not None:
        lateness_seconds = max(
            0, int((assignment.scheduled_dropoff_time - trip.appointment_time).total_seconds())
        )
        facts.append(
            fact(ScheduledFactCode.APPOINTMENT_LATENESS, lateness_seconds=lateness_seconds)
        )

    return facts


def _explain_exceptions(
    request: SchedulingRequest,
    result: SchedulingResult,
    trip_by_id: dict[TripId, Trip],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    travel_time_provider: TravelTimeProvider,
) -> list[ExceptionExplanation]:
    explanations: list[ExceptionExplanation] = []
    for exception in result.exceptions:
        trip = trip_by_id[exception.trip_id]
        reasons: list[UnscheduledTripReason] = []
        for violation in exception.violated_constraints:
            if violation.constraint_type == ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING:
                breakdown = _static_breakdown(trip, request, driver_by_id, vehicle_by_id)
                if not breakdown:
                    # The request has no pairings at all (IV7 quantifies over drivers, so an
                    # empty fleet is valid input): there is nothing to break down per pairing,
                    # yet the trip must still carry a structured reason. It is confirmed
                    # infeasible alone -- there is no pairing for the single-trip re-solve to
                    # find either.
                    breakdown = [
                        UnscheduledTripReason(
                            code=UnscheduledReasonCode.NO_FEASIBLE_PAIRING,
                            trip_id=trip.trip_id,
                            candidate_driver_id=None,
                            candidate_vehicle_id=None,
                            source_violation=violation,
                        )
                    ]
                reasons.extend(breakdown)
            elif violation.constraint_type == ConstraintType.RESOURCE_CONTENTION:
                reasons.append(_resolve_contention_reason(trip, request, travel_time_provider))
            elif violation.constraint_type in _DIRECT_PASSTHROUGH:
                reasons.append(
                    UnscheduledTripReason(
                        code=_DIRECT_PASSTHROUGH[violation.constraint_type],
                        trip_id=trip.trip_id,
                        candidate_driver_id=violation.candidate_driver_id,
                        candidate_vehicle_id=violation.candidate_vehicle_id,
                        source_violation=violation,
                    )
                )
            else:
                raise ExplanationInternalError(
                    f"trip {trip.trip_id!r} has a {violation.constraint_type.name} violation "
                    "that this module does not know how to explain -- optimizer.py should never "
                    "emit this ConstraintType into a SchedulingException"
                )
        explanations.append(ExceptionExplanation(trip_id=trip.trip_id, reasons=reasons))
    return explanations


def _static_breakdown(
    trip: Trip,
    request: SchedulingRequest,
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
) -> list[UnscheduledTripReason]:
    """Re-derive the structured per-(pairing, HC) breakdown behind a NO_STATICALLY_ELIGIBLE_PAIRING
    violation by calling the real HC1-5 check functions again -- never a re-parse of the existing
    joined message string. Collects every failure, never short-circuits on the first, mirroring
    evaluate_pairing_sequence's own convention."""
    reasons: list[UnscheduledTripReason] = []
    for pairing in request.pairings:
        driver = driver_by_id[pairing.driver_id]
        vehicle = vehicle_by_id[pairing.vehicle_id]
        for violation in (
            check_hc1_seat_capacity(trip, vehicle),
            check_hc2_wheelchair_capacity(trip, vehicle),
            check_hc3_vehicle_type_compatibility(trip, vehicle, request.vehicle_type_compatibility),
            check_hc4_driver_vehicle_eligibility(trip, driver, vehicle),
            check_hc5_driver_qualification(trip, driver),
        ):
            if violation is not None:
                reasons.append(
                    UnscheduledTripReason(
                        code=_STATIC_CHECK_TO_REASON[violation.constraint_type],
                        trip_id=trip.trip_id,
                        candidate_driver_id=violation.candidate_driver_id,
                        candidate_vehicle_id=violation.candidate_vehicle_id,
                        source_violation=violation,
                    )
                )
    return reasons


def _resolve_contention_reason(
    trip: Trip,
    request: SchedulingRequest,
    travel_time_provider: TravelTimeProvider,
) -> UnscheduledTripReason:
    """Confirm NO_FEASIBLE_PAIRING vs GLOBAL_SCHEDULING_CONTENTION by calling the existing,
    unmodified optimizer.schedule() again on a reduced single-trip request -- the same pairings,
    drivers, vehicles, and compatibility, but only this one trip. This is downstream of and
    independent from the real solve: it never changes optimizer inputs, objectives, feasibility,
    or the real result already produced. Sound (not a heuristic) because it reuses the exact
    CP-SAT model and HC transcription over the trip's whole legal pickup window, rather than
    sampling one candidate instant -- see docs/specs/explanations.md section 5."""
    mini_request = replace(request, trips=[trip])
    mini_result = schedule(mini_request, travel_time_provider)
    code = (
        UnscheduledReasonCode.GLOBAL_SCHEDULING_CONTENTION
        if mini_result.assignments
        else UnscheduledReasonCode.NO_FEASIBLE_PAIRING
    )
    return UnscheduledTripReason(
        code=code,
        trip_id=trip.trip_id,
        candidate_driver_id=None,
        candidate_vehicle_id=None,
        source_violation=None,
    )
