"""Terse typed builders for corpus scenarios.

Everything here returns the canonical `dispatch_api.models` types unchanged -- no new domain
concepts, only defaults so a scenario reads as the one thing it varies. Locations are placed on
a flat kilometre plane anchored at a fixed point in Toronto and projected to DERIVED lat/lon
(equirectangular) so they remain valid canonical input; the plane coordinates are what the
PlanarTravelTimeProvider actually measures.
"""

import math
from datetime import UTC, date, datetime, timedelta

from dispatch_api.models import (
    Driver,
    DriverId,
    DriverQualification,
    DriverVehiclePairing,
    Location,
    SchedulingRequest,
    TimeWindow,
    Trip,
    TripId,
    Vehicle,
    VehicleId,
    VehicleType,
    VehicleTypeCompatibility,
)

from .providers import PlanarTravelTimeProvider, PlanePoint

DAY = date(2026, 4, 1)
ANCHOR_LATITUDE = 43.6532
ANCHOR_LONGITUDE = -79.3832
_KM_PER_DEGREE_LATITUDE = 111.32

AMBULATORY = VehicleType.AMBULATORY
WHEELCHAIR = VehicleType.WHEELCHAIR
WC_SERVICE = DriverQualification.WHEELCHAIR_SERVICE

IDENTITY_COMPATIBILITY: VehicleTypeCompatibility = {
    VehicleType.AMBULATORY: {VehicleType.AMBULATORY},
    VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR},
}
"""Each vehicle type serves only itself -- the connector's default when the compatibility
file is omitted."""

WHEELCHAIR_SERVES_BOTH: VehicleTypeCompatibility = {
    VehicleType.AMBULATORY: {VehicleType.AMBULATORY},
    VehicleType.WHEELCHAIR: {VehicleType.WHEELCHAIR, VehicleType.AMBULATORY},
}
"""A wheelchair vehicle may also take ambulatory trips."""


def at(hour: int, minute: int = 0, second: int = 0, microsecond: int = 0) -> datetime:
    """An instant on the corpus operating day, UTC. Hours may exceed 23 to reach the next day."""
    return datetime(DAY.year, DAY.month, DAY.day, tzinfo=UTC) + timedelta(
        hours=hour, minutes=minute, seconds=second, microseconds=microsecond
    )


def window(start: datetime, end: datetime) -> TimeWindow:
    return TimeWindow(start=start, end=end)


def instant_window(instant: datetime) -> TimeWindow:
    """A zero-width window: the only legal instant is `instant`."""
    return TimeWindow(start=instant, end=instant)


class Plane:
    """Registry of plane points so a scenario can build a PlanarTravelTimeProvider from the
    same Locations it put on its trips."""

    def __init__(self) -> None:
        self.points: dict[Location, PlanePoint] = {}

    def loc(self, x_km: float, y_km: float, label: str | None = None) -> Location:
        latitude = ANCHOR_LATITUDE + y_km / _KM_PER_DEGREE_LATITUDE
        longitude = ANCHOR_LONGITUDE + x_km / (
            _KM_PER_DEGREE_LATITUDE * math.cos(math.radians(ANCHOR_LATITUDE))
        )
        location = Location(latitude=round(latitude, 7), longitude=round(longitude, 7), label=label)
        self.points[location] = PlanePoint(x_km=x_km, y_km=y_km)
        return location

    def provider(
        self,
        *,
        meters_per_second: float = 10.0,
        unavailable_locations: frozenset[Location] = frozenset(),
        unavailable_pairs: frozenset[tuple[Location, Location]] = frozenset(),
    ) -> PlanarTravelTimeProvider:
        return PlanarTravelTimeProvider(
            self.points,
            meters_per_second=meters_per_second,
            unavailable_locations=unavailable_locations,
            unavailable_pairs=unavailable_pairs,
        )


def loc(x_km: float, y_km: float, label: str | None = None) -> Location:
    """A Location without plane registration -- for scenarios that use an explicit matrix."""
    return Plane().loc(x_km, y_km, label)


