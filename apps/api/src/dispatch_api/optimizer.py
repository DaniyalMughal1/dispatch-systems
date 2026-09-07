"""Phase 3D Slice 1-2 — deterministic CP-SAT scheduling solver.

Assigns Trips to fixed DriverVehiclePairing candidates via a lexicographic
two-phase solve: SO1 (Slice 1) maximizes the number of scheduled Trips, then
SO2 (Slice 2) fixes that count as a hard constraint and minimizes total
appointment lateness — max(0, scheduled_dropoff_time - appointment_time),
zero for trips with no appointment_time — among schedules that already
achieve it. SO1 is never traded away for less lateness. Never invents or
scores pairings; never fabricates an assignment that violates HC1-HC13.

This module is the only place dispatch_api imports ortools. dispatch_api.
constraints stays OR-Tools-independent (see its own module docstring); this
module transcribes HC6-HC12 into CP-SAT constraints using the exact same
formulas/constants, then re-verifies every solved sequence with the real
evaluate_pairing_sequence before trusting it — that function remains the
single authority on sequence legality, never this module's own transcription.

HC1-HC5 (Category A) and check_trip_max_ride_time_feasibility (HC13,
Category D) are called directly, unmodified, as Python pre-solve filters —
zero duplicated arithmetic, and these candidates never reach the CP-SAT
model at all.
"""

import calendar
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

from ortools.sat.python import cp_model

from dispatch_api.constraints import (
    HC12_TOLERANCE_SECONDS,
    ScheduledTrip,
    SequenceOrderError,
    check_hc1_seat_capacity,
    check_hc2_wheelchair_capacity,
    check_hc3_vehicle_type_compatibility,
    check_hc4_driver_vehicle_eligibility,
    check_hc5_driver_qualification,
    check_trip_max_ride_time_feasibility,
    evaluate_pairing_sequence,
    resolve_travel_estimate,
)
from dispatch_api.models import (
    Assignment,
    ConstraintType,
    ConstraintViolation,
    Driver,
    DriverId,
    DriverVehiclePairing,
    Location,
    SchedulingException,
    SchedulingRequest,
    SchedulingResult,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleTypeCompatibility,
)
from dispatch_api.travel import BatchTravelTimeProvider, TravelTimeProvider

OPTIMIZER_RANDOM_SEED = 0
"""Fixed CP-SAT search seed. Arbitrary, not tuned — same convention as
HC12_TOLERANCE_SECONDS: a documented constant, not a runtime parameter."""

MAX_SOLVE_SECONDS = 30.0
"""Hang-guard only, not a tuning knob. Slice 1 targets a small single-day
problem; any solve that reaches this limit without proving OPTIMAL is
treated as an internal error (see _solve), never a silent partial result."""

_TEST_ONLY_MAX_SOLVE_SECONDS_OVERRIDE: float | None = None
"""Test-only escape hatch for `_solve`'s time limit — NOT part of the public
contract, never read or set by `schedule()` callers or any application path.
Exists solely so a test can force a real non-OPTIMAL solver status (via
`unittest.mock.patch`/pytest `monkeypatch` on this module attribute) and
deterministically exercise the OptimizerInternalError branch below, which no
representative-scale input ever triggers under the real MAX_SOLVE_SECONDS.
Production code must never set this."""


@dataclass
class SolveDiagnostics:
    """Model-size and solver statistics for the most recent schedule() call.

    Diagnostic only -- never part of the public result, never read by any application path.
    Populated into `_LAST_DIAGNOSTICS` so benchmarks and the differential harness can quantify
    where model size comes from (docs/STRESS_TEST_MATRIX.md, dense-demand stage). Filled in
    even when the solve fails, so a non-OPTIMAL status, its bound and best objective are
    observable.
    """

    trips: int = 0
    pairings: int = 0
    statically_eligible_pairs: int = 0
    assignment_variables: int = 0
    between_arcs_considered: int = 0
    between_arcs_kept: int = 0
    depot_out_arcs_considered: int = 0
    depot_out_arcs_kept: int = 0
    depot_in_arcs_considered: int = 0
    depot_in_arcs_kept: int = 0
    travel_lookups: int = 0
    pruned: dict[str, int] = field(default_factory=dict)
    symmetry_groups: int = 0
    symmetry_constraints: int = 0
    cp_variables: int = 0
    cp_constraints: int = 0
    build_seconds: float = 0.0
    phase_a_seconds: float = 0.0
    phase_a_status: str = ""
    phase_a_objective: float | None = None
    phase_a_bound: float | None = None
    phase_b_seconds: float = 0.0
    phase_b_status: str = ""
    phase_b_objective: float | None = None
    phase_b_bound: float | None = None


