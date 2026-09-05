"""Seeded random generation of contract-valid SchedulingRequests (SYNTHETIC).

The point is validator-as-oracle testing: hundreds of days that are valid by construction but
not designed to be feasible, so contention, tight windows, wheelchair pressure, dropoff windows,
ride-time limits, dwell, split shifts, and optional end locations all arise at random. Every
request passes IV1-IV9 by construction (asserted in `generate`, so a generator bug fails loudly
rather than producing a misleading "optimizer" failure).

No dependency beyond the standard library `random` module; the repository does not carry a
property-based testing library and adding one is a dependency decision (see
docs/STRESS_TEST_MATRIX.md).
"""

import math
from dataclasses import dataclass, replace
from datetime import timedelta
from random import Random

from dispatch_api.models import DriverQualification, Location, Trip
from dispatch_api.validation import validate_scheduling_request

from .builders import (
    AMBULATORY,
    IDENTITY_COMPATIBILITY,
    WHEELCHAIR,
    WHEELCHAIR_SERVES_BOTH,
    Fleet,
    Plane,
    at,
    request,
    trip,
    window,
)
from .provenance import synthetic_provenance
from .scenario import Category, Expectation, Scenario


@dataclass(frozen=True)
class Profile:
    """Knobs of one generated day. All shares are probabilities in [0, 1]."""

    name: str
    trips: int
    pairings: int
    area_km: float = 12.0
    wheelchair_trip_share: float = 0.2
    wheelchair_pairing_share: float = 0.3
    group_trip_share: float = 0.1
    appointment_share: float = 0.4
    dropoff_window_share: float = 0.1
    max_ride_share: float = 0.15
    dwell_share: float = 0.3
    return_pair_share: float = 0.1
    end_location_share: float = 0.6
    split_shift_share: float = 0.2
    window_minutes: tuple[int, int] = (10, 45)
    demand_bands: tuple[tuple[int, int], ...] = ((7 * 60, 10 * 60), (14 * 60, 17 * 60))
    meters_per_second: float = 10.0
    cross_type_compatibility: bool = False
    unroutable_location_share: float = 0.0


SMALL = Profile("small", trips=8, pairings=2)
MEDIUM = Profile("medium", trips=20, pairings=4)
DENSE = Profile("dense", trips=24, pairings=3, window_minutes=(5, 15), appointment_share=0.8)
ACCESSIBLE = Profile(
    "accessible",
    trips=18,
    pairings=4,
    wheelchair_trip_share=0.6,
    wheelchair_pairing_share=0.25,
    dwell_share=0.9,
)
CROSS_COMPAT = Profile("cross-compat", trips=16, pairings=3, cross_type_compatibility=True)
FLAKY_ROADS = Profile("flaky-roads", trips=14, pairings=3, unroutable_location_share=0.1)
PROFILES: tuple[Profile, ...] = (SMALL, MEDIUM, DENSE, ACCESSIBLE, CROSS_COMPAT, FLAKY_ROADS)


def _place(rng: Random, plane: Plane, area_km: float, label: str) -> Location:
    return plane.loc(
        round(rng.uniform(-area_km / 2, area_km / 2), 4),
        round(rng.uniform(-area_km / 2, area_km / 2), 4),
        label,
    )


def _build_fleet(rng: Random, plane: Plane, profile: Profile) -> Fleet:
    fleet = Fleet()
    for i in range(profile.pairings):
        accessible = rng.random() < profile.wheelchair_pairing_share
        depot = _place(rng, plane, profile.area_km, f"depot-{i}")
        end = depot if rng.random() < profile.end_location_share else None
        if rng.random() < profile.split_shift_share:
            shift = window(at(6), at(13)) if rng.random() < 0.5 else window(at(13), at(20))
        else:
            start_hour = rng.choice((5, 6, 7))
            shift = window(at(start_hour), at(start_hour + rng.choice((10, 12, 14))))
        fleet.add(
            f"g{i}",
            depot,
            end=end,
            vehicle_type=WHEELCHAIR if accessible else AMBULATORY,
            seats=rng.choice((2, 3, 4, 6)),
            wheelchair_capacity=rng.choice((1, 2)) if accessible else 0,
            availability=shift,
            shift=shift,
            qualifications=frozenset({DriverQualification.WHEELCHAIR_SERVICE})
            if accessible or rng.random() < 0.3
            else frozenset(),
            vehicle_types=frozenset({WHEELCHAIR, AMBULATORY})
            if accessible
            else frozenset({AMBULATORY}),
        )
    return fleet


