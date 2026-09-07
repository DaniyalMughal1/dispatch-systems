"""Phase 3D Slice 1-2 — deterministic CP-SAT scheduling solver.

Assigns Trips to fixed DriverVehiclePairing candidates via a lexicographic
two-phase solve: SO1 (Slice 1) maximizes the number of scheduled Trips, then
SO2 (Slice 2) fixes that count as a hard constraint and minimizes total
appointment lateness — max(0, scheduled_dropoff_time - appointment_time),
zero for trips with no appointment_time — among schedules that already
achieve it. SO1 is never traded away for less lateness. Never invents or
scores pairings; never fabricates an assignment that violates HC1-HC13.

CP-SAT runs one of two explicit, named parameter profiles (STANDARD_EXACT or
DENSE_EXACT, see SolverProfile) chosen by select_solver_profile from one
structural property of the reduced model -- the share of candidate pairs
that remain order-feasible in both directions. Both profiles are exact,
single-worker and fixed-seed; the selection is a pure function of the
normalized problem, never of elapsed time or partial solution quality.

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
from collections.abc import Callable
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


@dataclass(frozen=True)
class SolverProfile:
    """One explicit, named CP-SAT parameter set.

    Every parameter the product relies on is stated here rather than inherited from an
    OR-Tools default, so an OR-Tools upgrade cannot silently change the search. Both profiles
    solve the identical model under identical HC1-HC13 / SO1 / SO2 semantics, the same
    OPTIMIZER_RANDOM_SEED and the same MAX_SOLVE_SECONDS guard, and both are exact: OPTIMAL
    still means OPTIMAL and anything else still raises OptimizerInternalError. They differ only
    in how CP-SAT derives objective bounds.
    """

    name: str
    linearization_level: int
    num_search_workers: int


STANDARD_EXACT = SolverProfile("STANDARD_EXACT", linearization_level=1, num_search_workers=1)
"""The configuration in production before the dense-demand stage, now stated explicitly
(linearization_level=1 was the inherited OR-Tools default). Spread-out and full-day-window
days: time windows impose a near-total order per pairing and the default search closes them."""

DENSE_EXACT = SolverProfile("DENSE_EXACT", linearization_level=2, num_search_workers=1)
"""Full LP relaxation with cuts (linearization_level=2). On a dense same-window day most
candidate pairs can be served in either order, the count objective's bound never tightens
under the default search, and the LP bound is what lets CP-SAT prove the SO1 optimum. Measured
2026-09-06 (docs/STRESS_TEST_MATRIX.md section 11): closes Manhattan 16/4, Manhattan 20/4 and
synthetic dense 25/5 inside the guard; applied globally it costs spread 60 (SO2 phase) and
Cordeau a8-96 their proofs, hence the structural selection below."""

DENSE_MUTUAL_PAIR_RATIO_THRESHOLD = 0.09
"""Selection threshold on `SolveDiagnostics.mutual_pair_ratio`, the share of unordered
candidate pairs {a, b} on the same pairing whose between-arcs survive reduction in BOTH
directions (a -> b and b -> a). Derived from the 2026-09-06 benchmark ladder, not chosen: every
case DENSE_EXACT rescues or is neutral on measured >= 0.137 (synthetic dense 16/4 0.275,
20/4 0.137, 25/5 0.227, 40/8 0.250; Manhattan 12/4 0.460, 16/4 0.545, 20/4 0.377, 40/8 0.416)
and every case it slows or breaks measured <= 0.047 (Cordeau pr02 0.046, pr01 0.040, pr07
0.020, a8-96 0.0004; spread 25-100 <= 0.010, spread 60 0.003). 0.09 is the midpoint of that
gap. Re-derive it, never nudge it, if the ladder changes."""


def select_solver_profile(mutual_pair_ratio: float) -> SolverProfile:
    """Deterministic structural selection. Depends only on the reduced model's arc structure,
    which is itself a pure function of the normalized request and the provider's travel
    estimates -- never on elapsed time, a first attempt "looking slow", partial solution quality
    or anything random. The same normalized problem always gets the same profile."""
    if mutual_pair_ratio >= DENSE_MUTUAL_PAIR_RATIO_THRESHOLD:
        return DENSE_EXACT
    return STANDARD_EXACT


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
    mutual_pair_ratio: float = 0.0
    solver_profile: str = ""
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


_TEST_ONLY_DISABLE_MODEL_REDUCTION: bool = False
"""Test-only switch that builds the unreduced model (no arc pruning, no symmetry breaking).
NOT part of the public contract; exists solely for the differential harness in
tests/corpus/test_differential.py, which proves the reduced model produces the same feasibility,
objective values, validator result and explanations as the unreduced one. Production code must
never set this."""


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

    ride_capped_legs = {
        (trip.pickup_location, trip.dropoff_location)
        for trip in request.trips
        if trip.max_ride_minutes is not None
    }
    if ride_capped_legs and isinstance(travel_time_provider, BatchTravelTimeProvider):
        # The HC13 precheck below looks up each ride-capped trip's own leg one at a time; warm
        # those exact pairs in one batch first. Same lookups, same answers (a provider's estimate
        # for a pair does not depend on batching), fewer billable single-element requests.
        travel_time_provider.prefetch(ride_capped_legs)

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

    arcs_by_pairing, time_infeasible_trip_ids = _precompute_travel_arcs(
        trip_by_id,
        request.pairings,
        candidate_pairings,
        driver_by_id,
        vehicle_by_id,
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
        modeled_trip_ids | time_infeasible_trip_ids,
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


def _pairing_window_seconds(
    pairing: DriverVehiclePairing,
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
) -> tuple[int, int]:
    """The pairing's usable window (HC11) in whole seconds, rounded inward exactly as
    _build_pairing_circuits rounds it."""
    driver = driver_by_id[pairing.driver_id]
    vehicle = vehicle_by_id[pairing.vehicle_id]
    window_start = max(driver.shift.start, vehicle.availability_window.start)
    window_end = min(driver.shift.end, vehicle.availability_window.end)
    return _ceil_seconds(window_start), _floor_seconds(window_end)


@dataclass(frozen=True)
class _CandidateBounds:
    """Whole-second bounds every solution of the CP-SAT model satisfies for one (trip, pairing)
    candidate whenever its assign literal is true -- derived only from constraints the model
    itself imposes (pickup window HC6, dropoff window HC7, usable window HC11, the HC12 band
    around nominal = pickup + dwell + own travel, and dropoff >= pickup). Each field is a
    consequence of those constraints, never an assumption, so a candidate or arc that
    contradicts them can be dropped without changing the model's feasible set.

    `own_duration=None` yields the weaker bounds that hold before the own leg is known (own
    travel >= 0), used only to avoid requesting travel estimates for arcs already provably
    impossible.
    """

    pickup_lo: int
    pickup_hi: int
    dropoff_lo: int
    dropoff_hi: int

    @property
    def feasible(self) -> bool:
        return self.pickup_lo <= self.pickup_hi and self.dropoff_lo <= self.dropoff_hi


def _candidate_bounds(
    trip: Trip, window_start_seconds: int, window_end_seconds: int, own_duration: int | None
) -> _CandidateBounds:
    pickup_lo = max(_ceil_seconds(trip.pickup_window.start), window_start_seconds)
    pickup_hi = min(_floor_seconds(trip.pickup_window.end), window_end_seconds)
    dwell_seconds = (trip.dwell_time_minutes or 0) * 60
    # Model: dropoff >= pickup + dwell + own - HC12_TOLERANCE_SECONDS and dropoff >= pickup.
    # With own unknown (>= 0) the first bound is still valid with own = 0.
    min_ride = max(0, dwell_seconds + (own_duration or 0) - HC12_TOLERANCE_SECONDS)
    dropoff_hi = window_end_seconds
    if trip.dropoff_window is not None:
        dropoff_hi = min(dropoff_hi, _floor_seconds(trip.dropoff_window.end))
    if own_duration is not None:
        # Model: dropoff <= pickup + dwell + own + HC12_TOLERANCE_SECONDS.
        dropoff_hi = min(
            dropoff_hi, pickup_hi + dwell_seconds + own_duration + HC12_TOLERANCE_SECONDS
        )
    # pickup <= dropoff - min_ride follows from the dropoff lower bound above.
    pickup_hi = min(pickup_hi, dropoff_hi - min_ride)
    dropoff_lo = max(pickup_lo + min_ride, window_start_seconds)
    if trip.dropoff_window is not None:
        dropoff_lo = max(dropoff_lo, _ceil_seconds(trip.dropoff_window.start))
    if own_duration is not None:
        # Refine the dropoff upper bound with the refined pickup upper bound.
        dropoff_hi = min(
            dropoff_hi, pickup_hi + dwell_seconds + own_duration + HC12_TOLERANCE_SECONDS
        )
    return _CandidateBounds(pickup_lo, pickup_hi, dropoff_lo, dropoff_hi)


def _between_arc_possible(
    bounds_a: _CandidateBounds, bounds_b: _CandidateBounds, travel_seconds: int
) -> bool:
    """R3: an arc a -> b forces pickup_b >= dropoff_a + travel; with dropoff_a >= dropoff_lo(a)
    and pickup_b <= pickup_hi(b) the arc is impossible when dropoff_lo(a) + travel > pickup_hi(b).
    With `travel_seconds=0` this is the own-leg-free pre-check (travel >= 0)."""
    return bounds_a.dropoff_lo + travel_seconds <= bounds_b.pickup_hi


def _enumerate_travel_pairs(
    trip_by_id: dict[TripId, Trip],
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
) -> set[tuple[Location, Location]]:
    """Enumerate every (origin, destination) Location pair _precompute_travel_arcs may request
    -- own legs, depot legs, and the between-arcs that survive the own-leg-free pre-check R3'
    (a superset of what is finally kept, never a subset) -- computing nothing new and calling
    no travel provider. Used only to warm a BatchTravelTimeProvider's cache
    (docs/specs/travel-provider.md decision D5)."""
    pairs: set[tuple[Location, Location]] = set()
    reduce = not _TEST_ONLY_DISABLE_MODEL_REDUCTION
    for pairing in pairings:
        candidates = candidate_pairings.get(pairing.vehicle_id, [])
        if not candidates:
            continue
        window_start, window_end = _pairing_window_seconds(pairing, driver_by_id, vehicle_by_id)
        bounds = {
            trip_id: _candidate_bounds(trip_by_id[trip_id], window_start, window_end, None)
            for trip_id in candidates
        }
        for trip_id in candidates:
            # Own legs are resolved for every candidate (their failures are part of the
            # reported exception content), so they are always prefetched.
            trip = trip_by_id[trip_id]
            pairs.add((trip.pickup_location, trip.dropoff_location))
        if reduce:
            candidates = [t for t in candidates if bounds[t].feasible]

        for trip_id in candidates:
            trip = trip_by_id[trip_id]
            pairs.add((pairing.start_location, trip.pickup_location))
            if pairing.end_location is not None:
                pairs.add((trip.dropoff_location, pairing.end_location))

        for trip_a_id in candidates:
            trip_a = trip_by_id[trip_a_id]
            for trip_b_id in candidates:
                if trip_a_id == trip_b_id:
                    continue
                if reduce and not _between_arc_possible(bounds[trip_a_id], bounds[trip_b_id], 0):
                    continue
                trip_b = trip_by_id[trip_b_id]
                pairs.add((trip_a.dropoff_location, trip_b.pickup_location))

    return pairs


def _precompute_travel_arcs(
    trip_by_id: dict[TripId, Trip],
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    travel_time_provider: TravelTimeProvider,
    exceptions_by_trip: dict[TripId, list[ConstraintViolation]],
    diagnostics: SolveDiagnostics,
) -> tuple[dict[VehicleId, _PairingArcs], set[TripId]]:
    """Resolve travel legs and build each pairing's arc set, applying the provably safe
    reductions R0-R4 (each removes only candidates/arcs no HC-valid solution of the model can
    use; see _CandidateBounds, _between_arc_possible and docs/STRESS_TEST_MATRIX.md).

    Returns the arcs and the set of trip ids removed from a pairing purely by time bounds
    (R0/R4); those trips count as "modeled" for exception reporting so the result is identical
    to the unreduced model, where the solver itself would have found them infeasible.
    """
    reduce = not _TEST_ONLY_DISABLE_MODEL_REDUCTION
    if isinstance(travel_time_provider, BatchTravelTimeProvider):
        travel_time_provider.prefetch(
            _enumerate_travel_pairs(
                trip_by_id, pairings, candidate_pairings, driver_by_id, vehicle_by_id
            )
        )

    def pruned(rule: str) -> None:
        diagnostics.pruned[rule] = diagnostics.pruned.get(rule, 0) + 1

    # Own legs first, once per trip (identical across pairings).
    own_leg_cache: dict[TripId, int | None] = {}
    for pairing in pairings:
        for trip_id in candidate_pairings.get(pairing.vehicle_id, []):
            if trip_id in own_leg_cache:
                continue
            trip = trip_by_id[trip_id]
            diagnostics.travel_lookups += 1
            own_leg_cache[trip_id] = _resolve_duration(
                trip.pickup_location,
                trip.dropoff_location,
                travel_time_provider,
                trip,
                exceptions_by_trip,
            )

    arcs_by_pairing: dict[VehicleId, _PairingArcs] = {}
    time_infeasible: set[TripId] = set()

    for pairing in pairings:
        candidates = candidate_pairings.get(pairing.vehicle_id, [])
        if not candidates:
            continue
        arcs = _PairingArcs()
        arcs_by_pairing[pairing.vehicle_id] = arcs
        window_start, window_end = _pairing_window_seconds(pairing, driver_by_id, vehicle_by_id)

        bounds: dict[TripId, _CandidateBounds] = {}
        for trip_id in candidates:
            trip = trip_by_id[trip_id]
            own_duration = own_leg_cache[trip_id]
            if own_duration is None:
                continue
            candidate = _candidate_bounds(trip, window_start, window_end, own_duration)
            if reduce and not candidate.feasible:
                # R0: no whole-second pickup/dropoff instant satisfies the model's own bounds
                # on this pairing, so assign[trip, pairing] could never be true.
                pruned("R0_candidate_window")
                time_infeasible.add(trip_id)
                continue
            arcs.own[trip_id] = own_duration
            bounds[trip_id] = candidate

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
                if reduce and window_start + depot_out_duration > candidate.pickup_hi:
                    # R1: as first trip, pickup >= window_start + depot_out contradicts
                    # pickup <= pickup_hi.
                    pruned("R1_depot_out")
                else:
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
                    if reduce and candidate.dropoff_lo + depot_in_duration > window_end:
                        # R2: as last trip, dropoff + depot_in <= window_end contradicts
                        # dropoff >= dropoff_lo.
                        pruned("R2_depot_in")
                    else:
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
                if reduce and not _between_arc_possible(bounds[trip_a_id], bounds[trip_b_id], 0):
                    # R3' (own-leg-free form of R3, travel >= 0): never worth a travel lookup.
                    pruned("R3_between_before_travel")
                    continue
                diagnostics.travel_lookups += 1
                duration = _resolve_duration(
                    trip_a.dropoff_location,
                    trip_b.pickup_location,
                    travel_time_provider,
                    trip_b,
                    exceptions_by_trip,
                )
                if duration is None:
                    continue
                if reduce and not _between_arc_possible(
                    bounds[trip_a_id], bounds[trip_b_id], duration
                ):
                    # R3: pickup_b >= dropoff_a + travel contradicts the two bounds.
                    pruned("R3_between")
                    continue
                arcs.between[key] = duration
                diagnostics.between_arcs_kept += 1

        if reduce:
            time_infeasible |= _drop_unreachable_candidates(pairing, arcs, pruned)

    return arcs_by_pairing, time_infeasible


def _drop_unreachable_candidates(
    pairing: DriverVehiclePairing,
    arcs: _PairingArcs,
    pruned: Callable[[str], None],
) -> set[TripId]:
    """R4: AddCircuit can only visit a node with one incoming and one outgoing arc. A candidate
    with no depot_out and no incoming between-arc, or (when an end_location is set) no depot_in
    and no outgoing between-arc, can therefore never be assigned on this pairing. Removing it
    removes its arcs, which may strand others, so iterate to a fixpoint."""
    dropped: set[TripId] = set()
    changed = True
    while changed:
        changed = False
        for trip_id in list(arcs.own):
            has_in = trip_id in arcs.depot_out or any(b == trip_id for _a, b in arcs.between)
            has_out = (
                pairing.end_location is None
                or trip_id in arcs.depot_in
                or any(a == trip_id for a, _b in arcs.between)
            )
            if has_in and has_out:
                continue
            del arcs.own[trip_id]
            arcs.depot_out.pop(trip_id, None)
            arcs.depot_in.pop(trip_id, None)
            for key in [k for k in arcs.between if trip_id in k]:
                del arcs.between[key]
            dropped.add(trip_id)
            pruned("R4_unreachable_candidate")
            changed = True
    return dropped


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
    if not _TEST_ONLY_DISABLE_MODEL_REDUCTION:
        _add_symmetry_breaking(
            model,
            pairings,
            candidate_pairings,
            arcs_by_pairing,
            driver_by_id,
            vehicle_by_id,
            assign,
            diagnostics,
        )

    diagnostics.assignment_variables = len(assign)
    diagnostics.cp_variables = len(model.proto.variables)
    diagnostics.cp_constraints = len(model.proto.constraints)
    diagnostics.mutual_pair_ratio = _mutual_pair_ratio(
        pairings, candidate_pairings, arcs_by_pairing
    )
    profile = select_solver_profile(diagnostics.mutual_pair_ratio)
    diagnostics.solver_profile = profile.name
    diagnostics.build_seconds = time.perf_counter() - build_started

    solver = cp_model.CpSolver()
    # Every parameter stated explicitly (see SolverProfile); nothing else is set, so any other
    # CP-SAT parameter is the OR-Tools default of the pinned version.
    solver.parameters.num_search_workers = profile.num_search_workers
    solver.parameters.linearization_level = profile.linearization_level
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


def _mutual_pair_ratio(
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
    arcs_by_pairing: dict[VehicleId, _PairingArcs],
) -> float:
    """Share of unordered candidate pairs {a, b} on one pairing that keep BOTH between-arcs
    (a -> b and b -> a) after reduction, summed over pairings. Near 0 when time windows order the
    candidates (spread-out days, full-day DARP windows); large on a dense same-window day, where
    it measures how many route orders the count objective's bound has to exclude. Counted on the
    arcs the model is actually built from, so it is a function of the normalized request and the
    provider's estimates only. 0.0 when no pairing has two candidates."""
    mutual = 0
    total = 0
    for pairing in pairings:
        arcs = arcs_by_pairing.get(pairing.vehicle_id)
        if arcs is None:
            continue
        candidates = [t for t in candidate_pairings[pairing.vehicle_id] if t in arcs.own]
        n = len(candidates)
        total += n * (n - 1) // 2
        for i in range(n):
            for j in range(i + 1, n):
                a, b = candidates[i], candidates[j]
                if (a, b) in arcs.between and (b, a) in arcs.between:
                    mutual += 1
    return mutual / total if total else 0.0


