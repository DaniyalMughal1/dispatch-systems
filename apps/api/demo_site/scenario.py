"""The synthetic demo scenarios, built as real `SchedulingRequest`s.

SYNTHETIC DATA. Every rider, trip, appointment, driver and vehicle here is invented. Pickup windows
are derived from the recorded OSRM ride times so that appointments are reachable in principle;
whether each trip actually fits the fleet is decided only by the engine.

Two scenarios:

* `toronto_day` -- one operating day for a small accessible-transport fleet (Dispatch a Day).
* `challenge_morning` -- a short, dense morning for the You vs. CP-SAT challenge.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from dispatch_api.models import (
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
)

from .travel import Stop, TravelMatrix

OPERATING_DAY = date(2026, 12, 8)
TIMEZONE = "America/Toronto"
_TZ = ZoneInfo(TIMEZONE)

COMPATIBILITY = {
    # A wheelchair-accessible van may also carry ambulatory riders; a standard vehicle may not
    # carry a rider who must travel in their wheelchair.
    VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR, VehicleType.AMBULATORY},
    VehicleType.AMBULATORY: {VehicleType.AMBULATORY},
}


def local(hhmm: str, day: date = OPERATING_DAY) -> datetime:
    hours, minutes = (int(part) for part in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, hours, minutes, tzinfo=_TZ).astimezone(UTC)


def _floor5(instant: datetime) -> datetime:
    return instant - timedelta(minutes=instant.minute % 5, seconds=instant.second)


@dataclass(frozen=True)
class FleetUnit:
    vehicle_id: str
    label: str
    vehicle_type: VehicleType
    seats: int
    wheelchair_positions: int
    shift_start: str
    shift_end: str
    depot: str
    returns_to_depot: bool = True


@dataclass(frozen=True)
class TripPlan:
    """One rider journey. `appointment` trips derive their pickup window from the ride time;
    `pickup_at` trips have a fixed 30-minute pickup window. `stay_minutes` adds a return trip."""

    trip_id: str
    origin: str
    destination: str
    appointment: str | None = None
    pickup_at: str | None = None
    wheelchair: int = 0
    passengers: int = 1
    stay_minutes: int | None = None
    hard_arrival: bool = False  # dialysis chair times: arrival is a hard dropoff window
    max_ride_slack_minutes: int | None = 25


DAY_FLEET: tuple[FleetUnit, ...] = (
    FleetUnit("A1", "Sedan A1", VehicleType.AMBULATORY, 4, 0, "06:00", "14:00", "dep-etobicoke"),
    FleetUnit("A2", "Sedan A2", VehicleType.AMBULATORY, 4, 0, "06:00", "14:00", "dep-downsview"),
    FleetUnit("A3", "Sedan A3", VehicleType.AMBULATORY, 4, 0, "08:00", "16:00", "dep-scarborough"),
    FleetUnit("A4", "Sedan A4", VehicleType.AMBULATORY, 4, 0, "09:30", "17:30", "dep-downsview"),
    FleetUnit(
        "A5", "Sedan A5", VehicleType.AMBULATORY, 4, 0, "10:30", "18:30", "dep-scarborough", False
    ),
    FleetUnit(
        "W1", "Accessible van W1", VehicleType.WHEELCHAIR, 3, 2, "05:30", "13:30", "dep-etobicoke"
    ),
    FleetUnit(
        "W2", "Accessible van W2", VehicleType.WHEELCHAIR, 3, 2, "06:30", "14:30", "dep-scarborough"
    ),
    FleetUnit(
        "W3", "Accessible van W3", VehicleType.WHEELCHAIR, 3, 2, "09:30", "17:30", "dep-downsview"
    ),
)

DAY_TRIPS: tuple[TripPlan, ...] = (
    # Dialysis: early chair times, a hard arrival window and a return about four hours later.
    TripPlan(
        "T01",
        "home-04",
        "fac-dialysis-west",
        appointment="06:45",
        wheelchair=1,
        stay_minutes=255,
        hard_arrival=True,
    ),
    TripPlan(
        "T02",
        "home-07",
        "fac-dialysis-west",
        appointment="06:45",
        stay_minutes=255,
        hard_arrival=True,
    ),
    TripPlan(
        "T03",
        "home-01",
        "fac-dialysis-west",
        appointment="07:15",
        wheelchair=1,
        stay_minutes=255,
        hard_arrival=True,
    ),
    TripPlan(
        "T04",
        "home-46",
        "fac-scarborough",
        appointment="07:00",
        wheelchair=1,
        stay_minutes=255,
        hard_arrival=True,
    ),
    TripPlan(
        "T05",
        "home-52",
        "fac-scarborough",
        appointment="07:30",
        stay_minutes=255,
        hard_arrival=True,
    ),
    TripPlan(
        "T06", "home-37", "fac-downtown", appointment="07:00", stay_minutes=255, hard_arrival=True
    ),
    TripPlan(
        "T07",
        "home-22",
        "fac-northyork",
        appointment="07:30",
        wheelchair=1,
        stay_minutes=255,
        hard_arrival=True,
    ),
    # Day appointments with a return trip.
    TripPlan("T08", "home-10", "fac-lakeshore", appointment="08:30", stay_minutes=120),
    TripPlan("T09", "home-13", "fac-northwest", appointment="09:00", stay_minutes=90),
    TripPlan("T10", "home-58", "fac-midtown", appointment="09:00", wheelchair=1, stay_minutes=120),
    TripPlan("T11", "home-28", "fac-eastyork", appointment="08:45", passengers=2, stay_minutes=90),
    TripPlan("T12", "home-34", "fac-downtown", appointment="09:15", stay_minutes=150),
    TripPlan("T13", "home-61", "fac-midtown", appointment="09:30", stay_minutes=60),
    TripPlan(
        "T14", "home-25", "fac-northyork", appointment="10:00", wheelchair=1, stay_minutes=120
    ),
    TripPlan("T15", "home-16", "fac-northwest", appointment="10:30", stay_minutes=90),
    TripPlan("T16", "home-43", "fac-scarborough", appointment="10:00", stay_minutes=120),
    TripPlan("T17", "home-40", "fac-downtown", appointment="11:00", wheelchair=1, stay_minutes=90),
    TripPlan("T18", "home-64", "fac-lakeshore", appointment="13:00", stay_minutes=90),
    TripPlan("T19", "home-49", "fac-northyork", appointment="13:30", stay_minutes=120),
    TripPlan("T20", "home-55", "fac-eastyork", appointment="14:00", wheelchair=1, stay_minutes=60),
    # One-way trips.
    TripPlan(
        "T21", "home-47", "fac-dayprogram-east", pickup_at="08:15", wheelchair=3, passengers=3
    ),
    TripPlan("T22", "fac-downtown", "home-31", pickup_at="11:30"),
    TripPlan("T23", "home-44", "fac-dayprogram-east", appointment="09:00", stay_minutes=360),
    # The 08:00-08:30 peak, where wheelchair-van capacity runs out.
    TripPlan(
        "T24", "home-50", "fac-scarborough", appointment="08:00", wheelchair=1, stay_minutes=120
    ),
    TripPlan("T25", "home-53", "fac-northyork", appointment="08:15", wheelchair=1, stay_minutes=90),
    TripPlan("T26", "home-35", "fac-eastyork", appointment="08:30", stay_minutes=60),
)

# A request that arrives after the day was planned. Adding it is a new day input (re-simulated),
# not one of the engine's nine typed overrides, and the site says so.
LATE_BOOKINGS: tuple[TripPlan, ...] = (
    TripPlan("L01", "fac-midtown", "home-19", pickup_at="11:45", wheelchair=1),
    TripPlan("L02", "home-31", "fac-eastyork", appointment="13:15"),
    TripPlan("L03", "fac-northwest", "home-58", pickup_at="15:30"),
)

CHALLENGE_FLEET: tuple[FleetUnit, ...] = (
    FleetUnit("V1", "Van 1", VehicleType.WHEELCHAIR, 3, 1, "07:00", "11:00", "dep-downsview"),
    FleetUnit("V2", "Van 2", VehicleType.AMBULATORY, 4, 0, "07:00", "11:00", "dep-downsview"),
    FleetUnit("V3", "Van 3", VehicleType.AMBULATORY, 4, 0, "07:30", "11:00", "dep-downsview"),
)

CHALLENGE_TRIPS: tuple[TripPlan, ...] = (
    TripPlan("C1", "home-61", "fac-midtown", appointment="08:00", max_ride_slack_minutes=None),
    TripPlan(
        "C2",
        "home-58",
        "fac-midtown",
        appointment="08:00",
        wheelchair=1,
        max_ride_slack_minutes=None,
    ),
    TripPlan("C3", "home-40", "fac-downtown", appointment="08:15", max_ride_slack_minutes=None),
    TripPlan("C4", "home-22", "fac-northyork", appointment="08:15", max_ride_slack_minutes=None),
    TripPlan(
        "C5",
        "home-25",
        "fac-northyork",
        appointment="08:30",
        wheelchair=1,
        max_ride_slack_minutes=None,
    ),
    TripPlan("C6", "home-28", "fac-midtown", appointment="08:30", max_ride_slack_minutes=None),
    TripPlan("C7", "home-19", "fac-northwest", appointment="08:15", max_ride_slack_minutes=None),
    TripPlan("C8", "home-37", "fac-downtown", appointment="08:45", max_ride_slack_minutes=None),
    TripPlan(
        "C9",
        "home-13",
        "fac-northwest",
        appointment="08:30",
        wheelchair=1,
        max_ride_slack_minutes=None,
    ),
    TripPlan("C10", "home-31", "fac-eastyork", appointment="08:45", max_ride_slack_minutes=None),
)


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    request: SchedulingRequest
    fleet: tuple[FleetUnit, ...]
    stop_ids: tuple[str, ...]


def _ride_seconds(matrix: TravelMatrix, a: str, b: str) -> int:
    idx = matrix.index()
    value = matrix.durations[idx[a]][idx[b]]
    if value is None:
        raise ValueError(f"no recorded route from {a} to {b}")
    return value


def _trips_for(plan: TripPlan, stops: dict[str, Stop], matrix: TravelMatrix) -> list[Trip]:
    ride = _ride_seconds(matrix, plan.origin, plan.destination)
    dwell = 10 if plan.wheelchair else 5
    vehicle_type = VehicleType.WHEELCHAIR if plan.wheelchair else VehicleType.AMBULATORY
    qualifications = {DriverQualification.WHEELCHAIR_SERVICE} if plan.wheelchair else set()
    max_ride = (
        None
        if plan.max_ride_slack_minutes is None
        else (ride + dwell * 60) // 60 + plan.max_ride_slack_minutes
    )

    appointment = local(plan.appointment) if plan.appointment else None
    if appointment is not None:
        # The negotiated pickup time leaves ten minutes of margin before the appointment.
        negotiated = _floor5(
            appointment - timedelta(seconds=ride + dwell * 60) - timedelta(minutes=10)
        )
        if plan.hard_arrival:
            # Dialysis chair times: pick up no later than the negotiated time.
            pickup_window = TimeWindow(negotiated - timedelta(minutes=30), negotiated)
        else:
            # +/-20 minutes around the negotiated time, so a late arrival is possible and the
            # lateness objective (SO2) has something to minimize.
            pickup_window = TimeWindow(
                negotiated - timedelta(minutes=20), negotiated + timedelta(minutes=20)
            )
    else:
        assert plan.pickup_at is not None
        start = local(plan.pickup_at)
        pickup_window = TimeWindow(start, start + timedelta(minutes=30))

    dropoff_window = (
        TimeWindow(appointment - timedelta(minutes=45), appointment)
        if appointment is not None and plan.hard_arrival
        else None
    )
    return_id = TripId(f"{plan.trip_id}R") if plan.stay_minutes is not None else None
    outbound = Trip(
        trip_id=TripId(plan.trip_id),
        pickup_location=stops[plan.origin].location,
        dropoff_location=stops[plan.destination].location,
        pickup_window=pickup_window,
        passenger_count=plan.passengers,
        wheelchair_passenger_count=plan.wheelchair,
        required_vehicle_type=vehicle_type,
        required_driver_qualifications=qualifications,
        appointment_time=appointment,
        dropoff_window=dropoff_window,
        max_ride_minutes=max_ride,
        dwell_time_minutes=dwell,
        return_trip_id=return_id,
    )
    if plan.stay_minutes is None or appointment is None:
        return [outbound]

    back_ride = _ride_seconds(matrix, plan.destination, plan.origin)
    back_start = _floor5(appointment + timedelta(minutes=plan.stay_minutes))
    back = Trip(
        trip_id=TripId(f"{plan.trip_id}R"),
        pickup_location=stops[plan.destination].location,
        dropoff_location=stops[plan.origin].location,
        pickup_window=TimeWindow(back_start, back_start + timedelta(minutes=30)),
        passenger_count=plan.passengers,
        wheelchair_passenger_count=plan.wheelchair,
        required_vehicle_type=vehicle_type,
        required_driver_qualifications=set(qualifications),
        max_ride_minutes=(
            None
            if plan.max_ride_slack_minutes is None
            else (back_ride + dwell * 60) // 60 + plan.max_ride_slack_minutes
        ),
        dwell_time_minutes=dwell,
    )
    return [outbound, back]


def _fleet_records(
    fleet: tuple[FleetUnit, ...], stops: dict[str, Stop]
) -> tuple[list[Vehicle], list[Driver], list[DriverVehiclePairing]]:
    vehicles: list[Vehicle] = []
    drivers: list[Driver] = []
    pairings: list[DriverVehiclePairing] = []
    for unit in fleet:
        window = TimeWindow(local(unit.shift_start), local(unit.shift_end))
        vehicles.append(
            Vehicle(
                vehicle_id=VehicleId(unit.vehicle_id),
                vehicle_type=unit.vehicle_type,
                seat_capacity=unit.seats,
                wheelchair_capacity=unit.wheelchair_positions,
                availability_window=window,
            )
        )
        wheelchair_van = unit.vehicle_type is VehicleType.WHEELCHAIR
        drivers.append(
            Driver(
                driver_id=DriverId(f"D-{unit.vehicle_id}"),
                shift=window,
                qualifications={DriverQualification.WHEELCHAIR_SERVICE}
                if wheelchair_van
                else set(),
                qualified_vehicle_types={unit.vehicle_type},
            )
        )
        depot = stops[unit.depot].location
        pairings.append(
            DriverVehiclePairing(
                driver_id=DriverId(f"D-{unit.vehicle_id}"),
                vehicle_id=VehicleId(unit.vehicle_id),
                start_location=depot,
                end_location=depot if unit.returns_to_depot else None,
            )
        )
    return vehicles, drivers, pairings


def _used_stops(
    fleet: tuple[FleetUnit, ...], trips: list[Trip], stops: dict[str, Stop]
) -> tuple[str, ...]:
    by_location = {s.location: s.stop_id for s in stops.values()}
    used = {unit.depot for unit in fleet}
    for trip in trips:
        used.add(by_location[trip.pickup_location])
        used.add(by_location[trip.dropoff_location])
    return tuple(sorted(used))


def build_scenario(
    scenario_id: str,
    title: str,
    fleet: tuple[FleetUnit, ...],
    plans: tuple[TripPlan, ...],
    stops: dict[str, Stop],
    matrix: TravelMatrix,
) -> Scenario:
    trips = [trip for plan in plans for trip in _trips_for(plan, stops, matrix)]
    vehicles, drivers, pairings = _fleet_records(fleet, stops)
    request = SchedulingRequest(
        operating_day=OPERATING_DAY,
        operating_day_timezone=TIMEZONE,
        trips=trips,
        vehicles=vehicles,
        drivers=drivers,
        pairings=pairings,
        vehicle_type_compatibility={k: set(v) for k, v in COMPATIBILITY.items()},
    )
    return Scenario(scenario_id, title, request, fleet, _used_stops(fleet, trips, stops))


def toronto_day(stops: dict[str, Stop], matrix: TravelMatrix) -> Scenario:
    return build_scenario(
        "toronto-day", "A weekday in Toronto", DAY_FLEET, DAY_TRIPS, stops, matrix
    )


def challenge_morning(stops: dict[str, Stop], matrix: TravelMatrix) -> Scenario:
    return build_scenario(
        "challenge-morning",
        "A tight morning in midtown",
        CHALLENGE_FLEET,
        CHALLENGE_TRIPS,
        stops,
        matrix,
    )


def late_booking_trips(stops: dict[str, Stop], matrix: TravelMatrix) -> dict[str, Trip]:
    return {plan.trip_id: _trips_for(plan, stops, matrix)[0] for plan in LATE_BOOKINGS}