def _build_trips(rng: Random, plane: Plane, profile: Profile) -> list[Trip]:
    trips: list[Trip] = []
    for i in range(profile.trips):
        pickup = _place(rng, plane, profile.area_km, f"pickup-{i}")
        dropoff = _place(rng, plane, profile.area_km, f"dropoff-{i}")
        band = rng.choice(profile.demand_bands)
        width = rng.randint(*profile.window_minutes)
        start_minute = rng.randint(band[0], max(band[0], band[1] - width))
        start = at(0) + timedelta(minutes=start_minute)
        end = start + timedelta(minutes=width)
        accessible = rng.random() < profile.wheelchair_trip_share
        passengers = rng.randint(2, 4) if rng.random() < profile.group_trip_share else 1
        wheelchair = min(passengers, rng.randint(1, 2)) if accessible else 0
        appointment = (
            end + timedelta(minutes=rng.randint(0, 40))
            if rng.random() < profile.appointment_share
            else None
        )
        dropoff_window = (
            window(start, end + timedelta(minutes=rng.randint(20, 90)))
            if rng.random() < profile.dropoff_window_share
            else None
        )
        max_ride = rng.choice((45, 60, 90)) if rng.random() < profile.max_ride_share else None
        dwell = rng.choice((2, 5, 10)) if rng.random() < profile.dwell_share else None
        trips.append(
            trip(
                f"trip-{i:03d}",
                pickup,
                dropoff,
                window(start, end),
                passengers=passengers,
                wheelchair=wheelchair,
                vehicle_type=WHEELCHAIR if accessible else AMBULATORY,
                appointment=appointment,
                dropoff_window=dropoff_window,
                max_ride_minutes=max_ride,
                dwell_minutes=dwell,
            )
        )
    # Link some outbound/return pairs (informational under the V1 contract).
    indices = list(range(len(trips)))
    rng.shuffle(indices)
    for a, b in zip(indices[::2], indices[1::2], strict=False):
        if rng.random() < profile.return_pair_share:
            trips[a] = replace(trips[a], return_trip_id=trips[b].trip_id)
            trips[b] = replace(trips[b], return_trip_id=trips[a].trip_id)
    return trips


def generate(seed: int, profile: Profile) -> Scenario:
    """Deterministic for (seed, profile): the same scenario every call."""
    rng = Random(f"{profile.name}:{seed}")
    plane = Plane()
    fleet = _build_fleet(rng, plane, profile)
    trips = _build_trips(rng, plane, profile)
    compatibility = (
        WHEELCHAIR_SERVES_BOTH if profile.cross_type_compatibility else IDENTITY_COMPATIBILITY
    )
    req = request(trips, fleet, compatibility=compatibility)
    errors = validate_scheduling_request(req)
    if errors:
        raise AssertionError(f"generator produced IV-invalid input for seed {seed}: {errors}")

    unroutable: set[Location] = set()
    if profile.unroutable_location_share > 0:
        for location in list(plane.points):
            if rng.random() < profile.unroutable_location_share:
                unroutable.add(location)

    name = f"generative/{profile.name}/seed-{seed}"
    return Scenario(
        name=name,
        category=Category.GENERATIVE,
        purpose=f"seeded random day, profile {profile.name!r}, seed {seed}",
        request=req,
        travel_time_provider=plane.provider(
            meters_per_second=profile.meters_per_second,
            unavailable_locations=frozenset(unroutable),
        ),
        provenance=synthetic_provenance(name, notes=f"profile={profile}, seed={seed}"),
        challenges=frozenset(
            {
                "SO1",
                "SO2",
                "HC1",
                "HC2",
                "HC3",
                "HC4",
                "HC5",
                "HC6",
                "HC7",
                "HC8",
                "HC9",
                "HC10",
                "HC11",
                "HC12",
                "HC13",
                "DETERMINISM",
            }
            | ({"PROVIDER_FAILURE"} if unroutable else set())
        ),
        expect=Expectation(),
    )


def scale_profile(trips: int, pairings: int, *, name: str | None = None) -> Profile:
    """A plain profile for the scale ladder: wide area, realistic mix, no failures."""
    return Profile(
        name or f"scale-{trips}x{pairings}",
        trips=trips,
        pairings=pairings,
        area_km=max(12.0, 4.0 * math.sqrt(trips)),
        window_minutes=(15, 45),
        demand_bands=((6 * 60, 11 * 60), (13 * 60, 18 * 60)),
    )
