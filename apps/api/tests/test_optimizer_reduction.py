"""Arc-level boundary tests for the model reduction (docs/STRESS_TEST_MATRIX.md, dense-demand
stage). Each pruning rule is pinned at threshold - 1 / threshold / threshold + 1 through the
optimizer's diagnostics, and symmetry breaking is proven NOT to apply when two pairings differ by
exactly one contract-visible property.

These complement the corpus contract fixtures, which pin the same thresholds end to end
(schedule -> validator -> explanations); here the assertion is on the model itself.
"""

from dispatch_api import optimizer
from dispatch_api.models import DriverQualification, Location, SchedulingRequest
from dispatch_api.travel import TravelTimeProvider
from sample_data.corpus.builders import (
    AMBULATORY,
    WHEELCHAIR,
    Fleet,
    Plane,
    at,
    instant_window,
    request,
    trip,
    window,
)
from sample_data.corpus.providers import (
    CountingFailureProvider,
    MatrixTravelTimeProvider,
    PlanePoint,
)


def _diag(req: SchedulingRequest, provider: TravelTimeProvider) -> optimizer.SolveDiagnostics:
    optimizer.schedule(req, provider)
    d = optimizer._LAST_DIAGNOSTICS
    assert d is not None
    return d


def _matrix(seconds: dict[tuple[object, object], int]) -> MatrixTravelTimeProvider:
    return MatrixTravelTimeProvider.from_seconds(
        seconds,  # type: ignore[arg-type]
        symmetric=True,
        default_seconds=600,
    )


# --- R3: between arc a -> b needs dropoff_lo(a) + travel <= pickup_hi(b) -------------------


def _r3_case(travel_seconds: int) -> optimizer.SolveDiagnostics:
    """a: pickup pinned 8:00, own 600 s -> dropoff_lo = 8:09:00 (HC12 band); b: window ends
    8:19:00 -> pickup_hi = 8:19:00. Threshold travel = 600 s."""
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("a", depot)
    pa, da = plane.loc(1, 0, "pa"), plane.loc(2, 0, "da")
    pb, db = plane.loc(3, 0, "pb"), plane.loc(4, 0, "db")
    ta = trip("a", pa, da, instant_window(at(8)))
    tb = trip("b", pb, db, window(at(8), at(8, 19)))
    provider = _matrix(
        {(depot, pa): 60, (depot, pb): 60, (pa, da): 600, (pb, db): 600, (da, pb): travel_seconds}
    )
    return _diag(request([ta, tb], fleet), provider)


def test_r3_keeps_the_arc_at_threshold_minus_one_and_at_threshold() -> None:
    for travel in (599, 600):
        d = _r3_case(travel)
        assert d.pruned.get("R3_between", 0) == 0, (travel, d.pruned)


def test_r3_prunes_the_arc_at_threshold_plus_one() -> None:
    d = _r3_case(601)
    assert d.pruned.get("R3_between", 0) == 1, d.pruned
    # The reverse arc b -> a is impossible regardless (a's pickup is pinned at 8:00), and it is
    # caught without a travel lookup by the own-leg-free pre-check.
    assert d.pruned.get("R3_between_before_travel", 0) == 1, d.pruned


def test_r3_pre_check_never_requests_travel_for_an_impossible_order() -> None:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("a", depot)
    morning = trip("m", plane.loc(1, 0, "mp"), plane.loc(2, 0, "md"), window(at(8), at(9)))
    afternoon = trip("n", plane.loc(3, 0, "np"), plane.loc(4, 0, "nd"), window(at(15), at(16)))
    provider = _matrix({})
    _diag(request([morning, afternoon], fleet), provider)
    assert (afternoon.dropoff_location, morning.pickup_location) not in provider.calls
    assert (morning.dropoff_location, afternoon.pickup_location) in provider.calls


# --- R1: depot_out needs window_start + depot_out <= pickup_hi -----------------------------


def _r1_case(depot_out_seconds: int) -> optimizer.SolveDiagnostics:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("a", depot, shift=window(at(7), at(20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))  # pickup_hi = 9:00; threshold = 7200 s
    return _diag(request([t], fleet), _matrix({(depot, p): depot_out_seconds, (p, d): 600}))


def test_r1_depot_out_boundary() -> None:
    assert _r1_case(7199).pruned.get("R1_depot_out", 0) == 0
    assert _r1_case(7200).pruned.get("R1_depot_out", 0) == 0
    d = _r1_case(7201)
    assert d.pruned.get("R1_depot_out", 0) == 1
    assert d.pruned.get("R4_unreachable_candidate", 0) == 1  # nothing can reach it any more


# --- R2: depot_in needs dropoff_lo + depot_in <= window_end --------------------------------


def _r2_case(depot_in_seconds: int) -> optimizer.SolveDiagnostics:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("a", depot, end=depot, shift=window(at(6), at(8, 20)))
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, instant_window(at(8)))  # dropoff_lo = 8:09:00; window_end 8:20 -> 660 s
    return _diag(
        request([t], fleet), _matrix({(depot, p): 60, (p, d): 600, (d, depot): depot_in_seconds})
    )


def test_r2_depot_in_boundary() -> None:
    assert _r2_case(659).pruned.get("R2_depot_in", 0) == 0
    assert _r2_case(660).pruned.get("R2_depot_in", 0) == 0
    d = _r2_case(661)
    assert d.pruned.get("R2_depot_in", 0) == 1
    assert d.pruned.get("R4_unreachable_candidate", 0) == 1


# --- R0: candidate window on a pairing ------------------------------------------------------