def trip(
    trip_id: str,
    pickup: Location,
    dropoff: Location,
    pickup_window: TimeWindow,
    *,
    passengers: int = 1,
    wheelchair: int = 0,
    vehicle_type: VehicleType = AMBULATORY,
    qualifications: frozenset[DriverQualification] | None = None,
    appointment: datetime | None = None,
    dropoff_window: TimeWindow | None = None,
    max_ride_minutes: int | None = None,
    dwell_minutes: int | None = None,
    return_trip_id: str | None = None,
) -> Trip:
    if qualifications is None:
        qualifications = frozenset({WC_SERVICE}) if vehicle_type is WHEELCHAIR else frozenset()
    return Trip(
        trip_id=TripId(trip_id),
        pickup_location=pickup,
        dropoff_location=dropoff,
        pickup_window=pickup_window,
        passenger_count=passengers,
        wheelchair_passenger_count=wheelchair,
        required_vehicle_type=vehicle_type,
        required_driver_qualifications=set(qualifications),
        appointment_time=appointment,
        dropoff_window=dropoff_window,
        max_ride_minutes=max_ride_minutes,
        dwell_time_minutes=dwell_minutes,
        return_trip_id=TripId(return_trip_id) if return_trip_id is not None else None,
    )


def vehicle(
    vehicle_id: str,
    *,
    vehicle_type: VehicleType = AMBULATORY,
    seats: int = 4,
    wheelchair_capacity: int | None = None,
    availability: TimeWindow | None = None,
) -> Vehicle:
    if wheelchair_capacity is None:
        wheelchair_capacity = 1 if vehicle_type is WHEELCHAIR else 0
    return Vehicle(
        vehicle_id=VehicleId(vehicle_id),
        vehicle_type=vehicle_type,
        seat_capacity=seats,
        wheelchair_capacity=wheelchair_capacity,
        availability_window=availability or window(at(6), at(20)),
    )


def driver(
    driver_id: str,
    *,
    shift: TimeWindow | None = None,
    qualifications: frozenset[DriverQualification] | None = None,
    vehicle_types: frozenset[VehicleType] | None = None,
) -> Driver:
    return Driver(
        driver_id=DriverId(driver_id),
        shift=shift or window(at(6), at(20)),
        qualifications=set(qualifications if qualifications is not None else {WC_SERVICE}),
        qualified_vehicle_types=set(
            vehicle_types if vehicle_types is not None else {AMBULATORY, WHEELCHAIR}
        ),
    )


def pairing(
    driver_id: str, vehicle_id: str, start: Location, end: Location | None = None
) -> DriverVehiclePairing:
    return DriverVehiclePairing(
        driver_id=DriverId(driver_id),
        vehicle_id=VehicleId(vehicle_id),
        start_location=start,
        end_location=end,
    )


class Fleet:
    """Accumulates matched vehicle/driver/pairing triples so a scenario never mis-links ids."""

    def __init__(self) -> None:
        self.vehicles: list[Vehicle] = []
        self.drivers: list[Driver] = []
        self.pairings: list[DriverVehiclePairing] = []

    def add(
        self,
        name: str,
        start: Location,
        *,
        end: Location | None = None,
        vehicle_type: VehicleType = AMBULATORY,
        seats: int = 4,
        wheelchair_capacity: int | None = None,
        availability: TimeWindow | None = None,
        shift: TimeWindow | None = None,
        qualifications: frozenset[DriverQualification] | None = None,
        vehicle_types: frozenset[VehicleType] | None = None,
    ) -> DriverVehiclePairing:
        self.vehicles.append(
            vehicle(
                f"veh-{name}",
                vehicle_type=vehicle_type,
                seats=seats,
                wheelchair_capacity=wheelchair_capacity,
                availability=availability,
            )
        )
        self.drivers.append(
            driver(
                f"drv-{name}",
                shift=shift,
                qualifications=qualifications,
                vehicle_types=vehicle_types,
            )
        )
        p = pairing(f"drv-{name}", f"veh-{name}", start, end)
        self.pairings.append(p)
        return p


def request(
    trips: list[Trip],
    fleet: Fleet,
    *,
    compatibility: VehicleTypeCompatibility | None = None,
    operating_day: date = DAY,
    timezone: str = "UTC",
) -> SchedulingRequest:
    return SchedulingRequest(
        operating_day=operating_day,
        operating_day_timezone=timezone,
        trips=list(trips),
        vehicles=list(fleet.vehicles),
        drivers=list(fleet.drivers),
        pairings=list(fleet.pairings),
        vehicle_type_compatibility={
            k: set(v) for k, v in (compatibility or IDENTITY_COMPATIBILITY).items()
        },
    )