_LAST_DIAGNOSTICS: SolveDiagnostics | None = None
"""Diagnostics of the most recent schedule() call in this process (see SolveDiagnostics)."""


class OptimizerInternalError(Exception):
    """Raised when the solver's own invariants are violated — a modeling bug,
    never a legitimate scheduling infeasibility. Scheduling infeasibility is
    always expressed as a SchedulingException, never an exception raised to
    the caller.
    """


def _floor_seconds(instant: datetime) -> int:
    """Whole epoch seconds at or before `instant` (exact: no float timestamp)."""
    return calendar.timegm(instant.utctimetuple())


def _ceil_seconds(instant: datetime) -> int:
    """Whole epoch seconds at or after `instant`.

    The CP-SAT model works in whole seconds while the contract's datetimes carry microseconds.
    Every window is therefore rounded *inward* -- starts up, ends down -- so any instant the
    solver can choose lies inside the real window; truncating a window start down would let the
    solver pick an instant a fraction of a second before the window, which HC6/HC7/HC8/HC11
    (evaluated on the real datetimes) rightly reject. A window that contains no whole second
    (`ceil(start) > floor(end)`) is simply unschedulable here, exactly as the contract implies
    for a solver that only emits whole-second instants.
    """
    whole = calendar.timegm(instant.utctimetuple())
    return whole + 1 if instant.microsecond else whole


def schedule(
    request: SchedulingRequest, travel_time_provider: TravelTimeProvider
) -> SchedulingResult:
    """Schedule `request.trips` onto `request.pairings`, maximizing the count
    of scheduled Trips. `request` must already have passed
    validate_scheduling_request — this function does not re-validate it.
    """
    global _LAST_DIAGNOSTICS
    diagnostics = SolveDiagnostics(trips=len(request.trips), pairings=len(request.pairings))
    _LAST_DIAGNOSTICS = diagnostics
    build_started = time.perf_counter()

    trip_by_id = {trip.trip_id: trip for trip in request.trips}
    driver_by_id = {driver.driver_id: driver for driver in request.drivers}
    vehicle_by_id = {vehicle.vehicle_id: vehicle for vehicle in request.vehicles}

    exceptions_by_trip: dict[TripId, list[ConstraintViolation]] = defaultdict(list)

    feasible_trips = _filter_trip_feasibility(
        request.trips, travel_time_provider, exceptions_by_trip
    )
    eligible_pairs = _filter_static_eligibility(
        feasible_trips,
        request.pairings,
        driver_by_id,
        vehicle_by_id,
        request.vehicle_type_compatibility,
        exceptions_by_trip,
    )

    candidate_pairings: dict[VehicleId, list[TripId]] = defaultdict(list)
    for trip_id, vehicle_id in eligible_pairs:
        candidate_pairings[vehicle_id].append(trip_id)
    diagnostics.statically_eligible_pairs = len(eligible_pairs)

    arcs_by_pairing = _precompute_travel_arcs(
        trip_by_id,
        request.pairings,
        candidate_pairings,
        travel_time_provider,
        exceptions_by_trip,
        diagnostics,
    )

    solved_sequences, modeled_trip_ids = _solve(
        request.pairings,
        candidate_pairings,
        trip_by_id,
        driver_by_id,
        vehicle_by_id,
        arcs_by_pairing,
        diagnostics,
        build_started,
    )

    return _assemble_result(
        request,
        trip_by_id,
        driver_by_id,
        vehicle_by_id,
        solved_sequences,
        modeled_trip_ids,
        exceptions_by_trip,
        travel_time_provider,
    )


def _filter_trip_feasibility(
    trips: list[Trip],
    travel_time_provider: TravelTimeProvider,
    exceptions_by_trip: dict[TripId, list[ConstraintViolation]],
) -> list[Trip]:
    """Category D pre-solve filter: HC13, once per Trip."""
    feasible: list[Trip] = []
    for trip in trips:
        violation = check_trip_max_ride_time_feasibility(trip, travel_time_provider)
        if violation is None:
            feasible.append(trip)
        else:
            exceptions_by_trip[trip.trip_id].append(violation)
    return feasible


