"""Contention: SO1 under competition for pairings, dense rushes, globally infeasible days,
and deterministic tie-breaking among equal optima. DISPATCH_TEST_ONLY."""

from datetime import timedelta

from dispatch_api.models import TripId

from ..builders import WHEELCHAIR, Fleet, Plane, at, instant_window, request, trip, window
from ..scenario import Category, Expectation, Scenario
from ._common import CONTENTION, matrix, one_pairing, provenance


def two_trips_one_pairing_same_instant() -> Scenario:
    plane = Plane()
    fleet, _ = one_pairing(plane)
    a = trip("a", plane.loc(1, 0, "pa"), plane.loc(2, 0, "da"), instant_window(at(9)))
    b = trip("b", plane.loc(-1, 0, "pb"), plane.loc(-2, 0, "db"), instant_window(at(9)))
    return Scenario(
        name="contention/two_trips_one_pairing_same_instant",
        category=Category.CONTRACT,
        purpose="Two pinned 9:00 pickups, one pairing: exactly one scheduled, the other explained.",
        request=request([a, b], fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("two_trips_one_pairing_same_instant"),
        challenges=frozenset({"SO1", "HC9", "EXPLANATION", "TIE_BREAK"}),
        expect=Expectation(min_scheduled=1, max_scheduled=1, every_unscheduled_has=CONTENTION),
    )


def ten_trips_two_pairings_same_instant() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("one", depot)
    fleet.add("two", depot)
    trips = [
        trip(f"t{i:02d}", plane.loc(i, 0, f"p{i}"), plane.loc(i, 1, f"d{i}"), instant_window(at(9)))
        for i in range(1, 11)
    ]
    return Scenario(
        name="contention/ten_trips_two_pairings_same_instant",
        category=Category.CONTRACT,
        purpose="Ten pinned 9:00 pickups, two pairings: exactly two scheduled, eight explained.",
        request=request(trips, fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("ten_trips_two_pairings_same_instant"),
        challenges=frozenset({"SO1", "EXPLANATION", "TIE_BREAK", "DETERMINISM"}),
        expect=Expectation(min_scheduled=2, max_scheduled=2, every_unscheduled_has=CONTENTION),
    )


def low_value_long_trip_blocks_two_short_trips() -> Scenario:
    """One long early trip occupies the pairing from 8:00 to 12:00; two short trips at 9:00 and
    11:00 fit together but not alongside it. SO1 must take the two, never the one."""
    plane = Plane()
    fleet, depot = one_pairing(plane)
    long_p, long_d = plane.loc(1, 0, "lp"), plane.loc(100, 0, "ld")
    s1p, s1d = plane.loc(2, 0, "s1p"), plane.loc(3, 0, "s1d")
    s2p, s2d = plane.loc(4, 0, "s2p"), plane.loc(5, 0, "s2d")
    long_trip = trip("long", long_p, long_d, instant_window(at(8)))
    short_1 = trip("short-1", s1p, s1d, instant_window(at(9)))
    short_2 = trip("short-2", s2p, s2d, instant_window(at(11)))
    provider = matrix(
        {(long_p, long_d): 4 * 3600, (s1p, s1d): 600, (s2p, s2d): 600},
        default_seconds=300,
    )
    return Scenario(
        name="contention/low_value_long_trip_blocks_two_short_trips",
        category=Category.CONTRACT,
        purpose="SO1 prefers two short trips over one long trip that would block them.",
        request=request([long_trip, short_1, short_2], fleet),
        travel_time_provider=provider,
        provenance=provenance("low_value_long_trip_blocks_two_short_trips"),
        challenges=frozenset({"SO1", "HC9", "EXPLANATION"}),
        expect=Expectation(
            scheduled=frozenset({TripId("short-1"), TripId("short-2")}),
            unscheduled=frozenset({TripId("long")}),
            reason_codes={TripId("long"): CONTENTION},
        ),
    )


def _rush(name: str, purpose: str, hour: int, count: int, pairings: int) -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    for i in range(pairings):
        fleet.add(f"p{i}", depot, end=depot)
    trips = []
    for i in range(count):
        angle = i * 0.7
        px, py = 3 * (1 + (i % 4)) * _cos(angle), 3 * (1 + (i % 4)) * _sin(angle)
        pickup = plane.loc(px, py, f"p{i}")
        dropoff = plane.loc(px * 0.5, py * 0.5 + 1.5, f"d{i}")
        start = at(hour, (i * 7) % 60)
        trips.append(
            trip(
                f"t{i:02d}",
                pickup,
                dropoff,
                window(start, start.replace(minute=start.minute) + _minutes(15)),
                appointment=start + _minutes(45),
            )
        )
    return Scenario(
        name=name,
        category=Category.CONTRACT,
        purpose=purpose,
        request=request(trips, fleet),
        travel_time_provider=plane.provider(meters_per_second=8.0),
        provenance=provenance(name),
        challenges=frozenset({"SO1", "SO2", "HC9", "HC8", "HC10", "EXPLANATION"}),
        expect=Expectation(min_scheduled=pairings, every_unscheduled_has=CONTENTION),
    )


def _cos(x: float) -> float:
    import math

    return math.cos(x)


def _sin(x: float) -> float:
    import math

    return math.sin(x)


def _minutes(n: int) -> timedelta:
    return timedelta(minutes=n)


def dense_morning_rush() -> Scenario:
    return _rush(
        "contention/dense_morning_rush",
        "Twelve 15-minute windows between 7:00 and 8:00 on three pairings with appointments.",
        7,
        12,
        3,
    )


def dense_afternoon_return_rush() -> Scenario:
    return _rush(
        "contention/dense_afternoon_return_rush",
        "Twelve return-leg windows between 15:00 and 16:00 on three pairings.",
        15,
        12,
        3,
    )


def simultaneous_wheelchair_demand_spike() -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("wc-1", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    fleet.add("wc-2", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    for i in range(4):
        fleet.add(f"amb-{i}", depot)
    trips = [
        trip(
            f"wc-{i}",
            plane.loc(1 + i, 0, f"p{i}"),
            plane.loc(1 + i, 0.5, f"d{i}"),
            instant_window(at(10)),
            wheelchair=1,
            vehicle_type=WHEELCHAIR,
        )
        for i in range(6)
    ]
    return Scenario(
        name="contention/simultaneous_wheelchair_demand_spike",
        category=Category.CONTRACT,
        purpose="Six 10:00 wheelchair trips, two accessible vehicles, four idle ambulatory vans.",
        request=request(trips, fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("simultaneous_wheelchair_demand_spike"),
        challenges=frozenset({"HC2", "HC3", "SO1", "EXPLANATION"}),
        expect=Expectation(min_scheduled=2, max_scheduled=2, every_unscheduled_has=CONTENTION),
    )


def individually_feasible_globally_infeasible() -> Scenario:
    """Every trip fits the pairing alone (single-trip re-solve succeeds), but the trips are
    pairwise incompatible: each pickup is pinned at 9:00 with 600s legs, so at most one can be
    served. The explanation layer must say CONTENTION, never NO_FEASIBLE_PAIRING."""
    plane = Plane()
    fleet, _ = one_pairing(plane)
    trips = [
        trip(f"t{i}", plane.loc(i, 0, f"p{i}"), plane.loc(i, 2, f"d{i}"), instant_window(at(9)))
        for i in range(1, 6)
    ]
    return Scenario(
        name="contention/individually_feasible_globally_infeasible",
        category=Category.CONTRACT,
        purpose="Five trips each feasible alone, jointly at most one: all losers say contention.",
        request=request(trips, fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("individually_feasible_globally_infeasible"),
        challenges=frozenset({"SO1", "EXPLANATION"}),
        expect=Expectation(min_scheduled=1, max_scheduled=1, every_unscheduled_has=CONTENTION),
    )


def tie_break_torture() -> Scenario:
    """Eight identical trips (same coordinates, same pinned window) on four identical pairings:
    the SO1/SO2 optimum is any 4 of 8. The runner's determinism checks prove the same four are
    chosen every time."""
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    for i in range(4):
        fleet.add(f"twin-{i}", depot, end=depot)
    p, d = plane.loc(1, 0, "p"), plane.loc(2, 0, "d")
    trips = [trip(f"same-{i}", p, d, instant_window(at(9))) for i in range(8)]
    return Scenario(
        name="contention/tie_break_torture",
        category=Category.CONTRACT,
        purpose="Eight indistinguishable trips, four indistinguishable pairings.",
        request=request(trips, fleet),
        travel_time_provider=plane.provider(),
        provenance=provenance("tie_break_torture"),
        challenges=frozenset({"SO1", "TIE_BREAK", "DETERMINISM"}),
        expect=Expectation(min_scheduled=4, max_scheduled=4, every_unscheduled_has=CONTENTION),
    )


SCENARIOS = [
    two_trips_one_pairing_same_instant,
    ten_trips_two_pairings_same_instant,
    low_value_long_trip_blocks_two_short_trips,
    dense_morning_rush,
    dense_afternoon_return_rush,
    simultaneous_wheelchair_demand_spike,
    individually_feasible_globally_infeasible,
    tie_break_torture,
]
