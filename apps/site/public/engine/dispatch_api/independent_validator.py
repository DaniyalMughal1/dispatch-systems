"""Independent post-solve schedule validator (docs/specs/independent-validator.md).

A second, independently-orchestrated line of defense against dispatch_api.optimizer
transcription/modeling bugs -- never a thin wrapper around it. This module never imports
dispatch_api.optimizer or ortools, and never calls evaluate_pairing_sequence. It reuses the
authoritative HC1-HC13 formula functions from dispatch_api.constraints directly (the single
source of truth for those formulas, per docs/ARCHITECTURE.md's approved target architecture),
but reconstructs routes, groups assignments, orders them, determines
first/previous/next/last relationships, and detects identity/partition/overlap problems
entirely on its own -- never delegating that orchestration to evaluate_pairing_sequence or
optimizer.py's internal bookkeeping. See the spec for the full reuse-boundary rationale
(decision D2) and the accepted residual risk: a latent bug inside a reused check_hc* formula
itself is not independently caught by this module -- only wiring/transcription bugs are.

Assumes `request` has already passed `validate_scheduling_request` (IV1-IV9) -- the same
trust boundary `dispatch_api.optimizer.schedule` already assumes. This module never
re-validates IV1-IV9 and never proves SO1/SO2 optimality (decision D3); it verifies schedule
integrity, feasibility, hard-constraint compliance, and typed result invariants only.

Never mutates `request` or `result`. Deterministic: identical inputs produce an identical
ValidationResult, including violation order -- every internal iteration walks a list
(request.trips / request.pairings / request.drivers / result.assignments /
result.exceptions), never a dict/set, mirroring optimizer.py's own established determinism
convention.
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from itertools import pairwise

from dispatch_api.constraints import (
    check_hc1_seat_capacity,
    check_hc2_wheelchair_capacity,
    check_hc3_vehicle_type_compatibility,
    check_hc4_driver_vehicle_eligibility,
    check_hc5_driver_qualification,
    check_hc6_pickup_window,
    check_hc7_dropoff_window,
    check_hc8_start_of_day_reachability,
    check_hc9_inter_trip_reachability,
    check_hc10_end_of_day_reachability,
    check_hc11_resource_usable_window,
    check_hc12_travel_duration_consistency,
    check_trip_max_ride_time_feasibility,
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
from dispatch_api.travel import TravelTimeProvider


class ValidationViolationCode(Enum):
    """Machine-readable violation vocabulary for the independent validator.

    A new, separate enum -- not an extension of ConstraintType -- mirroring
    docs/specs/explanations.md decision D4's established precedent: this stage's own output
    contract must never change ConstraintType's meaning for optimizer.py's or
    explanations.py's unrelated concerns.
    """

    # HC-mapped: independently re-verified against the real HC1-HC13 formulas (section 3/4
    # of the spec). TRAVEL_ESTIMATE_UNAVAILABLE is shared across every HC that needs a
    # travel estimate (HC8, HC9, HC10, HC12, HC13) since resolve_travel_estimate already
    # translates that failure the same way for all of them.
    HC1_SEAT_CAPACITY_EXCEEDED = "hc1_seat_capacity_exceeded"
    HC2_WHEELCHAIR_CAPACITY_EXCEEDED = "hc2_wheelchair_capacity_exceeded"
    HC3_VEHICLE_TYPE_INCOMPATIBLE = "hc3_vehicle_type_incompatible"
    HC4_DRIVER_VEHICLE_QUALIFICATION_MISMATCH = "hc4_driver_vehicle_qualification_mismatch"
    HC5_TRIP_DRIVER_QUALIFICATION_MISMATCH = "hc5_trip_driver_qualification_mismatch"
    HC6_OUTSIDE_PICKUP_WINDOW = "hc6_outside_pickup_window"
    HC7_OUTSIDE_DROPOFF_WINDOW = "hc7_outside_dropoff_window"
    HC8_START_OF_DAY_UNREACHABLE = "hc8_start_of_day_unreachable"
    HC9_INTER_TRIP_UNREACHABLE = "hc9_inter_trip_unreachable"
    HC10_END_OF_DAY_UNREACHABLE = "hc10_end_of_day_unreachable"
    HC11_OUTSIDE_RESOURCE_WINDOW = "hc11_outside_resource_window"
    HC12_TRAVEL_DURATION_MISMATCH = "hc12_travel_duration_mismatch"
    HC13_MAX_RIDE_TIME_EXCEEDED = "hc13_max_ride_time_exceeded"
    TRAVEL_ESTIMATE_UNAVAILABLE = "travel_estimate_unavailable"

    # Assignment identity/integrity -- no existing helper anywhere covers these; this is the
    # first and only implementation, so there is no formula-drift risk to accept here.
    UNKNOWN_TRIP_ID = "unknown_trip_id"
    UNKNOWN_DRIVER_ID = "unknown_driver_id"
    UNKNOWN_VEHICLE_ID = "unknown_vehicle_id"
    UNKNOWN_PAIRING = "unknown_pairing"
    DUPLICATE_TRIP_ASSIGNMENT = "duplicate_trip_assignment"
    TRIP_SCHEDULED_AND_UNSCHEDULED = "trip_scheduled_and_unscheduled"
    TRIP_MISSING_FROM_RESULT = "trip_missing_from_result"

    # Resource exclusivity and timing sanity -- independently implemented, no shared code
    # with HC9 (which only fires on travel-time infeasibility -- a different failure mode
    # from a literal same-instant double-booking or a self-inconsistent single assignment).
    VEHICLE_DOUBLE_BOOKED = "vehicle_double_booked"
    DRIVER_DOUBLE_BOOKED = "driver_double_booked"
    INVALID_ASSIGNMENT_TIMING = "invalid_assignment_timing"


@dataclass(frozen=True)
class ValidationViolation:
    """One independently-detected defect.

    `code` plus the structured ID/context fields are the source of truth; `message` is
    optional, downstream-convenience prose only -- never parsed for meaning by any caller.
    `source_violation` is populated only when this violation was derived from a real
    ConstraintViolation returned by a constraints.py check function; it is never fabricated
    for an integrity/partition/overlap finding that isn't an HC violation at all.
    """

    code: ValidationViolationCode
    trip_id: TripId | None = None
    driver_id: DriverId | None = None
    vehicle_id: VehicleId | None = None
    pairing_id: VehicleId | None = None
    """The pairing this violation concerns, identified by its vehicle_id. Pairings have no
    separate PairingId type in the domain model; vehicle_id is the established unique key
    into SchedulingRequest.pairings (IV7 guarantees at most one pairing per vehicle_id --
    see optimizer.py's own _filter_static_eligibility docstring for this exact convention).
    Introducing a new PairingId type would be an out-of-scope public model change."""
    source_violation: ConstraintViolation | None = None
    context: Mapping[str, str] = field(default_factory=dict)
    message: str | None = None


@dataclass(frozen=True)
class ValidationResult:
    """valid is always exactly `len(violations) == 0`, enforced structurally in
    __post_init__ so a contradictory ValidationResult(valid=True, violations=(x,)) can never
    be constructed, by this module or by a caller."""

    valid: bool
    violations: tuple[ValidationViolation, ...]

    def __post_init__(self) -> None:
        if self.valid != (len(self.violations) == 0):
            raise ValueError(
                "ValidationResult.valid must equal (len(violations) == 0); got "
                f"valid={self.valid} with {len(self.violations)} violation(s)"
            )


class ScheduleValidationError(Exception):
    """Raised by validate_schedule_or_raise when the schedule fails independent validation.
    Carries every ValidationViolation for programmatic inspection, not just a message."""

    def __init__(self, violations: tuple[ValidationViolation, ...]) -> None:
        self.violations = violations
        summary = "; ".join(
            f"{v.code.value}" + (f" (trip {v.trip_id!r})" if v.trip_id is not None else "")
            for v in violations
        )
        super().__init__(f"schedule failed independent validation: {summary}")


_CONSTRAINT_TYPE_TO_CODE: dict[ConstraintType, ValidationViolationCode] = {
    ConstraintType.SEAT_CAPACITY_EXCEEDED: ValidationViolationCode.HC1_SEAT_CAPACITY_EXCEEDED,
    ConstraintType.WHEELCHAIR_CAPACITY_EXCEEDED: (
        ValidationViolationCode.HC2_WHEELCHAIR_CAPACITY_EXCEEDED
    ),
    ConstraintType.VEHICLE_TYPE_INCOMPATIBLE: ValidationViolationCode.HC3_VEHICLE_TYPE_INCOMPATIBLE,
    ConstraintType.DRIVER_VEHICLE_QUALIFICATION_MISMATCH: (
        ValidationViolationCode.HC4_DRIVER_VEHICLE_QUALIFICATION_MISMATCH
    ),
    ConstraintType.TRIP_DRIVER_QUALIFICATION_MISMATCH: (
        ValidationViolationCode.HC5_TRIP_DRIVER_QUALIFICATION_MISMATCH
    ),
    ConstraintType.OUTSIDE_PICKUP_WINDOW: ValidationViolationCode.HC6_OUTSIDE_PICKUP_WINDOW,
    ConstraintType.OUTSIDE_DROPOFF_WINDOW: ValidationViolationCode.HC7_OUTSIDE_DROPOFF_WINDOW,
    ConstraintType.START_OF_DAY_UNREACHABLE: ValidationViolationCode.HC8_START_OF_DAY_UNREACHABLE,
    ConstraintType.INTER_TRIP_UNREACHABLE: ValidationViolationCode.HC9_INTER_TRIP_UNREACHABLE,
    ConstraintType.END_OF_DAY_UNREACHABLE: ValidationViolationCode.HC10_END_OF_DAY_UNREACHABLE,
    ConstraintType.OUTSIDE_RESOURCE_WINDOW: ValidationViolationCode.HC11_OUTSIDE_RESOURCE_WINDOW,
    ConstraintType.TRAVEL_DURATION_MISMATCH: ValidationViolationCode.HC12_TRAVEL_DURATION_MISMATCH,
    ConstraintType.MAX_RIDE_TIME_EXCEEDED: ValidationViolationCode.HC13_MAX_RIDE_TIME_EXCEEDED,
    ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE: ValidationViolationCode.TRAVEL_ESTIMATE_UNAVAILABLE,
}


def _from_constraint_violation(
    violation: ConstraintViolation,
    *,
    pairing_id: VehicleId | None,
    driver_id: DriverId | None = None,
    vehicle_id: VehicleId | None = None,
) -> ValidationViolation:
    """Wrap a real ConstraintViolation (from a reused check_hc* call) as a
    ValidationViolation, preserving it exactly as `source_violation`. `driver_id`/
    `vehicle_id` overrides are only needed for HC13 (check_trip_max_ride_time_feasibility
    never sets candidate_driver_id/candidate_vehicle_id on its own violation, by design --
    see its docstring); every other check already sets the right candidate IDs itself."""
    return ValidationViolation(
        code=_CONSTRAINT_TYPE_TO_CODE[violation.constraint_type],
        trip_id=violation.trip_id,
        driver_id=driver_id if driver_id is not None else violation.candidate_driver_id,
        vehicle_id=vehicle_id if vehicle_id is not None else violation.candidate_vehicle_id,
        pairing_id=pairing_id,
        source_violation=violation,
        message=violation.message,
    )


def _route_order_key(assignment: Assignment) -> tuple[datetime, datetime, str]:
    """Reconstruct a pairing's physical route order from assignments alone.

    Primary key is the pickup instant. Two assignments on one pairing can share a pickup
    instant only when the earlier one has zero duration (its dropoff equals its pickup, which
    equals the next pickup), so the dropoff instant is the correct secondary key; trip_id is a
    final deterministic tie-break for two zero-duration trips at the same instant. Ordering by
    trip_id before dropoff would reconstruct an impossible route for a legal schedule and
    reject it.
    """
    return (
        assignment.scheduled_pickup_time,
        assignment.scheduled_dropoff_time,
        str(assignment.trip_id),
    )


def validate_schedule(
    request: SchedulingRequest,
    result: SchedulingResult,
    travel_time_provider: TravelTimeProvider,
) -> ValidationResult:
    """Independently verify `result` against `request` and `travel_time_provider`.

    Pure and non-raising for ordinary invalid schedules. Never mutates `request` or
    `result`. Never imports dispatch_api.optimizer or ortools. See
    docs/specs/independent-validator.md for the full design rationale and reuse boundary.
    """
    trip_by_id = {trip.trip_id: trip for trip in request.trips}
    driver_by_id = {driver.driver_id: driver for driver in request.drivers}
    vehicle_by_id = {vehicle.vehicle_id: vehicle for vehicle in request.vehicles}
    pairing_by_key = {(p.driver_id, p.vehicle_id): p for p in request.pairings}

    violations: list[ValidationViolation] = []

    usable_assignments = _check_assignment_identity(
        result, trip_by_id, driver_by_id, vehicle_by_id, pairing_by_key, violations
    )
    _check_exception_identity(result, trip_by_id, violations)
    _check_partition_consistency(request, result, violations)
    _check_pairings(
        request,
        usable_assignments,
        trip_by_id,
        driver_by_id,
        vehicle_by_id,
        travel_time_provider,
        violations,
    )
    _check_driver_exclusivity(request, usable_assignments, violations)

    return ValidationResult(valid=not violations, violations=tuple(violations))


def validate_schedule_or_raise(
    request: SchedulingRequest,
    result: SchedulingResult,
    travel_time_provider: TravelTimeProvider,
) -> None:
    """Fail-loud convenience wrapper. Raises ScheduleValidationError if the schedule is
    invalid; returns None otherwise. validate_schedule itself stays pure/non-raising so a
    caller that wants to inspect every violation isn't forced to catch an exception for
    routine inspection."""
    outcome = validate_schedule(request, result, travel_time_provider)
    if not outcome.valid:
        raise ScheduleValidationError(outcome.violations)


def _check_assignment_identity(
    result: SchedulingResult,
    trip_by_id: dict[TripId, Trip],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    pairing_by_key: dict[tuple[DriverId, VehicleId], DriverVehiclePairing],
    violations: list[ValidationViolation],
) -> list[Assignment]:
    """Phase 1: unknown-ID / unknown-pairing / duplicate-trip detection, iterating
    result.assignments in list order (deterministic). Returns the subset of assignments
    safe to dereference further -- an assignment with any unknown ID, or one that
    references a real driver and a real vehicle that are not actually paired together, is
    excluded from every later check (there is no real candidate domain object to check it
    against). A duplicate trip_id does not exclude an assignment from further checks --
    duplication is an independent finding from whether that specific assignment is itself
    HC-consistent."""
    usable: list[Assignment] = []
    seen_trip_ids: set[TripId] = set()

    for assignment in result.assignments:
        identity_ok = True

        if assignment.trip_id not in trip_by_id:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.UNKNOWN_TRIP_ID,
                    trip_id=assignment.trip_id,
                    driver_id=assignment.driver_id,
                    vehicle_id=assignment.vehicle_id,
                    message=f"assignment references unknown trip_id {assignment.trip_id!r}",
                )
            )
            identity_ok = False

        if assignment.driver_id not in driver_by_id:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.UNKNOWN_DRIVER_ID,
                    trip_id=assignment.trip_id,
                    driver_id=assignment.driver_id,
                    vehicle_id=assignment.vehicle_id,
                    message=f"assignment references unknown driver_id {assignment.driver_id!r}",
                )
            )
            identity_ok = False

        if assignment.vehicle_id not in vehicle_by_id:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.UNKNOWN_VEHICLE_ID,
                    trip_id=assignment.trip_id,
                    driver_id=assignment.driver_id,
                    vehicle_id=assignment.vehicle_id,
                    message=f"assignment references unknown vehicle_id {assignment.vehicle_id!r}",
                )
            )
            identity_ok = False

        if identity_ok and (assignment.driver_id, assignment.vehicle_id) not in pairing_by_key:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.UNKNOWN_PAIRING,
                    trip_id=assignment.trip_id,
                    driver_id=assignment.driver_id,
                    vehicle_id=assignment.vehicle_id,
                    message=(
                        f"assignment pairs driver_id {assignment.driver_id!r} with vehicle_id "
                        f"{assignment.vehicle_id!r}, which are not paired together in "
                        "request.pairings"
                    ),
                )
            )
            identity_ok = False

        if identity_ok and assignment.trip_id in seen_trip_ids:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.DUPLICATE_TRIP_ASSIGNMENT,
                    trip_id=assignment.trip_id,
                    driver_id=assignment.driver_id,
                    vehicle_id=assignment.vehicle_id,
                    message=f"trip_id {assignment.trip_id!r} appears in more than one assignment",
                )
            )
        elif identity_ok:
            seen_trip_ids.add(assignment.trip_id)

        if identity_ok:
            usable.append(assignment)

    return usable


def _check_exception_identity(
    result: SchedulingResult,
    trip_by_id: dict[TripId, Trip],
    violations: list[ValidationViolation],
) -> None:
    """Phase 2: unknown trip_id on exceptions, iterating result.exceptions in list order."""
    for exception in result.exceptions:
        if exception.trip_id not in trip_by_id:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.UNKNOWN_TRIP_ID,
                    trip_id=exception.trip_id,
                    message=f"exception references unknown trip_id {exception.trip_id!r}",
                )
            )


def _check_partition_consistency(
    request: SchedulingRequest,
    result: SchedulingResult,
    violations: list[ValidationViolation],
) -> None:
    """Phase 3: scheduled/unscheduled partition, iterating request.trips in list order so
    every trip_id in the request is checked exactly once, in canonical order. A dataset may
    legitimately leave trips unscheduled -- that alone is never a violation; only a trip
    appearing in both sets, or neither, is."""
    scheduled_ids = {a.trip_id for a in result.assignments}
    unscheduled_ids = {e.trip_id for e in result.exceptions}

    for trip in request.trips:
        scheduled = trip.trip_id in scheduled_ids
        unscheduled = trip.trip_id in unscheduled_ids
        if scheduled and unscheduled:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.TRIP_SCHEDULED_AND_UNSCHEDULED,
                    trip_id=trip.trip_id,
                    message=(
                        f"trip_id {trip.trip_id!r} appears in both result.assignments and "
                        "result.exceptions"
                    ),
                )
            )
        elif not scheduled and not unscheduled:
            violations.append(
                ValidationViolation(
                    code=ValidationViolationCode.TRIP_MISSING_FROM_RESULT,
                    trip_id=trip.trip_id,
                    message=(
                        f"trip_id {trip.trip_id!r} appears in neither result.assignments nor "
                        "result.exceptions"
                    ),
                )
            )


def _check_pairings(
    request: SchedulingRequest,
    usable_assignments: list[Assignment],
    trip_by_id: dict[TripId, Trip],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    travel_time_provider: TravelTimeProvider,
    violations: list[ValidationViolation],
) -> None:
    """Phase 4: independently reconstruct each pairing's route from usable_assignments
    (grouped by vehicle_id -- pairings are keyed by vehicle_id per IV7, see
    ValidationViolation.pairing_id's docstring), sort by _route_order_key,
    determine first/last position, and re-verify HC1-HC13 plus timing sanity and vehicle
    exclusivity directly against that reconstruction -- never through
    evaluate_pairing_sequence. Iterates request.pairings in list order, never dict/set
    order, for deterministic violation ordering; each group is independently sorted with an
    explicit tie-break, mirroring the established convention in optimizer.py's
    _assemble_result and explanations.py's _explain_assignments."""
    by_vehicle: dict[VehicleId, list[Assignment]] = defaultdict(list)
    for assignment in usable_assignments:
        by_vehicle[assignment.vehicle_id].append(assignment)

    for pairing in request.pairings:
        group = by_vehicle.get(pairing.vehicle_id)
        if not group:
            continue

        driver = driver_by_id[pairing.driver_id]
        vehicle = vehicle_by_id[pairing.vehicle_id]
        ordered = sorted(group, key=_route_order_key)

        for assignment in ordered:
            if assignment.scheduled_dropoff_time < assignment.scheduled_pickup_time:
                violations.append(
                    ValidationViolation(
                        code=ValidationViolationCode.INVALID_ASSIGNMENT_TIMING,
                        trip_id=assignment.trip_id,
                        driver_id=assignment.driver_id,
                        vehicle_id=assignment.vehicle_id,
                        pairing_id=pairing.vehicle_id,
                        context={
                            "scheduled_pickup_time": assignment.scheduled_pickup_time.isoformat(),
                            "scheduled_dropoff_time": (
                                assignment.scheduled_dropoff_time.isoformat()
                            ),
                        },
                        message=(
                            "scheduled_dropoff_time "
                            f"({assignment.scheduled_dropoff_time.isoformat()}) precedes "
                            "scheduled_pickup_time "
                            f"({assignment.scheduled_pickup_time.isoformat()})"
                        ),
                    )
                )

        for prior, following in pairwise(ordered):
            if following.scheduled_pickup_time < prior.scheduled_dropoff_time:
                violations.append(
                    ValidationViolation(
                        code=ValidationViolationCode.VEHICLE_DOUBLE_BOOKED,
                        trip_id=following.trip_id,
                        driver_id=following.driver_id,
                        vehicle_id=following.vehicle_id,
                        pairing_id=pairing.vehicle_id,
                        context={"overlaps_with_trip_id": str(prior.trip_id)},
                        message=(
                            f"trip {following.trip_id!r} pickup "
                            f"({following.scheduled_pickup_time.isoformat()}) precedes trip "
                            f"{prior.trip_id!r}'s dropoff "
                            f"({prior.scheduled_dropoff_time.isoformat()}) on the same vehicle "
                            f"{pairing.vehicle_id!r}"
                        ),
                    )
                )

        for index, assignment in enumerate(ordered):
            trip = trip_by_id[assignment.trip_id]
            is_first = index == 0
            is_last = index == len(ordered) - 1

            for check_violation in (
                check_hc1_seat_capacity(trip, vehicle),
                check_hc2_wheelchair_capacity(trip, vehicle),
                check_hc3_vehicle_type_compatibility(
                    trip, vehicle, request.vehicle_type_compatibility
                ),
                check_hc4_driver_vehicle_eligibility(trip, driver, vehicle),
                check_hc5_driver_qualification(trip, driver),
                check_hc6_pickup_window(trip, assignment),
                check_hc7_dropoff_window(trip, assignment),
                check_hc11_resource_usable_window(trip, assignment, driver, vehicle),
                check_hc12_travel_duration_consistency(trip, assignment, travel_time_provider),
            ):
                if check_violation is not None:
                    violations.append(
                        _from_constraint_violation(check_violation, pairing_id=pairing.vehicle_id)
                    )

            hc13_violation = check_trip_max_ride_time_feasibility(trip, travel_time_provider)
            if hc13_violation is not None:
                violations.append(
                    _from_constraint_violation(
                        hc13_violation,
                        pairing_id=pairing.vehicle_id,
                        driver_id=assignment.driver_id,
                        vehicle_id=assignment.vehicle_id,
                    )
                )

            if is_first:
                hc8_violation = check_hc8_start_of_day_reachability(
                    pairing, trip, assignment, driver, vehicle, travel_time_provider
                )
                if hc8_violation is not None:
                    violations.append(
                        _from_constraint_violation(hc8_violation, pairing_id=pairing.vehicle_id)
                    )

            if is_last:
                hc10_violation = check_hc10_end_of_day_reachability(
                    pairing, trip, assignment, driver, vehicle, travel_time_provider
                )
                if hc10_violation is not None:
                    violations.append(
                        _from_constraint_violation(hc10_violation, pairing_id=pairing.vehicle_id)
                    )

        for prior, following in pairwise(ordered):
            prior_trip = trip_by_id[prior.trip_id]
            following_trip = trip_by_id[following.trip_id]
            hc9_violation = check_hc9_inter_trip_reachability(
                prior_trip, prior, following_trip, following, travel_time_provider
            )
            if hc9_violation is not None:
                violations.append(
                    _from_constraint_violation(hc9_violation, pairing_id=pairing.vehicle_id)
                )


def _check_driver_exclusivity(
    request: SchedulingRequest,
    usable_assignments: list[Assignment],
    violations: list[ValidationViolation],
) -> None:
    """Phase 5: independent driver-level double-booking check, grouped by driver_id
    directly from usable_assignments -- a separate grouping from _check_pairings' vehicle_id
    grouping, so a corrupted assignment whose driver_id doesn't match its vehicle_id's real
    paired driver is still caught here even if it were somehow grouped incorrectly upstream.
    Iterates request.drivers in list order for deterministic violation ordering."""
    by_driver: dict[DriverId, list[Assignment]] = defaultdict(list)
    for assignment in usable_assignments:
        by_driver[assignment.driver_id].append(assignment)

    for driver in request.drivers:
        group = by_driver.get(driver.driver_id)
        if not group or len(group) < 2:
            continue
        ordered = sorted(group, key=_route_order_key)
        for prior, following in pairwise(ordered):
            if following.scheduled_pickup_time < prior.scheduled_dropoff_time:
                violations.append(
                    ValidationViolation(
                        code=ValidationViolationCode.DRIVER_DOUBLE_BOOKED,
                        trip_id=following.trip_id,
                        driver_id=following.driver_id,
                        vehicle_id=following.vehicle_id,
                        context={"overlaps_with_trip_id": str(prior.trip_id)},
                        message=(
                            f"trip {following.trip_id!r} pickup "
                            f"({following.scheduled_pickup_time.isoformat()}) precedes trip "
                            f"{prior.trip_id!r}'s dropoff "
                            f"({prior.scheduled_dropoff_time.isoformat()}) for the same driver "
                            f"{driver.driver_id!r}"
                        ),
                    )
                )