def _filter_static_eligibility(
    trips: list[Trip],
    pairings: list[DriverVehiclePairing],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    compatibility: VehicleTypeCompatibility,
    exceptions_by_trip: dict[TripId, list[ConstraintViolation]],
) -> list[tuple[TripId, VehicleId]]:
    """Category A pre-solve filter: HC1-HC5, once per (trip, pairing).

    Returns the surviving (trip_id, vehicle_id) pairs. A pairing is keyed by
    its vehicle_id here (IV7 guarantees at most one pairing per vehicle_id,
    exactly one pairing per driver_id, so vehicle_id is a valid unique key
    into `request.pairings`).
    """
    surviving: list[tuple[TripId, VehicleId]] = []
    for trip in trips:
        per_trip_violations: list[ConstraintViolation] = []
        had_candidate = False
        for pairing in pairings:
            driver = driver_by_id[pairing.driver_id]
            vehicle = vehicle_by_id[pairing.vehicle_id]
            violations = [
                v
                for v in (
                    check_hc1_seat_capacity(trip, vehicle),
                    check_hc2_wheelchair_capacity(trip, vehicle),
                    check_hc3_vehicle_type_compatibility(trip, vehicle, compatibility),
                    check_hc4_driver_vehicle_eligibility(trip, driver, vehicle),
                    check_hc5_driver_qualification(trip, driver),
                )
                if v is not None
            ]
            if violations:
                per_trip_violations.extend(violations)
            else:
                had_candidate = True
                surviving.append((trip.trip_id, pairing.vehicle_id))
        if not had_candidate:
            reasons = "; ".join(v.message for v in per_trip_violations)
            exceptions_by_trip[trip.trip_id].append(
                ConstraintViolation(
                    constraint_type=ConstraintType.NO_STATICALLY_ELIGIBLE_PAIRING,
                    trip_id=trip.trip_id,
                    message=(
                        f"no statically eligible pairing for trip {trip.trip_id!r}: {reasons}"
                    ),
                )
            )
    return surviving


class _PairingArcs:
    """Precomputed travel-time arcs for one pairing's CP-SAT circuit.

    All durations are in whole seconds. `depot_out`/`depot_in` map a
    candidate trip_id to the travel duration from the pairing's
    start_location to that trip's pickup, and from that trip's dropoff back
    to the pairing's end_location (only populated when end_location is set).
    `between` maps an ordered (trip_id, trip_id) pair to the travel duration
    from the first trip's dropoff to the second trip's pickup. `own` maps a
    trip_id to its own pickup->dropoff travel duration (HC12/HC13's leg) —
    the only leg every candidate trip must resolve to remain in the model at
    all. `depot_out`/`depot_in`/`between` are each independently optional per
    trip/pair: a trip missing its `depot_out` leg simply can never be the
    first trip on that pairing's route, but can still be a later trip via a
    `between` arc from a preceding trip (and symmetrically for `depot_in`) —
    AddCircuit's own connectivity requirement makes an entirely unreachable
    trip infeasible on its own, with no special-casing needed here.

    `depot_in` stays empty for every trip when the pairing's `end_location`
    is `None` — that is not a resolution failure. `_build_pairing_circuits`
    handles that case with an unconstrained topological closure arc instead
    of a real `depot_in` leg, since HC10 does not apply without a fixed end
    location (see `check_hc10_end_of_day_reachability`).
    """

    def __init__(self) -> None:
        self.own: dict[TripId, int] = {}
        self.depot_out: dict[TripId, int] = {}
        self.depot_in: dict[TripId, int] = {}
        self.between: dict[tuple[TripId, TripId], int] = {}


def _enumerate_travel_pairs(
    trip_by_id: dict[TripId, Trip],
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
) -> set[tuple[Location, Location]]:
    """Enumerate every (origin, destination) Location pair _precompute_travel_arcs is about
    to request -- own leg, depot_out, depot_in, and between-arcs -- mirroring that function's
    loop structure exactly, computing nothing new and calling no travel provider. Used only
    to warm a BatchTravelTimeProvider's cache before the real precompute pass runs
    (docs/specs/travel-provider.md decision D5); a superset of what's strictly needed is
    harmless here (e.g. before which own-legs actually resolve), since prefetch() is
    best-effort and never fabricates a value for a pair it could not resolve.
    """
    pairs: set[tuple[Location, Location]] = set()
    for pairing in pairings:
        candidates = candidate_pairings.get(pairing.vehicle_id, [])
        if not candidates:
            continue

        for trip_id in candidates:
            trip = trip_by_id[trip_id]
            pairs.add((trip.pickup_location, trip.dropoff_location))
            pairs.add((pairing.start_location, trip.pickup_location))
            if pairing.end_location is not None:
                pairs.add((trip.dropoff_location, pairing.end_location))

        for trip_a_id in candidates:
            trip_a = trip_by_id[trip_a_id]
            for trip_b_id in candidates:
                if trip_a_id == trip_b_id:
                    continue
                trip_b = trip_by_id[trip_b_id]
                pairs.add((trip_a.dropoff_location, trip_b.pickup_location))

    return pairs