def test_r0_removes_a_candidate_whose_window_misses_the_pairing_entirely() -> None:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("am", depot, shift=window(at(6), at(12)))
    fleet.add("pm", depot, shift=window(at(13), at(20)))
    t = trip("t", plane.loc(1, 0, "p"), plane.loc(2, 0, "d"), window(at(8), at(9)))
    d = _diag(request([t], fleet), plane.provider())
    assert d.pruned.get("R0_candidate_window", 0) == 1
    assert d.assignment_variables == 1


def test_r0_one_second_inside_the_pairing_window_is_kept() -> None:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("pm", depot, shift=window(at(9), at(20)))
    p, d_ = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    inside = trip("t", p, d_, window(at(8), at(9)))  # 9:00:00 is inside both
    d = _diag(request([inside], fleet), _matrix({(depot, p): 0, (p, d_): 600}))
    assert d.pruned.get("R0_candidate_window", 0) == 0
    outside = trip("t", p, d_, window(at(8), at(8, 59, 59)))
    d = _diag(request([outside], fleet), _matrix({(depot, p): 0, (p, d_): 600}))
    assert d.pruned.get("R0_candidate_window", 0) == 1


# --- symmetry breaking applies only to truly interchangeable pairings ----------------------


def _twins(**second: object) -> tuple[SchedulingRequest, Plane]:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    base: dict[str, object] = dict(
        end=depot,
        vehicle_type=WHEELCHAIR,
        seats=4,
        wheelchair_capacity=1,
        availability=window(at(6), at(20)),
        shift=window(at(6), at(20)),
        qualifications=frozenset({DriverQualification.WHEELCHAIR_SERVICE}),
        vehicle_types=frozenset({WHEELCHAIR, AMBULATORY}),
    )
    fleet.add("one", depot, **base)  # type: ignore[arg-type]
    second_start = second.pop("start", depot)
    assert isinstance(second_start, Location)
    fleet.add("two", second_start, **{**base, **second})  # type: ignore[arg-type]
    trips = [
        trip(
            f"t{i}",
            plane.loc(1 + i, 0, f"p{i}"),
            plane.loc(1 + i, 1, f"d{i}"),
            window(at(8 + i), at(9 + i)),
            wheelchair=1,
            vehicle_type=WHEELCHAIR,
        )
        for i in range(3)
    ]
    return request(trips, fleet), plane


def _symmetry_groups(case: tuple[SchedulingRequest, Plane]) -> int:
    req, plane = case
    return _diag(req, plane.provider()).symmetry_groups


def test_identical_pairings_form_one_symmetry_group() -> None:
    assert _symmetry_groups(_twins()) == 1


def test_symmetry_does_not_apply_when_wheelchair_capacity_differs() -> None:
    assert _symmetry_groups(_twins(wheelchair_capacity=2)) == 0


def test_symmetry_does_not_apply_when_seat_capacity_differs() -> None:
    assert _symmetry_groups(_twins(seats=5)) == 0


def test_symmetry_does_not_apply_when_driver_qualification_differs() -> None:
    assert _symmetry_groups(_twins(qualifications=frozenset())) == 0


def test_symmetry_does_not_apply_when_qualified_vehicle_types_differ() -> None:
    assert _symmetry_groups(_twins(vehicle_types=frozenset({WHEELCHAIR}))) == 0


def test_symmetry_does_not_apply_when_availability_differs_by_one_second() -> None:
    assert _symmetry_groups(_twins(availability=window(at(6), at(19, 59, 59)))) == 0


def test_symmetry_does_not_apply_when_shift_differs_by_one_second() -> None:
    assert _symmetry_groups(_twins(shift=window(at(6, 0, 1), at(20)))) == 0


def test_symmetry_does_not_apply_when_vehicle_type_differs() -> None:
    assert _symmetry_groups(_twins(vehicle_type=AMBULATORY)) == 0


def test_symmetry_does_not_apply_when_start_location_differs() -> None:
    other = Plane().loc(0.5, 0, "other depot")
    req, plane = _twins(start=other)
    plane.points[other] = PlanePoint(0.5, 0)
    assert _diag(req, plane.provider()).symmetry_groups == 0


def test_symmetry_does_not_apply_when_end_location_differs() -> None:
    assert _symmetry_groups(_twins(end=None)) == 0


def test_symmetry_does_not_apply_when_a_resolved_arc_differs_between_twins() -> None:
    """Attributes identical, but a stateful provider fails exactly the second pairing's
    depot-out lookup for the first trip: the resolved arc sets differ, so the pairings are not
    interchangeable and no symmetry group may form."""
    req, plane = _twins()
    recording = plane.provider()
    _diag(req, recording)
    depot = req.pairings[0].start_location
    first_pickup = req.trips[0].pickup_location
    indices = [i for i, pair in enumerate(recording.calls) if pair == (depot, first_pickup)]
    assert len(indices) >= 2, "expected one depot-out lookup per pairing"
    flaky = CountingFailureProvider(plane.provider(), fail_from=indices[1], fail_to=indices[1])
    d = _diag(req, flaky)
    assert d.symmetry_groups == 0


def test_symmetry_breaking_preserves_the_optimum_on_a_tie_break_torture_day() -> None:
    from sample_data.corpus.contract.contention import tie_break_torture

    scenario = tie_break_torture()
    result = optimizer.schedule(scenario.request, scenario.provider())
    d = optimizer._LAST_DIAGNOSTICS
    assert d is not None and d.symmetry_groups == 1 and d.symmetry_constraints > 0
    assert len(result.assignments) == 4
