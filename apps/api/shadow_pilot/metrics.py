"""Metrics derived from a produced proposal for shadow-pilot evaluation.

Coverage, unresolved reasons, and appointment lateness come straight from the deterministic
result and its explanation facts. Travel totals are computed here, outside the scheduling core,
by asking the run's own travel-time provider for the legs of each pairing's assigned sequence:

    start_location -> first pickup           deadhead
    pickup -> dropoff (per assigned trip)    loaded
    dropoff -> next pickup                   deadhead
    last dropoff -> end_location (if set)    deadhead

These totals describe the assigned sequences as the provider estimates them. They are not solver
objectives (SO1/SO2 do not minimise travel) and must never be described as measured driving.
"""

from collections import defaultdict

from dispatch_api.explanations import ScheduledFactCode, SchedulingExplanation
from dispatch_api.models import (
    Assignment,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    SchedulingResult,
    Trip,
)
from dispatch_api.travel import TravelTimeProvider, TravelTimeUnavailableError

from .report import (
    AssignmentRow,
    Counts,
    ExceptionSummary,
    LegTotals,
    ObjectiveSummary,
    PairingTravel,
    TravelSummary,
    UnresolvedTrip,
)


class _LegAccumulator:
    def __init__(self) -> None:
        self.legs = 0
        self.seconds = 0
        self.meters = 0
        self.unavailable = 0

    def add(self, origin: Location, destination: Location, provider: TravelTimeProvider) -> None:
        self.legs += 1
        try:
            estimate = provider.get_travel_estimate(origin, destination)
        except TravelTimeUnavailableError:
            self.unavailable += 1
            return
        self.seconds += estimate.duration_seconds
        self.meters += estimate.distance_meters

    def totals(self) -> LegTotals:
        return LegTotals(
            legs=self.legs,
            seconds=self.seconds,
            meters=self.meters,
            unavailable_legs=self.unavailable,
        )


def _merge(a: LegTotals, b: LegTotals) -> LegTotals:
    return LegTotals(
        legs=a.legs + b.legs,
        seconds=a.seconds + b.seconds,
        meters=a.meters + b.meters,
        unavailable_legs=a.unavailable_legs + b.unavailable_legs,
    )


def compute_counts(request: SchedulingRequest, result: SchedulingResult) -> Counts:
    total = len(request.trips)
    assigned = len(result.assignments)
    return Counts(
        total_trips=total,
        assigned_trips=assigned,
        unresolved_trips=len(result.exceptions),
        coverage_percent=(100.0 * assigned / total) if total else None,
        pairings=len(request.pairings),
        vehicles_used=len({a.vehicle_id for a in result.assignments}),
        drivers_used=len({a.driver_id for a in result.assignments}),
    )


def compute_exceptions(explanation: SchedulingExplanation) -> ExceptionSummary:
    by_code: dict[str, int] = defaultdict(int)
    trips: list[UnresolvedTrip] = []
    for exception in sorted(explanation.exception_explanations, key=lambda e: e.trip_id):
        codes: list[str] = []
        messages: list[str] = []
        for reason in exception.reasons:
            code = reason.code.value
            if code not in codes:
                codes.append(code)
            if reason.source_violation is not None:
                message = reason.source_violation.message
                if message not in messages:
                    messages.append(message)
        for code in codes:
            by_code[code] += 1
        trips.append(
            UnresolvedTrip(trip_id=exception.trip_id, reason_codes=codes, messages=messages)
        )
    return ExceptionSummary(by_reason_code=dict(sorted(by_code.items())), trips=trips)


def _lateness_by_trip(explanation: SchedulingExplanation) -> dict[str, int]:
    lateness: dict[str, int] = {}
    for assignment_explanation in explanation.assignment_explanations:
        for fact in assignment_explanation.facts:
            if (
                fact.code is ScheduledFactCode.APPOINTMENT_LATENESS
                and fact.lateness_seconds is not None
            ):
                lateness[assignment_explanation.trip_id] = fact.lateness_seconds
    return lateness