def _precompute_travel_arcs(
    trip_by_id: dict[TripId, Trip],
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
    travel_time_provider: TravelTimeProvider,
    exceptions_by_trip: dict[TripId, list[ConstraintViolation]],
    diagnostics: SolveDiagnostics,
) -> dict[VehicleId, _PairingArcs]:
    if isinstance(travel_time_provider, BatchTravelTimeProvider):
        travel_time_provider.prefetch(
            _enumerate_travel_pairs(trip_by_id, pairings, candidate_pairings)
        )

    own_leg_cache: dict[TripId, int | None] = {}
    arcs_by_pairing: dict[VehicleId, _PairingArcs] = {}

    for pairing in pairings:
        candidates = candidate_pairings.get(pairing.vehicle_id, [])
        if not candidates:
            continue
        arcs = _PairingArcs()
        arcs_by_pairing[pairing.vehicle_id] = arcs

        for trip_id in candidates:
            trip = trip_by_id[trip_id]

            if trip_id not in own_leg_cache:
                diagnostics.travel_lookups += 1
                own_leg_cache[trip_id] = _resolve_duration(
                    trip.pickup_location,
                    trip.dropoff_location,
                    travel_time_provider,
                    trip,
                    exceptions_by_trip,
                )
            own_duration = own_leg_cache[trip_id]
            if own_duration is None:
                continue
            arcs.own[trip_id] = own_duration

            diagnostics.depot_out_arcs_considered += 1
            diagnostics.travel_lookups += 1
            depot_out_duration = _resolve_duration(
                pairing.start_location,
                trip.pickup_location,
                travel_time_provider,
                trip,
                exceptions_by_trip,
            )
            if depot_out_duration is not None:
                arcs.depot_out[trip_id] = depot_out_duration
                diagnostics.depot_out_arcs_kept += 1

            if pairing.end_location is not None:
                diagnostics.depot_in_arcs_considered += 1
                diagnostics.travel_lookups += 1
                depot_in_duration = _resolve_duration(
                    trip.dropoff_location,
                    pairing.end_location,
                    travel_time_provider,
                    trip,
                    exceptions_by_trip,
                )
                if depot_in_duration is not None:
                    arcs.depot_in[trip_id] = depot_in_duration
                    diagnostics.depot_in_arcs_kept += 1

        usable_candidates = [t for t in candidates if t in arcs.own]
        for trip_a_id in usable_candidates:
            trip_a = trip_by_id[trip_a_id]
            for trip_b_id in usable_candidates:
                if trip_a_id == trip_b_id:
                    continue
                trip_b = trip_by_id[trip_b_id]
                key = (trip_a_id, trip_b_id)
                if key in arcs.between:
                    continue
                diagnostics.between_arcs_considered += 1
                diagnostics.travel_lookups += 1
                duration = _resolve_duration(
                    trip_a.dropoff_location,
                    trip_b.pickup_location,
                    travel_time_provider,
                    trip_b,
                    exceptions_by_trip,
                )
                if duration is not None:
                    arcs.between[key] = duration
                    diagnostics.between_arcs_kept += 1

    return arcs_by_pairing


def _resolve_duration(
    origin: Location,
    destination: Location,
    travel_time_provider: TravelTimeProvider,
    trip: Trip,
    exceptions_by_trip: dict[TripId, list[ConstraintViolation]],
) -> int | None:
    result = resolve_travel_estimate(
        origin,
        destination,
        travel_time_provider,
        trip_id=trip.trip_id,
        candidate_driver_id=None,
        candidate_vehicle_id=None,
    )
    if isinstance(result, ConstraintViolation):
        exceptions_by_trip[trip.trip_id].append(result)
        return None
    return result.duration_seconds


class _SolvedPairing:
    def __init__(self) -> None:
        self.trip_ids: list[TripId] = []
        self.pickup_seconds: dict[TripId, int] = {}
        self.dropoff_seconds: dict[TripId, int] = {}