def _pairing_signature(
    pairing: DriverVehiclePairing,
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
) -> tuple[object, ...]:
    """Every attribute of a pairing the approved scheduling contract can observe (HC1-HC13
    and the model's windows), excluding only the identifiers. Two pairings with equal
    signatures AND equal resolved arcs are interchangeable in every solution."""
    driver = driver_by_id[pairing.driver_id]
    vehicle = vehicle_by_id[pairing.vehicle_id]
    return (
        vehicle.vehicle_type,
        vehicle.seat_capacity,
        vehicle.wheelchair_capacity,
        vehicle.availability_window.start,
        vehicle.availability_window.end,
        driver.shift.start,
        driver.shift.end,
        frozenset(driver.qualifications),
        frozenset(driver.qualified_vehicle_types),
        pairing.start_location,
        pairing.end_location,
    )


def _add_symmetry_breaking(
    model: cp_model.CpModel,
    pairings: list[DriverVehiclePairing],
    candidate_pairings: dict[VehicleId, list[TripId]],
    arcs_by_pairing: dict[VehicleId, _PairingArcs],
    driver_by_id: dict[DriverId, Driver],
    vehicle_by_id: dict[VehicleId, Vehicle],
    assign: dict[tuple[TripId, VehicleId], cp_model.IntVar],
    diagnostics: SolveDiagnostics,
) -> None:
    """Value-symmetry breaking over groups of interchangeable pairings.

    Two pairings are interchangeable only when their contract-visible attributes are identical
    (_pairing_signature) and their resolved arc sets (own, depot_out, depot_in, between) are
    identical, so every trip has exactly the same constraints on either. For each group, taken
    in request order p_0, p_1, ..., the constraint is: the lowest-index candidate trip assigned
    to p_j (j > 0) is strictly greater than the lowest-index trip assigned to p_{j-1}, encoded
    as  assign[t_i, p_j]  =>  OR_{k < i} assign[t_k, p_{j-1}]. An empty p_j then implies nothing,
    a used p_j implies a used p_{j-1}.

    Safety: given any feasible solution, permuting the trip sets (with their times) among the
    group's pairings so that the sets are ordered by their smallest trip index (empty sets
    last) is again feasible with identical SO1 count and SO2 lateness, because every constraint
    and both objectives are identical across interchangeable pairings. That permutation
    satisfies the clauses, so an optimum with the same objective value always survives; the
    feasible set of the contract itself is unchanged. Which of several equal optima the solver
    returns may change -- a tie-break effect, never a feasibility or objective effect.
    """
    groups: dict[tuple[object, ...], list[DriverVehiclePairing]] = {}
    for pairing in pairings:
        if pairing.vehicle_id not in arcs_by_pairing:
            continue
        groups.setdefault(_pairing_signature(pairing, driver_by_id, vehicle_by_id), []).append(
            pairing
        )

    for members in groups.values():
        if len(members) < 2:
            continue
        # Split the signature group by exact arc equality: only pairings whose resolved arcs are
        # identical are interchangeable (a partial provider failure can differ per pairing).
        runs: list[list[DriverVehiclePairing]] = []
        for pairing in members:
            arcs = arcs_by_pairing[pairing.vehicle_id]
            for run in runs:
                first = arcs_by_pairing[run[0].vehicle_id]
                if (
                    first.own == arcs.own
                    and first.depot_out == arcs.depot_out
                    and first.depot_in == arcs.depot_in
                    and first.between == arcs.between
                ):
                    run.append(pairing)
                    break
            else:
                runs.append([pairing])
        for run in runs:
            if len(run) < 2:
                continue
            diagnostics.symmetry_groups += 1
            trips = [
                t for t in candidate_pairings[run[0].vehicle_id] if (t, run[0].vehicle_id) in assign
            ]
            for previous, current in zip(run, run[1:], strict=False):
                for index, trip_id in enumerate(trips):
                    literal = assign[(trip_id, current.vehicle_id)]
                    earlier = [assign[(trips[k], previous.vehicle_id)] for k in range(index)]
                    model.add_bool_or([*earlier, literal.Not()])
                    diagnostics.symmetry_constraints += 1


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
