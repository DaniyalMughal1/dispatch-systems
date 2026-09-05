"""Travel-provider failure paths: missing pairs, an entirely unavailable provider, asymmetric
roads, identical locations, extreme legs. Every one of these must end in a structured
`travel_estimate_unavailable` reason or a correct schedule -- never a fabricated estimate.
DISPATCH_TEST_ONLY.

Stateful failure injection (a provider that dies after N calls, a non-contract exception such
as a transport timeout, prefetch-order shuffles, cache hit/miss accounting, fresh hash seeds)
lives in tests/corpus/test_provider_failures.py because those need per-call control the generic
runner cannot express.
"""

from dispatch_api.explanations import UnscheduledReasonCode as R
from dispatch_api.models import TripId

from ..builders import Fleet, Plane, at, instant_window, request, trip, window
from ..providers import MatrixTravelTimeProvider
from ..scenario import Category, Expectation, Scenario
from ._common import CONTENTION, matrix, one_pairing, provenance

UNAVAILABLE = frozenset({R.TRAVEL_ESTIMATE_UNAVAILABLE})


def own_leg_unavailable() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    provider = matrix({(depot, p): 300}, unavailable_pairs=frozenset({(p, d)}))
    return Scenario(
        name="provider/own_leg_unavailable",
        category=Category.CONTRACT,
        purpose="The trip's own pickup->dropoff leg cannot be routed: explicit reason, no guess.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("own_leg_unavailable"),
        challenges=frozenset({"PROVIDER_FAILURE", "HC12", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}), reason_codes={TripId("t"): UNAVAILABLE}
        ),
    )


def one_between_leg_unavailable_other_order_works() -> Scenario:
    """Two trips with wide windows; the leg d1 -> p2 is unroutable but p... d2 -> p1 is fine, so
    the order (t2, t1) serves both. No trip may be dropped and no unavailable reason may leak."""
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p1, d1 = plane.loc(1, 0, "p1"), plane.loc(2, 0, "d1")
    p2, d2 = plane.loc(3, 0, "p2"), plane.loc(4, 0, "d2")
    t1 = trip("t1", p1, d1, window(at(8), at(12)))
    t2 = trip("t2", p2, d2, window(at(8), at(12)))
    provider = matrix(
        {(depot, p1): 300, (depot, p2): 300, (p1, d1): 600, (p2, d2): 600, (d2, p1): 300},
        symmetric=False,
        default_seconds=600,
        unavailable_pairs=frozenset({(d1, p2)}),
    )
    return Scenario(
        name="provider/one_between_leg_unavailable_other_order_works",
        category=Category.CONTRACT,
        purpose="A single missing between-leg only forbids one order, not the trips.",
        request=request([t1, t2], fleet),
        travel_time_provider=provider,
        provenance=provenance("one_between_leg_unavailable_other_order_works"),
        challenges=frozenset({"PROVIDER_FAILURE", "HC9"}),
        expect=Expectation(scheduled=frozenset({TripId("t1"), TripId("t2")})),
    )


def depot_leg_unavailable_trip_lost_to_contention_reports_contention() -> Scenario:
    """Pairing B's depot cannot reach anything (its start is unroutable), so every trip is
    effectively served by pairing A alone. Two pinned 9:00 trips then compete for A: the loser
    lost to contention and must say so. The unroutable depot on B is a true fact about the
    loser's options too, so a travel_estimate_unavailable reason naming depot-b may accompany
    the contention reason -- but it must never be the only reason."""
    plane = Plane()
    fleet = Fleet()
    depot_a = plane.loc(0, 0, "depot-a")
    depot_b = plane.loc(0, 5, "depot-b (unroutable)")
    fleet.add("a", depot_a)
    fleet.add("b", depot_b)
    t1 = trip("t1", plane.loc(1, 0, "p1"), plane.loc(2, 0, "d1"), instant_window(at(9)))
    t2 = trip("t2", plane.loc(-1, 0, "p2"), plane.loc(-2, 0, "d2"), instant_window(at(9)))
    provider = plane.provider(unavailable_locations=frozenset({depot_b}))
    return Scenario(
        name="provider/depot_leg_unavailable_loser_reports_contention",
        category=Category.CONTRACT,
        purpose="An unroutable depot on one pairing must not masquerade as the loser's reason.",
        request=request([t1, t2], fleet),
        travel_time_provider=provider,
        provenance=provenance("depot_leg_unavailable_loser_reports_contention"),
        challenges=frozenset({"PROVIDER_FAILURE", "EXPLANATION", "SO1"}),
        expect=Expectation(min_scheduled=1, max_scheduled=1, every_unscheduled_has=CONTENTION),
        checks=(_unavailable_reasons_name_only_depot_b,),
    )


def _unavailable_reasons_name_only_depot_b(request_: object, result: object) -> None:
    from dispatch_api.models import ConstraintType, SchedulingRequest, SchedulingResult

    assert isinstance(request_, SchedulingRequest) and isinstance(result, SchedulingResult)
    for exception in result.exceptions:
        for violation in exception.violated_constraints:
            if violation.constraint_type is ConstraintType.TRAVEL_ESTIMATE_UNAVAILABLE:
                assert "depot-b" in violation.message, violation.message