def _solve(
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
    trip_by_id: dict[TripId, Trip],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    arcs_by_pairing: dict[VehicleId, _PairingArcs],
    diagnostics: SolveDiagnostics,
    build_started: float,
) -> tuple[dict[VehicleId, _SolvedPairing], frozenset[TripId]]:
    """Returns the solved sequences and the set of trip ids that entered the model at all (at
    least one statically eligible pairing, a resolved own leg, a schedulable pickup window)."""
    model = cp_model.CpModel()

    # assign[trip_id, vehicle_id] — one bool per surviving (trip, pairing)
    # candidate that also survived travel-arc resolution for its own leg.
    assign: dict[tuple[TripId, VehicleId], cp_model.IntVar] = {}
    pickup_time: dict[TripId, cp_model.IntVar] = {}
    dropoff_time: dict[TripId, cp_model.IntVar] = {}
    dropoff_upper_bound: dict[TripId, int] = {}

    trip_candidate_vehicles: dict[TripId, list[VehicleId]] = defaultdict(list)

    for pairing in pairings:
        arcs = arcs_by_pairing.get(pairing.vehicle_id)
        if arcs is None:
            continue
        for trip_id in candidate_pairings[pairing.vehicle_id]:
            if trip_id not in arcs.own:
                continue
            window = trip_by_id[trip_id].pickup_window
            if _ceil_seconds(window.start) > _floor_seconds(window.end):
                # No whole-second instant lies inside the pickup window (see _ceil_seconds):
                # the trip cannot enter the model at all. It stays unscheduled and the
                # explanation layer's single-trip re-solve reports NO_FEASIBLE_PAIRING.
                continue
            assign[(trip_id, pairing.vehicle_id)] = model.new_bool_var(
                f"assign[{trip_id},{pairing.vehicle_id}]"
            )
            trip_candidate_vehicles[trip_id].append(pairing.vehicle_id)

    for trip_id, vehicle_ids in trip_candidate_vehicles.items():
        model.add(sum(assign[(trip_id, v)] for v in vehicle_ids) <= 1)

        trip = trip_by_id[trip_id]
        pickup_lo = _ceil_seconds(trip.pickup_window.start)
        pickup_hi = _floor_seconds(trip.pickup_window.end)
        pickup_time[trip_id] = model.new_int_var(pickup_lo, pickup_hi, f"pickup[{trip_id}]")

        # dropoff_time is bounded to exactly the HC12-legal range around the
        # nominal (pickup + dwell + travel) value — not fixed to the nominal
        # value alone. A fixed equality would silently reject a candidate
        # whose only legal assignment relies on HC12's drift tolerance to
        # also satisfy a narrow HC7 dropoff_window, which would make the
        # model an unsound approximation of the real (already-approved)
        # HC7/HC12 semantics rather than an exact transcription of them.
        # own_duration is identical across every candidate pairing for this
        # trip (own_leg_cache resolves it once, before per-pairing arcs are
        # built), so any pairing that has this trip as a candidate works.
        own_duration = arcs_by_pairing[vehicle_ids[0]].own[trip_id]
        dwell_seconds = (trip.dwell_time_minutes or 0) * 60
        nominal_lo = pickup_lo + dwell_seconds + own_duration
        nominal_hi = pickup_hi + dwell_seconds + own_duration
        dropoff_upper_bound[trip_id] = nominal_hi + HC12_TOLERANCE_SECONDS
        # The HC12 band alone is not enough when dwell + travel is shorter than the
        # tolerance (a sub-minute hop): nominal - HC12_TOLERANCE_SECONDS then lies before the
        # pickup itself, and SO2 happily selects a dropoff that precedes its own pickup. That
        # is never a legal assignment -- the independent validator rejects it as
        # INVALID_ASSIGNMENT_TIMING and the service boundary fails loud -- so the same
        # invariant is transcribed here: a dropoff never precedes its pickup. This narrows
        # nothing HC7/HC12 permit; it only removes assignments the validator already refuses.
        dropoff_time[trip_id] = model.new_int_var(
            max(nominal_lo - HC12_TOLERANCE_SECONDS, pickup_lo),
            dropoff_upper_bound[trip_id],
            f"dropoff[{trip_id}]",
        )
        nominal = pickup_time[trip_id] + dwell_seconds + own_duration
        model.add(dropoff_time[trip_id] >= nominal - HC12_TOLERANCE_SECONDS)
        model.add(dropoff_time[trip_id] <= nominal + HC12_TOLERANCE_SECONDS)
        model.add(dropoff_time[trip_id] >= pickup_time[trip_id])

    _build_pairing_circuits(
        model,
        pairings,
        candidate_pairings,
        arcs_by_pairing,
        trip_by_id,
        driver_by_id,
        vehicle_by_id,
        assign,
        pickup_time,
        dropoff_time,
    )

    diagnostics.assignment_variables = len(assign)
    diagnostics.cp_variables = len(model.proto.variables)
    diagnostics.cp_constraints = len(model.proto.constraints)
    diagnostics.build_seconds = time.perf_counter() - build_started

    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = OPTIMIZER_RANDOM_SEED
    solver.parameters.max_time_in_seconds = (
        MAX_SOLVE_SECONDS
        if _TEST_ONLY_MAX_SOLVE_SECONDS_OVERRIDE is None
        else _TEST_ONLY_MAX_SOLVE_SECONDS_OVERRIDE
    )

    # Phase A (SO1): maximize the count of scheduled trips.
    model.maximize(sum(assign.values()))
    started = time.perf_counter()
    status = solver.solve(model)
    diagnostics.phase_a_seconds = time.perf_counter() - started
    diagnostics.phase_a_status = solver.status_name(status)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        diagnostics.phase_a_objective = solver.objective_value
        diagnostics.phase_a_bound = solver.best_objective_bound
    if status != cp_model.OPTIMAL:
        raise OptimizerInternalError(
            "CP-SAT phase-A (max trip count) solve did not reach OPTIMAL "
            f"(status={solver.status_name(status)}); an unsatisfiable model or a "
            "non-optimal solve on this objective indicates a modeling bug, not a "
            "legitimate scheduling infeasibility"
        )
    max_scheduled_count = sum(solver.value(var) for var in assign.values())

    # Phase B (SO2): fix SO1's trip count as a hard constraint, then minimize
    # total appointment lateness among schedules that already achieve it. SO1
    # is never traded away for less lateness — the phase-A optimum is a
    # constraint here, not a starting point the objective could relax.
    model.add(sum(assign.values()) == max_scheduled_count)
    late = _build_lateness_terms(model, trip_by_id, assign, dropoff_time, dropoff_upper_bound)
    model.minimize(sum(late.values()) if late else 0)
    started = time.perf_counter()
    status = solver.solve(model)
    diagnostics.phase_b_seconds = time.perf_counter() - started
    diagnostics.phase_b_status = solver.status_name(status)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        diagnostics.phase_b_objective = solver.objective_value
        diagnostics.phase_b_bound = solver.best_objective_bound
    if status != cp_model.OPTIMAL:
        raise OptimizerInternalError(
            "CP-SAT phase-B (minimize lateness) solve did not reach OPTIMAL "
            f"(status={solver.status_name(status)}); phase A already proved "
            f"{max_scheduled_count} trips feasible, so this indicates a modeling bug, "
            "not a legitimate scheduling infeasibility"
        )

    solved: dict[VehicleId, _SolvedPairing] = {}
    for (trip_id, vehicle_id), var in assign.items():
        if solver.value(var) == 1:
            pairing_result = solved.setdefault(vehicle_id, _SolvedPairing())
            pairing_result.trip_ids.append(trip_id)
            pairing_result.pickup_seconds[trip_id] = solver.value(pickup_time[trip_id])
            pairing_result.dropoff_seconds[trip_id] = solver.value(dropoff_time[trip_id])

    return solved, frozenset(trip_id for trip_id, _vehicle_id in assign)


