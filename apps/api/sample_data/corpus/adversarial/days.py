"""Adversarial operating days -- each combines three to six pressures at once. SYNTHETIC.

Every day is deterministic (fixed seed where randomness is used) and contract-valid. Expected
outcomes are stated only where they follow from a pigeonhole or static argument; everything
else is measured by the oracle runner (validator, accounting, determinism) and recorded in
docs/STRESS_TEST_MATRIX.md.
"""

from datetime import timedelta
from random import Random

from dispatch_api.explanations import UnscheduledReasonCode as R
from dispatch_api.models import Location, TripId

from ..builders import (
    AMBULATORY,
    WHEELCHAIR,
    WHEELCHAIR_SERVES_BOTH,
    Fleet,
    Plane,
    at,
    instant_window,
    request,
    trip,
    window,
)
from ..provenance import synthetic_provenance
from ..scenario import Category, Expectation, Scenario

CONTENTION = frozenset({R.GLOBAL_SCHEDULING_CONTENTION})


def _scatter(
    rng: Random, plane: Plane, label: str, radius_km: float, centre: tuple[float, float] = (0, 0)
) -> Location:
    return plane.loc(
        round(centre[0] + rng.uniform(-radius_km, radius_km), 4),
        round(centre[1] + rng.uniform(-radius_km, radius_km), 4),
        label,
    )


def _day(
    name: str,
    purpose: str,
    req: object,
    provider: object,
    challenges: set[str],
    expect: Expectation,
) -> Scenario:
    from dispatch_api.models import SchedulingRequest

    assert isinstance(req, SchedulingRequest)
    return Scenario(
        name=f"adversarial/{name}",
        category=Category.ADVERSARIAL,
        purpose=purpose,
        request=req,
        travel_time_provider=provider,  # type: ignore[arg-type]
        provenance=synthetic_provenance(f"adversarial/{name}"),
        challenges=frozenset(challenges),
        expect=expect,
    )