def entire_provider_unavailable() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    trips = [
        trip(f"t{i}", plane.loc(i, 0, f"p{i}"), plane.loc(i, 1, f"d{i}"), window(at(8), at(9)))
        for i in range(1, 4)
    ]
    provider = MatrixTravelTimeProvider({})  # every pair unknown
    return Scenario(
        name="provider/entire_provider_unavailable",
        category=Category.CONTRACT,
        purpose="No estimate for anything: every trip unscheduled with the explicit reason.",
        request=request(trips, fleet),
        travel_time_provider=provider,
        provenance=provenance("entire_provider_unavailable"),
        challenges=frozenset({"PROVIDER_FAILURE", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t1"), TripId("t2"), TripId("t3")}),
            reason_codes={TripId(f"t{i}"): UNAVAILABLE for i in range(1, 4)},
        ),
    )


def asymmetric_roads_cheap_direction_needed() -> Scenario:
    """d1 -> p2 takes 60s but p2 -> d1 takes 6000s. Windows force order t1 then t2 with only
    120s between them; only the cheap direction makes that feasible."""
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p1, d1 = plane.loc(1, 0, "p1"), plane.loc(2, 0, "d1")
    p2, d2 = plane.loc(3, 0, "p2"), plane.loc(4, 0, "d2")
    t1 = trip("t1", p1, d1, instant_window(at(8)), dropoff_window=instant_window(at(8, 10)))
    t2 = trip("t2", p2, d2, instant_window(at(8, 12)))
    provider = matrix(
        {(depot, p1): 300, (p1, d1): 600, (p2, d2): 600, (d1, p2): 60, (p2, d1): 6000},
        symmetric=False,
        default_seconds=6000,
    )
    return Scenario(
        name="provider/asymmetric_roads_cheap_direction",
        category=Category.CONTRACT,
        purpose="Asymmetric travel: the schedule relies on the 60s direction, not the 6000s one.",
        request=request([t1, t2], fleet),
        travel_time_provider=provider,
        provenance=provenance("asymmetric_roads_cheap_direction"),
        challenges=frozenset({"PROVIDER_FAILURE", "HC9", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t1"), TripId("t2")})),
    )


def asymmetric_roads_expensive_direction_blocks() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p1, d1 = plane.loc(1, 0, "p1"), plane.loc(2, 0, "d1")
    p2, d2 = plane.loc(3, 0, "p2"), plane.loc(4, 0, "d2")
    t1 = trip("t1", p1, d1, instant_window(at(8)), dropoff_window=instant_window(at(8, 10)))
    t2 = trip("t2", p2, d2, instant_window(at(8, 12)))
    provider = matrix(
        {(depot, p1): 300, (p1, d1): 600, (p2, d2): 600, (d1, p2): 6000, (p2, d1): 60},
        symmetric=False,
        default_seconds=6000,
    )
    return Scenario(
        name="provider/asymmetric_roads_expensive_direction",
        category=Category.CONTRACT,
        purpose="Mirror of the cheap-direction case: the needed direction is the slow one.",
        request=request([t1, t2], fleet),
        travel_time_provider=provider,
        provenance=provenance("asymmetric_roads_expensive_direction"),
        challenges=frozenset({"PROVIDER_FAILURE", "HC9", "NUMERICAL", "SO1"}),
        expect=Expectation(min_scheduled=1, max_scheduled=1, every_unscheduled_has=CONTENTION),
    )


def three_trips_all_at_one_location() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    x = plane.loc(2, 2, "x")
    trips = [trip(f"t{i}", x, x, window(at(8), at(9))) for i in range(3)]
    provider = matrix({(depot, x): 300, (x, x): 0})
    return Scenario(
        name="provider/three_identity_trips_same_location",
        category=Category.CONTRACT,
        purpose="Every leg among the trips is the same duplicate pair with a 0s estimate.",
        request=request(trips, fleet),
        travel_time_provider=provider,
        provenance=provenance("three_identity_trips_same_location"),
        challenges=frozenset({"PROVIDER_FAILURE", "HC9", "HC12", "TIE_BREAK"}),
        expect=Expectation(scheduled=frozenset({TripId("t0"), TripId("t1"), TripId("t2")})),
    )


def one_second_leg() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(1.001, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    provider = matrix({(depot, p): 300, (p, d): 1})
    return Scenario(
        name="provider/one_second_leg",
        category=Category.CONTRACT,
        purpose="An extremely short but non-zero estimate.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("one_second_leg"),
        challenges=frozenset({"HC12", "NUMERICAL"}),
        expect=Expectation(scheduled=frozenset({TripId("t")})),
    )


def two_day_leg() -> Scenario:
    plane = Plane()
    fleet, depot = one_pairing(plane)
    p, d = plane.loc(1, 0, "p"), plane.loc(2000, 0, "d")
    t = trip("t", p, d, window(at(8), at(9)))
    provider = matrix({(depot, p): 300, (p, d): 48 * 3600})
    return Scenario(
        name="provider/two_day_leg",
        category=Category.CONTRACT,
        purpose="A 48-hour estimate is handled as any other infeasible leg, without overflow.",
        request=request([t], fleet),
        travel_time_provider=provider,
        provenance=provenance("two_day_leg"),
        challenges=frozenset({"HC11", "NUMERICAL", "EXPLANATION"}),
        expect=Expectation(
            unscheduled=frozenset({TripId("t")}),
            reason_codes={TripId("t"): frozenset({R.NO_FEASIBLE_PAIRING})},
        ),
    )


SCENARIOS = [
    own_leg_unavailable,
    one_between_leg_unavailable_other_order_works,
    depot_leg_unavailable_trip_lost_to_contention_reports_contention,
    entire_provider_unavailable,
    asymmetric_roads_cheap_direction_needed,
    asymmetric_roads_expensive_direction_blocks,
    three_trips_all_at_one_location,
    one_second_leg,
    two_day_leg,
]