def _build_lateness_terms(
    model: cp_model.CpModel,
    trip_by_id: dict[TripId, Trip],
    assign: dict[tuple[TripId, VehicleId], cp_model.IntVar],
    dropoff_time: dict[TripId, cp_model.IntVar],
    dropoff_upper_bound: dict[TripId, int],
) -> dict[TripId, cp_model.IntVar]:
    """SO2: late[trip] = max(0, scheduled_dropoff_time - appointment_time).

    Reified per candidate (trip, pairing) assign literal — at most one is
    ever true per trip — so an unscheduled trip's late[trip] is left
    unconstrained except by its own domain lower bound of 0, which the
    minimize objective drives to exactly 0. Trips with no appointment_time
    get no late[trip] at all; they never enter the SO2 objective.
    """
    candidates_by_trip: dict[TripId, list[VehicleId]] = defaultdict(list)
    for trip_id, vehicle_id in assign:
        candidates_by_trip[trip_id].append(vehicle_id)

    late: dict[TripId, cp_model.IntVar] = {}
    for trip_id, vehicle_ids in candidates_by_trip.items():
        trip = trip_by_id[trip_id]
        if trip.appointment_time is None:
            continue
        # Rounded up: for a whole-second dropoff, dropoff - ceil(appointment) equals
        # floor(dropoff - appointment), which is exactly the lateness the explanation layer
        # reports (int() of the real difference). Rounding down would overstate lateness by one
        # second for every sub-second appointment.
        appointment_seconds = _ceil_seconds(trip.appointment_time)
        upper_bound = max(0, dropoff_upper_bound[trip_id] - appointment_seconds)
        late_var = model.new_int_var(0, upper_bound, f"late[{trip_id}]")
        for vehicle_id in vehicle_ids:
            model.add(late_var >= dropoff_time[trip_id] - appointment_seconds).only_enforce_if(
                assign[(trip_id, vehicle_id)]
            )
        late[trip_id] = late_var

    return late