def accessible_rush() -> Scenario:
    """Wheelchair spike + limited accessible vehicles + one qualified driver absent + tight
    appointment windows + a long first deadhead for the only remaining accessible pairing."""
    rng = Random("accessible_rush")
    plane = Plane()
    fleet = Fleet()
    far_depot = plane.loc(-20, 0, "far depot")
    near_depot = plane.loc(0, 0, "near depot")
    # Only accessible vehicle with a qualified driver starts 20 km away.
    fleet.add("wc-far", far_depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    # Accessible vehicle nearby, but its driver lacks wheelchair_service today.
    fleet.add(
        "wc-unqualified",
        near_depot,
        vehicle_type=WHEELCHAIR,
        wheelchair_capacity=1,
        qualifications=frozenset(),
        vehicle_types=frozenset({WHEELCHAIR, AMBULATORY}),
    )
    for i in range(3):
        fleet.add(f"amb-{i}", near_depot)
    trips = []
    for i in range(8):
        start = at(7, 30) + timedelta(minutes=5 * i)
        trips.append(
            trip(
                f"wc-{i}",
                _scatter(rng, plane, f"wp{i}", 2.0),
                _scatter(rng, plane, f"wd{i}", 2.0),
                window(start, start + timedelta(minutes=10)),
                wheelchair=1,
                vehicle_type=WHEELCHAIR,
                appointment=start + timedelta(minutes=30),
                dwell_minutes=5,
            )
        )
    for i in range(6):
        start = at(7, 40) + timedelta(minutes=7 * i)
        trips.append(
            trip(
                f"amb-{i}",
                _scatter(rng, plane, f"ap{i}", 3.0),
                _scatter(rng, plane, f"ad{i}", 3.0),
                window(start, start + timedelta(minutes=15)),
            )
        )
    return _day(
        "accessible_rush",
        "8 wheelchair trips in 40 minutes; one qualified accessible pairing 20 km away; one "
        "accessible van whose driver is unqualified; three idle ambulatory vans.",
        request(trips, fleet),
        plane.provider(),
        {"HC2", "HC3", "HC5", "HC8", "HC9", "SO1", "SO2", "EXPLANATION"},
        Expectation(min_scheduled=6, max_scheduled=14, every_unscheduled_has=CONTENTION),
    )


def morning_collapse() -> Scenario:
    """Concentrated 07:00-09:00 demand, multiple appointment times, one pairing with a late shift
    start, a distant pickup cluster, several return legs later in the day."""
    rng = Random("morning_collapse")
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("early-1", depot, end=depot, shift=window(at(6), at(18)))
    fleet.add("early-2", depot, end=depot, shift=window(at(6), at(18)))
    fleet.add("late", depot, end=depot, shift=window(at(8, 30), at(20)))
    trips = []
    for i in range(14):
        cluster = (12.0, 8.0) if i % 3 == 0 else (0.0, 0.0)
        start = at(7) + timedelta(minutes=rng.randint(0, 100))
        trips.append(
            trip(
                f"out-{i:02d}",
                _scatter(rng, plane, f"op{i}", 2.5, cluster),
                _scatter(rng, plane, f"od{i}", 2.5),
                window(start, start + timedelta(minutes=20)),
                appointment=start + timedelta(minutes=rng.choice((30, 40, 50))),
                return_trip_id=f"ret-{i:02d}" if i < 6 else None,
            )
        )
    for i in range(6):
        start = at(13) + timedelta(minutes=rng.randint(0, 120))
        outbound = trips[i]
        trips.append(
            trip(
                f"ret-{i:02d}",
                outbound.dropoff_location,
                outbound.pickup_location,
                window(start, start + timedelta(minutes=30)),
                return_trip_id=outbound.trip_id,
            )
        )
    return _day(
        "morning_collapse",
        "14 outbound trips in 07:00-08:40 with appointments, a distant cluster, a pairing that "
        "starts at 08:30, and six afternoon return legs.",
        request(trips, fleet),
        plane.provider(),
        {"SO1", "SO2", "HC8", "HC9", "HC10", "HC11", "RETURN_TRIP", "EXPLANATION"},
        Expectation(min_scheduled=6, every_unscheduled_has=CONTENTION),
    )


def fragile_optimum() -> Scenario:
    """A chain of four trips on one pairing with exactly zero slack; a second pairing can take
    exactly one of them. The base day fits all four on pairing A; the twin below moves one trip
    by one minute and forces a different optimal assignment set."""
    return _fragile(0)


def fragile_optimum_shifted_one_minute() -> Scenario:
    return _fragile(1)


def _fragile(offset_minutes: int) -> Scenario:
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("a", depot, shift=window(at(7), at(20)))
    fleet.add("b", depot, shift=window(at(7), at(20)))
    pts = [(plane.loc(i, 0, f"p{i}"), plane.loc(i + 0.6, 0, f"d{i}")) for i in range(1, 5)]
    # own legs 60 s, between legs ~40 s (0.4 km at 10 m/s): a chain 8:00, 8:02, 8:04, 8:06.
    trips = []
    for i, (p, d) in enumerate(pts):
        start = (
            at(8)
            + timedelta(minutes=2 * i)
            - (timedelta(minutes=offset_minutes) if i == 2 else timedelta())
        )
        trips.append(
            trip(
                f"t{i}",
                p,
                d,
                instant_window(start),
                dropoff_window=window(start, start + timedelta(minutes=2)),
            )
        )
    name = "fragile_optimum" if offset_minutes == 0 else "fragile_optimum_shifted_one_minute"
    return _day(
        name,
        "Four zero-slack chained trips; moving the third one minute earlier re-routes the day.",
        request(trips, fleet),
        plane.provider(),
        {"HC7", "HC9", "HC12", "SO1", "NUMERICAL"},
        Expectation(min_scheduled=4, max_scheduled=4)
        if offset_minutes == 0
        else Expectation(min_scheduled=3, max_scheduled=4),
    )


def accessibility_bottleneck() -> Scenario:
    """Plenty of seats, one wheelchair position in the whole fleet, ten wheelchair trips spread
    across the day: the position, not seats, is the limit -- but sequencing lets one van serve
    several if the windows are apart."""
    rng = Random("accessibility_bottleneck")
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("wc", depot, vehicle_type=WHEELCHAIR, seats=6, wheelchair_capacity=1)
    for i in range(4):
        fleet.add(f"amb-{i}", depot, seats=6)
    trips = []
    for i in range(10):
        start = at(8) + timedelta(minutes=50 * i)
        trips.append(
            trip(
                f"wc-{i}",
                _scatter(rng, plane, f"p{i}", 3.0),
                _scatter(rng, plane, f"d{i}", 3.0),
                window(start, start + timedelta(minutes=10)),
                passengers=2,
                wheelchair=1,
                vehicle_type=WHEELCHAIR,
                dwell_minutes=5,
            )
        )
    for i in range(6):
        start = at(8) + timedelta(minutes=45 * i)
        trips.append(
            trip(
                f"group-{i}",
                _scatter(rng, plane, f"gp{i}", 3.0),
                _scatter(rng, plane, f"gd{i}", 3.0),
                window(start, start + timedelta(minutes=20)),
                passengers=5,
            )
        )
    return _day(
        "accessibility_bottleneck",
        "Ten wheelchair trips 50 minutes apart, one wheelchair position; six 5-rider groups.",
        request(trips, fleet),
        plane.provider(),
        {"HC1", "HC2", "HC3", "HC9", "SO1", "EXPLANATION"},
        Expectation(min_scheduled=6, every_unscheduled_has=CONTENTION),
    )


def split_shift_gap() -> Scenario:
    """Morning and afternoon pairings with a 12:00-13:00 gap nobody covers; midday trips must
    all be explained as contention (they are feasible alone only if a window straddles a shift)."""
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("am", depot, shift=window(at(6), at(12)))
    fleet.add("pm", depot, shift=window(at(13), at(20)))
    trips = []
    for i in range(6):
        start = at(11, 40) + timedelta(minutes=10 * i)
        trips.append(
            trip(
                f"mid-{i}",
                plane.loc(1 + i, 0, f"p{i}"),
                plane.loc(1 + i, 1, f"d{i}"),
                window(start, start + timedelta(minutes=10)),
            )
        )
    return _day(
        "split_shift_gap",
        "Six midday trips across a fleet-wide 12:00-13:00 gap.",
        request(trips, fleet),
        plane.provider(),
        {"HC11", "HC8", "SO1", "EXPLANATION"},
        Expectation(min_scheduled=1, max_scheduled=3),
    )


def end_of_day_crunch() -> Scenario:
    """Every pairing must return to a far depot; late trips are individually fine but the
    return leg makes the last one on each pairing impossible."""
    plane = Plane()
    fleet = Fleet()
    far = plane.loc(25, 0, "far depot")
    for i in range(3):
        fleet.add(f"p{i}", far, end=far, shift=window(at(6), at(18)))
    trips = []
    for i in range(9):
        start = at(15) + timedelta(minutes=20 * i)
        trips.append(
            trip(
                f"t{i}",
                plane.loc(i, 0, f"p{i}"),
                plane.loc(i, 1, f"d{i}"),
                window(start, start + timedelta(minutes=10)),
            )
        )
    return _day(
        "end_of_day_crunch",
        "Nine late-afternoon trips; every pairing must be back at a depot 25 km away by 18:00.",
        request(trips, fleet),
        plane.provider(),
        {"HC10", "HC8", "HC9", "SO1", "EXPLANATION"},
        # t8 (17:40) cannot return 25 km by 18:00 even alone: NO_FEASIBLE_PAIRING, not contention.
        Expectation(
            min_scheduled=3,
            max_scheduled=8,
            reason_codes={TripId("t8"): frozenset({R.NO_FEASIBLE_PAIRING})},
        ),
    )


def cross_compat_squeeze() -> Scenario:
    """Under WHEELCHAIR_SERVES_BOTH, ambulatory demand could soak up the accessible van; SO1
    must still find the schedule that keeps the wheelchair trips on it."""
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("wc", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=1)
    fleet.add("amb", depot)
    trips = []
    for i in range(4):
        start = at(9) + timedelta(minutes=30 * i)
        trips.append(
            trip(
                f"wc-{i}",
                plane.loc(1, i, f"wp{i}"),
                plane.loc(1.5, i, f"wd{i}"),
                instant_window(start),
                wheelchair=1,
                vehicle_type=WHEELCHAIR,
            )
        )
        trips.append(
            trip(
                f"amb-{i}",
                plane.loc(-1, i, f"ap{i}"),
                plane.loc(-1.5, i, f"ad{i}"),
                instant_window(start),
            )
        )
    return _day(
        "cross_compat_squeeze",
        "Four wheelchair and four ambulatory trips at the same instants; the accessible van may "
        "take either kind, so the only 8/8 schedule keeps it for the chairs.",
        request(trips, fleet, compatibility=WHEELCHAIR_SERVES_BOTH),
        plane.provider(),
        {"HC3", "HC2", "SO1"},
        Expectation(min_scheduled=8, max_scheduled=8),
    )


def dwell_heavy_day() -> Scenario:
    """Long lift-loading dwell on every trip with short legs: dwell dominates the day."""
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    fleet.add("wc-1", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=2)
    fleet.add("wc-2", depot, vehicle_type=WHEELCHAIR, wheelchair_capacity=2)
    trips = []
    for i in range(12):
        start = at(8) + timedelta(minutes=25 * i)
        trips.append(
            trip(
                f"t{i}",
                plane.loc(0.5 * i, 0, f"p{i}"),
                plane.loc(0.5 * i + 0.3, 0, f"d{i}"),
                window(start, start + timedelta(minutes=10)),
                wheelchair=1,
                vehicle_type=WHEELCHAIR,
                dwell_minutes=20,
                max_ride_minutes=30,
            )
        )
    return _day(
        "dwell_heavy_day",
        "Twelve wheelchair trips with 20-minute dwell on 30-second legs and a 30-minute ride cap.",
        request(trips, fleet),
        plane.provider(),
        {"HC12", "HC13", "HC9", "SO1"},
        Expectation(min_scheduled=10, max_scheduled=12),
    )


def appointment_pileup() -> Scenario:
    """Twelve trips, one appointment instant, three pairings: SO2 must spread lateness minimally
    while SO1 keeps all twelve."""
    rng = Random("appointment_pileup")
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    for i in range(3):
        fleet.add(f"p{i}", depot)
    trips = [
        trip(
            f"t{i:02d}",
            _scatter(rng, plane, f"p{i}", 1.5),
            _scatter(rng, plane, f"d{i}", 1.5),
            window(at(8), at(10)),
            appointment=at(9),
        )
        for i in range(12)
    ]
    return _day(
        "appointment_pileup",
        "Twelve trips due at 09:00 on three pairings.",
        request(trips, fleet),
        plane.provider(),
        {"SO1", "SO2", "HC9"},
        Expectation(min_scheduled=12, max_scheduled=12),
    )


def provider_partial_outage_day() -> Scenario:
    """A realistic day where two pickup points are unroutable: only those trips may fail, and
    they must say travel_estimate_unavailable."""
    rng = Random("provider_partial_outage_day")
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    for i in range(3):
        fleet.add(f"p{i}", depot, end=depot)
    trips = []
    for i in range(12):
        start = at(8) + timedelta(minutes=40 * i)
        trips.append(
            trip(
                f"t{i:02d}",
                _scatter(rng, plane, f"p{i}", 3.0),
                _scatter(rng, plane, f"d{i}", 3.0),
                window(start, start + timedelta(minutes=30)),
            )
        )
    bad = frozenset({trips[3].pickup_location, trips[8].dropoff_location})
    return _day(
        "provider_partial_outage_day",
        "Twelve spread-out trips; two locations are unroutable.",
        request(trips, fleet),
        plane.provider(unavailable_locations=bad),
        {"PROVIDER_FAILURE", "EXPLANATION", "SO1"},
        Expectation(
            min_scheduled=10,
            max_scheduled=10,
            unscheduled=frozenset({TripId("t03"), TripId("t08")}),
            reason_codes={
                TripId("t03"): frozenset({R.TRAVEL_ESTIMATE_UNAVAILABLE}),
                TripId("t08"): frozenset({R.TRAVEL_ESTIMATE_UNAVAILABLE}),
            },
        ),
    )


def everything_at_once() -> Scenario:
    """Six factors: wheelchair share, one unqualified driver, split shifts, far end location,
    dropoff windows and ride caps, an unroutable point, return legs, tight appointments."""
    rng = Random("everything_at_once")
    plane = Plane()
    fleet = Fleet()
    depot = plane.loc(0, 0, "depot")
    far = plane.loc(15, 15, "far end")
    fleet.add(
        "wc-am",
        depot,
        end=far,
        vehicle_type=WHEELCHAIR,
        wheelchair_capacity=1,
        shift=window(at(6), at(13)),
    )
    fleet.add(
        "wc-pm",
        depot,
        vehicle_type=WHEELCHAIR,
        wheelchair_capacity=1,
        shift=window(at(12), at(20)),
        qualifications=frozenset(),
        vehicle_types=frozenset({WHEELCHAIR, AMBULATORY}),
    )
    fleet.add("amb-1", depot, end=depot)
    fleet.add("amb-2", depot, shift=window(at(9), at(17)))
    trips = []
    for i in range(20):
        start = at(7) + timedelta(minutes=rng.randint(0, 600))
        accessible = i % 4 == 0
        trips.append(
            trip(
                f"t{i:02d}",
                _scatter(rng, plane, f"p{i}", 4.0),
                _scatter(rng, plane, f"d{i}", 4.0),
                window(start, start + timedelta(minutes=rng.randint(5, 30))),
                wheelchair=1 if accessible else 0,
                vehicle_type=WHEELCHAIR if accessible else AMBULATORY,
                appointment=start + timedelta(minutes=35) if i % 3 == 0 else None,
                dropoff_window=window(start, start + timedelta(minutes=75)) if i % 5 == 0 else None,
                max_ride_minutes=45 if i % 6 == 0 else None,
                dwell_minutes=5 if accessible else None,
                return_trip_id=f"t{i + 1:02d}" if i % 7 == 0 and i + 1 < 20 else None,
            )
        )
    bad = frozenset({trips[11].pickup_location})
    return _day(
        "everything_at_once",
        "Twenty mixed trips against a fleet with split shifts, a far end location, an "
        "unqualified accessible driver, plus one unroutable pickup.",
        request(trips, fleet),
        plane.provider(unavailable_locations=bad),
        {
            "HC2",
            "HC3",
            "HC5",
            "HC7",
            "HC8",
            "HC10",
            "HC11",
            "HC13",
            "PROVIDER_FAILURE",
            "RETURN_TRIP",
            "SO1",
            "SO2",
            "EXPLANATION",
        },
        Expectation(
            min_scheduled=8,
            reason_codes={TripId("t11"): frozenset({R.TRAVEL_ESTIMATE_UNAVAILABLE})},
        ),
    )


SCENARIOS = [
    accessible_rush,
    morning_collapse,
    fragile_optimum,
    fragile_optimum_shifted_one_minute,
    accessibility_bottleneck,
    split_shift_gap,
    end_of_day_crunch,
    cross_compat_squeeze,
    dwell_heavy_day,
    appointment_pileup,
    provider_partial_outage_day,
    everything_at_once,
]