def compute_objective(
    request: SchedulingRequest,
    result: SchedulingResult,
    explanation: SchedulingExplanation,
    objective_set: str,
) -> ObjectiveSummary:
    with_appointment = {t.trip_id for t in request.trips if t.appointment_time is not None}
    assigned_ids = {a.trip_id for a in result.assignments}
    lateness = _lateness_by_trip(explanation)
    values = [lateness.get(trip_id, 0) for trip_id in assigned_ids & with_appointment]
    return ObjectiveSummary(
        objective_set=objective_set,
        trips_with_appointment=len(with_appointment),
        assigned_trips_with_appointment=len(assigned_ids & with_appointment),
        total_appointment_lateness_seconds=sum(values),
        max_appointment_lateness_seconds=max(values, default=0),
        late_trip_count=sum(1 for v in values if v > 0),
    )


def compute_assignment_rows(
    request: SchedulingRequest, result: SchedulingResult, explanation: SchedulingExplanation
) -> list[AssignmentRow]:
    trip_by_id = {t.trip_id: t for t in request.trips}
    lateness = _lateness_by_trip(explanation)
    rows: list[AssignmentRow] = []
    for assignment in sorted(
        result.assignments, key=lambda a: (a.vehicle_id, a.scheduled_pickup_time, a.trip_id)
    ):
        trip = trip_by_id[assignment.trip_id]
        rows.append(
            AssignmentRow(
                trip_id=assignment.trip_id,
                driver_id=assignment.driver_id,
                vehicle_id=assignment.vehicle_id,
                scheduled_pickup_time=assignment.scheduled_pickup_time.isoformat(),
                scheduled_dropoff_time=assignment.scheduled_dropoff_time.isoformat(),
                appointment_time=(
                    trip.appointment_time.isoformat() if trip.appointment_time else None
                ),
                lateness_seconds=lateness.get(assignment.trip_id),
                pickup_label=trip.pickup_location.label,
                dropoff_label=trip.dropoff_location.label,
            )
        )
    return rows


def _sequence_by_pairing(
    request: SchedulingRequest, result: SchedulingResult
) -> list[tuple[DriverVehiclePairing, list[Assignment]]]:
    pairing_by_key = {(p.driver_id, p.vehicle_id): p for p in request.pairings}
    grouped: dict[tuple[str, str], list[Assignment]] = defaultdict(list)
    for assignment in result.assignments:
        grouped[(assignment.driver_id, assignment.vehicle_id)].append(assignment)
    sequences: list[tuple[DriverVehiclePairing, list[Assignment]]] = []
    for pairing in request.pairings:
        assignments = grouped.get((pairing.driver_id, pairing.vehicle_id), [])
        ordered = sorted(assignments, key=lambda a: (a.scheduled_pickup_time, a.trip_id))
        sequences.append((pairing_by_key[(pairing.driver_id, pairing.vehicle_id)], ordered))
    return sequences


def compute_travel(
    request: SchedulingRequest,
    result: SchedulingResult,
    provider: TravelTimeProvider,
    basis: str,
) -> TravelSummary:
    trip_by_id: dict[str, Trip] = {t.trip_id: t for t in request.trips}
    by_pairing: list[PairingTravel] = []
    loaded_total = LegTotals(0, 0, 0, 0)
    deadhead_total = LegTotals(0, 0, 0, 0)

    for pairing, sequence in _sequence_by_pairing(request, result):
        loaded = _LegAccumulator()
        deadhead = _LegAccumulator()
        previous: Location = pairing.start_location
        for assignment in sequence:
            trip = trip_by_id[assignment.trip_id]
            deadhead.add(previous, trip.pickup_location, provider)
            loaded.add(trip.pickup_location, trip.dropoff_location, provider)
            previous = trip.dropoff_location
        returns = pairing.end_location is not None and bool(sequence)
        if returns and pairing.end_location is not None:
            deadhead.add(previous, pairing.end_location, provider)
        pairing_loaded = loaded.totals()
        pairing_deadhead = deadhead.totals()
        loaded_total = _merge(loaded_total, pairing_loaded)
        deadhead_total = _merge(deadhead_total, pairing_deadhead)
        by_pairing.append(
            PairingTravel(
                driver_id=pairing.driver_id,
                vehicle_id=pairing.vehicle_id,
                assigned_trips=len(sequence),
                loaded=pairing_loaded,
                deadhead=pairing_deadhead,
                returns_to_end_location=returns,
            )
        )

    return TravelSummary(
        basis=basis,
        loaded=loaded_total,
        deadhead=deadhead_total,
        total_seconds=loaded_total.seconds + deadhead_total.seconds,
        total_meters=loaded_total.meters + deadhead_total.meters,
        by_pairing=by_pairing,
    )