def _build_pairing_circuits(
    model: cp_model.CpModel,
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
    arcs_by_pairing: dict[VehicleId, _PairingArcs],
    trip_by_id: dict[TripId, Trip],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    assign: dict[tuple[TripId, VehicleId], cp_model.IntVar],
    pickup_time: dict[TripId, cp_model.IntVar],
    dropoff_time: dict[TripId, cp_model.IntVar],
) -> None:
    for pairing in pairings:
        arcs = arcs_by_pairing.get(pairing.vehicle_id)
        if arcs is None:
            continue
        candidates = [
            t for t in candidate_pairings[pairing.vehicle_id] if (t, pairing.vehicle_id) in assign
        ]
        if not candidates:
            continue

        driver = driver_by_id[pairing.driver_id]
        vehicle = vehicle_by_id[pairing.vehicle_id]
        window_start = max(driver.shift.start, vehicle.availability_window.start)
        window_end = min(driver.shift.end, vehicle.availability_window.end)
        window_start_seconds = _ceil_seconds(window_start)
        window_end_seconds = _floor_seconds(window_end)

        candidate_assigns = [assign[(t, pairing.vehicle_id)] for t in candidates]
        pairing_used = model.new_bool_var(f"pairing_used[{pairing.vehicle_id}]")
        model.add_max_equality(pairing_used, candidate_assigns)

        depot = 0
        node_for_trip = {trip_id: idx + 1 for idx, trip_id in enumerate(candidates)}

        cp_arcs: list[cp_model.ArcT] = [(depot, depot, pairing_used.Not())]

        for trip_id in candidates:
            node = node_for_trip[trip_id]
            assign_lit = assign[(trip_id, pairing.vehicle_id)]
            cp_arcs.append((node, node, assign_lit.Not()))

            if trip_id in arcs.depot_out:
                depot_out_lit = model.new_bool_var(f"depot_out[{trip_id},{pairing.vehicle_id}]")
                model.add_implication(depot_out_lit, assign_lit)
                model.add(
                    pickup_time[trip_id] >= window_start_seconds + arcs.depot_out[trip_id]
                ).only_enforce_if(depot_out_lit)
                cp_arcs.append((depot, node, depot_out_lit))

            if pairing.end_location is None:
                # HC10 does not apply when no fixed end_location is set (see
                # constraints.py's check_hc10_end_of_day_reachability) -- but
                # AddCircuit still requires a way to close a non-empty route.
                # This is a zero-cost topological closure arc, not a real
                # travel leg: no duration, no timing constraint, and it never
                # enters SO1/SO2 or any other feasibility check. Every
                # candidate gets one, since any of them could end up last in
                # whatever sequence the solver picks.
                closure_lit = model.new_bool_var(f"closure[{trip_id},{pairing.vehicle_id}]")
                model.add_implication(closure_lit, assign_lit)
                cp_arcs.append((node, depot, closure_lit))
            elif trip_id in arcs.depot_in:
                depot_in_lit = model.new_bool_var(f"depot_in[{trip_id},{pairing.vehicle_id}]")
                model.add_implication(depot_in_lit, assign_lit)
                model.add(
                    dropoff_time[trip_id] + arcs.depot_in[trip_id] <= window_end_seconds
                ).only_enforce_if(depot_in_lit)
                cp_arcs.append((node, depot, depot_in_lit))

        for (trip_a_id, trip_b_id), duration in arcs.between.items():
            node_a = node_for_trip[trip_a_id]
            node_b = node_for_trip[trip_b_id]
            arc_lit = model.new_bool_var(f"arc[{trip_a_id}->{trip_b_id},{pairing.vehicle_id}]")
            model.add_implication(arc_lit, assign[(trip_a_id, pairing.vehicle_id)])
            model.add_implication(arc_lit, assign[(trip_b_id, pairing.vehicle_id)])
            model.add(pickup_time[trip_b_id] >= dropoff_time[trip_a_id] + duration).only_enforce_if(
                arc_lit
            )
            cp_arcs.append((node_a, node_b, arc_lit))

        model.add_circuit(cp_arcs)

        for trip_id in candidates:
            trip = trip_by_id[trip_id]
            assign_lit = assign[(trip_id, pairing.vehicle_id)]
            if trip.dropoff_window is not None:
                model.add(
                    dropoff_time[trip_id] >= _ceil_seconds(trip.dropoff_window.start)
                ).only_enforce_if(assign_lit)
                model.add(
                    dropoff_time[trip_id] <= _floor_seconds(trip.dropoff_window.end)
                ).only_enforce_if(assign_lit)
            model.add(pickup_time[trip_id] >= window_start_seconds).only_enforce_if(assign_lit)
            model.add(pickup_time[trip_id] <= window_end_seconds).only_enforce_if(assign_lit)
            model.add(dropoff_time[trip_id] >= window_start_seconds).only_enforce_if(assign_lit)
            model.add(dropoff_time[trip_id] <= window_end_seconds).only_enforce_if(assign_lit)


