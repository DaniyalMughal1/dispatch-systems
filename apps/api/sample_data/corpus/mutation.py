"""Mutation-style stress: take a known-good day and change exactly one thing.

Each `Mutation` records its `direction` so a test can assert the only property the contract
guarantees for the mutated day: a TIGHTENING mutation can never raise the SO1 maximum (every
schedule feasible afterwards was feasible before), a LOOSENING mutation can never lower it, and
NEUTRAL mutations make no claim. Every mutated day must still pass the independent validator,
account for every trip, and be deterministic -- the generic runner checks that.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from enum import Enum

from dispatch_api.models import (
    DriverId,
    Location,
    SchedulingRequest,
    TimeWindow,
    TravelEstimate,
    Trip,
    TripId,
    VehicleId,
)
from dispatch_api.travel import TravelTimeProvider

from .provenance import synthetic_provenance
from .scenario import Category, Expectation, Scenario


class Direction(Enum):
    TIGHTEN = "tighten"
    LOOSEN = "loosen"
    NEUTRAL = "neutral"


@dataclass(frozen=True)
class Mutation:
    name: str
    direction: Direction
    apply: Callable[[Scenario], Scenario]


class OffsetTravelTimeProvider:
    """Adds `delta_seconds` to every estimate of `inner` (never below zero). SYNTHETIC."""

    def __init__(self, inner: TravelTimeProvider, delta_seconds: int) -> None:
        self._inner = inner
        self._delta = delta_seconds

    def get_travel_estimate(self, origin: Location, destination: Location) -> TravelEstimate:
        estimate = self._inner.get_travel_estimate(origin, destination)
        return TravelEstimate(
            duration_seconds=max(0, estimate.duration_seconds + self._delta),
            distance_meters=estimate.distance_meters,
        )


def _with(
    scenario: Scenario,
    suffix: str,
    req: SchedulingRequest,
    provider: TravelTimeProvider | None = None,
) -> Scenario:
    name = f"{scenario.name}+{suffix}"
    return Scenario(
        name=name,
        category=scenario.category,
        purpose=f"{scenario.purpose} [mutation: {suffix}]",
        request=req,
        travel_time_provider=provider or scenario.travel_time_provider,
        provenance=synthetic_provenance(name, notes=f"mutation {suffix} of {scenario.name}"),
        challenges=scenario.challenges | {"MUTATION"},
        expect=Expectation(),
    )


def _map_trip(
    req: SchedulingRequest, trip_id: TripId, change: Callable[[Trip], Trip]
) -> SchedulingRequest:
    return replace(req, trips=[change(t) if t.trip_id == trip_id else t for t in req.trips])


def _shift_window(w: TimeWindow, minutes: int) -> TimeWindow:
    return TimeWindow(
        start=w.start + timedelta(minutes=minutes), end=w.end + timedelta(minutes=minutes)
    )


def _nudge(location: Location) -> Location:
    return Location(
        latitude=location.latitude + 0.02, longitude=location.longitude, label=location.label
    )


def _trip_mutation(
    name: str, direction: Direction, trip_id: TripId, change: Callable[[Trip], Trip]
) -> Mutation:
    return Mutation(
        name, direction, lambda s: _with(s, name, _map_trip(s.request, trip_id, change))
    )


def _remove_vehicle(scenario: Scenario, vehicle_id: VehicleId) -> Scenario:
    req = scenario.request
    removed_drivers: set[DriverId] = {
        p.driver_id for p in req.pairings if p.vehicle_id == vehicle_id
    }
    return _with(
        scenario,
        "vehicle_removed",
        replace(
            req,
            vehicles=[v for v in req.vehicles if v.vehicle_id != vehicle_id],
            drivers=[d for d in req.drivers if d.driver_id not in removed_drivers],
            pairings=[p for p in req.pairings if p.vehicle_id != vehicle_id],
        ),
    )


def mutations_for(scenario: Scenario) -> list[Mutation]:
    """Deterministic list of single-change mutations applicable to `scenario`."""
    req = scenario.request
    muts: list[Mutation] = []
    if not req.trips:
        return muts
    t = req.trips[0]
    tid = t.trip_id

    muts.append(
        _trip_mutation(
            "plus_one_passenger",
            Direction.TIGHTEN,
            tid,
            lambda x: replace(x, passenger_count=x.passenger_count + 1),
        )
    )
    muts.append(
        _trip_mutation(
            "plus_one_wheelchair",
            Direction.TIGHTEN,
            tid,
            lambda x: replace(
                x,
                passenger_count=max(x.passenger_count, x.wheelchair_passenger_count + 1),
                wheelchair_passenger_count=x.wheelchair_passenger_count + 1,
            ),
        )
    )
    if t.pickup_window.end - t.pickup_window.start >= timedelta(minutes=1):
        muts.append(
            _trip_mutation(
                "minus_one_minute_window",
                Direction.TIGHTEN,
                tid,
                lambda x: replace(
                    x,
                    pickup_window=TimeWindow(
                        start=x.pickup_window.start,
                        end=x.pickup_window.end - timedelta(minutes=1),
                    ),
                ),
            )
        )
    muts.append(
        Mutation(
            "plus_one_minute_travel",
            Direction.TIGHTEN,
            lambda s: _with(
                s,
                "plus_one_minute_travel",
                s.request,
                OffsetTravelTimeProvider(s.travel_time_provider, 60),
            ),
        )
    )
    muts.append(
        Mutation(
            "minus_one_minute_travel",
            Direction.LOOSEN,
            lambda s: _with(
                s,
                "minus_one_minute_travel",
                s.request,
                OffsetTravelTimeProvider(s.travel_time_provider, -60),
            ),
        )
    )
    if t.appointment_time is not None:
        appointment = t.appointment_time
        muts.append(
            _trip_mutation(
                "appointment_moved_earlier",
                Direction.NEUTRAL,
                tid,
                lambda x: replace(x, appointment_time=appointment - timedelta(minutes=30)),
            )
        )
    muts.append(
        Mutation(
            "trip_duplicated",
            Direction.LOOSEN,
            lambda s: _with(
                s,
                "trip_duplicated",
                replace(
                    s.request,
                    trips=[
                        *s.request.trips,
                        replace(t, trip_id=TripId(f"{tid}-dup"), return_trip_id=None),
                    ],
                ),
            ),
        )
    )
    if req.drivers:
        d = req.drivers[0]
        muts.append(
            Mutation(
                "driver_loses_qualifications",
                Direction.TIGHTEN,
                lambda s: _with(
                    s,
                    "driver_loses_qualifications",
                    replace(
                        s.request,
                        drivers=[
                            replace(x, qualifications=set()) if x.driver_id == d.driver_id else x
                            for x in s.request.drivers
                        ],
                    ),
                ),
            )
        )
    if req.vehicles:
        v = req.vehicles[0]
        muts.append(
            Mutation(
                "vehicle_availability_shifted_later",
                Direction.NEUTRAL,
                lambda s: _with(
                    s,
                    "vehicle_availability_shifted_later",
                    replace(
                        s.request,
                        vehicles=[
                            replace(x, availability_window=_shift_window(x.availability_window, 60))
                            if x.vehicle_id == v.vehicle_id
                            else x
                            for x in s.request.vehicles
                        ],
                    ),
                ),
            )
        )
        muts.append(
            Mutation(
                "vehicle_removed", Direction.TIGHTEN, lambda s: _remove_vehicle(s, v.vehicle_id)
            )
        )
    if req.pairings:
        p = req.pairings[0]
        muts.append(
            Mutation(
                "pairing_start_moved",
                Direction.NEUTRAL,
                lambda s: _with(
                    s,
                    "pairing_start_moved",
                    replace(
                        s.request,
                        pairings=[
                            replace(x, start_location=_nudge(x.start_location))
                            if x.vehicle_id == p.vehicle_id
                            else x
                            for x in s.request.pairings
                        ],
                    ),
                ),
            )
        )
    return muts


def from_sample_dataset(name: str) -> Scenario:
    """Wrap one of the seven representative sample datasets as a corpus scenario."""
    from sample_data import load_dataset

    dataset = load_dataset(name)
    return Scenario(
        name=f"sample/{name}",
        category=Category.REPRESENTATIVE,
        purpose=dataset.description,
        request=dataset.request,
        travel_time_provider=dataset.travel_time_provider,
        provenance=synthetic_provenance(f"sample_data.{name}"),
        challenges=frozenset({"SO1", "SO2"}),
        expect=Expectation(
            min_scheduled=dataset.expectation.min_scheduled,
            max_scheduled=dataset.expectation.max_scheduled,
        ),
    )