def _assemble_result(
    request: SchedulingRequest,
    trip_by_id: dict[TripId, Trip],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    solved_sequences: dict[VehicleId, _SolvedPairing],
    modeled_trip_ids: frozenset[TripId],
    exceptions_by_trip: dict[TripId, list[ConstraintViolation]],
    travel_time_provider: TravelTimeProvider,
) -> SchedulingResult:
    assignments: list[Assignment] = []
    scheduled_trip_ids: set[TripId] = set()

    for pairing in request.pairings:
        solved = solved_sequences.get(pairing.vehicle_id)
        if solved is None or not solved.trip_ids:
            continue

        driver = driver_by_id[pairing.driver_id]
        vehicle = vehicle_by_id[pairing.vehicle_id]

        # Route order is (pickup, dropoff, trip_id). Two trips on one pairing share a pickup
        # instant only when the earlier one has zero duration (dropoff == pickup == the next
        # pickup), so the dropoff key recovers the physical order; trip_id alone would put the
        # later departure first and fail verification on a legal schedule.
        ordered_trip_ids = sorted(
            solved.trip_ids,
            key=lambda t: (solved.pickup_seconds[t], solved.dropoff_seconds[t], str(t)),
        )

        sequence: list[ScheduledTrip] = []
        for trip_id in ordered_trip_ids:
            trip = trip_by_id[trip_id]
            candidate_assignment = Assignment(
                trip_id=trip_id,
                driver_id=driver.driver_id,
                vehicle_id=vehicle.vehicle_id,
                scheduled_pickup_time=datetime.fromtimestamp(
                    solved.pickup_seconds[trip_id], tz=UTC
                ),
                scheduled_dropoff_time=datetime.fromtimestamp(
                    solved.dropoff_seconds[trip_id], tz=UTC
                ),
            )
            sequence.append(ScheduledTrip(trip=trip, assignment=candidate_assignment))

        verification = evaluate_pairing_sequence(
            pairing,
            driver,
            vehicle,
            sequence,
            request.vehicle_type_compatibility,
            travel_time_provider,
        )
        if isinstance(verification, SequenceOrderError):
            raise OptimizerInternalError(
                "post-solve verification found an out-of-order sequence for pairing "
                f"{pairing.vehicle_id!r}: {verification.message}"
            )
        if verification:
            details = "; ".join(v.message for v in verification)
            raise OptimizerInternalError(
                "post-solve verification found HC violations for pairing "
                f"{pairing.vehicle_id!r} that the CP-SAT model should have prevented: {details}"
            )

        for scheduled_trip in sequence:
            assignments.append(scheduled_trip.assignment)
            scheduled_trip_ids.add(scheduled_trip.trip.trip_id)

    exceptions: list[SchedulingException] = []
    for trip in request.trips:
        if trip.trip_id in scheduled_trip_ids:
            continue
        violations = list(exceptions_by_trip.get(trip.trip_id, ()))
        if trip.trip_id in modeled_trip_ids or not violations:
            # The trip entered the CP-SAT model and was not selected. Any leg-level
            # TRAVEL_ESTIMATE_UNAVAILABLE collected above describes one depot or between arc
            # the model could not use, never why the trip lost; without this marker the
            # explanation layer would present that arc failure as the whole reason for a
            # trip that in fact lost to contention on a fully routable pairing.
            violations.append(
                ConstraintViolation(
                    constraint_type=ConstraintType.RESOURCE_CONTENTION,
                    trip_id=trip.trip_id,
                    message=(
                        f"trip {trip.trip_id!r} had at least one statically eligible pairing "
                        "but was not selected in the optimal solution due to resource "
                        "contention with other trips"
                    ),
                )
            )
        exceptions.append(
            SchedulingException(trip_id=trip.trip_id, violated_constraints=violations)
        )

    return SchedulingResult(
        operating_day=request.operating_day, assignments=assignments, exceptions=exceptions
    )
