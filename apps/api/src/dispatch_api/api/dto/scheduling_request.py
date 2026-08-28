"""Request DTOs for POST /v1/schedules/generate and /simulate (docs/specs/scheduling-api.md
section 3). to_domain() is a pure, lossless mapping to dispatch_api.models.SchedulingRequest --
it duplicates no IV1-IV9 business rule; a domain __post_init__ ValueError (e.g. a malformed IANA
timezone id) is allowed to propagate and is mapped to REQUEST_SCHEMA_INVALID by the router.
"""

from datetime import date, datetime

from pydantic import BaseModel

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
)

from .common import DriverQualificationDTO, LocationDTO, TimeWindowDTO, VehicleTypeDTO


def _vehicle_type_from_dto(value: VehicleTypeDTO) -> VehicleType:
    return VehicleType(value)


def _qualification_from_dto(value: DriverQualificationDTO) -> DriverQualification:
    return DriverQualification(value)


def _location_to_domain(dto: LocationDTO) -> Location:
    return Location(latitude=dto.latitude, longitude=dto.longitude, label=dto.label)


def _window_to_domain(dto: TimeWindowDTO) -> TimeWindow:
    return TimeWindow(start=dto.start, end=dto.end)


class TripDTO(BaseModel):
    model_config = {"extra": "forbid"}

    trip_id: str
    pickup_location: LocationDTO
    dropoff_location: LocationDTO
    pickup_window: TimeWindowDTO
    passenger_count: int
    wheelchair_passenger_count: int
    required_vehicle_type: VehicleTypeDTO
    required_driver_qualifications: list[DriverQualificationDTO] = []
    appointment_time: datetime | None = None
    dropoff_window: TimeWindowDTO | None = None
    max_ride_minutes: int | None = None
    dwell_time_minutes: int | None = None
    return_trip_id: str | None = None

    def to_domain(self) -> Trip:
        return Trip(
            trip_id=TripId(self.trip_id),
            pickup_location=_location_to_domain(self.pickup_location),
            dropoff_location=_location_to_domain(self.dropoff_location),
            pickup_window=_window_to_domain(self.pickup_window),
            passenger_count=self.passenger_count,
            wheelchair_passenger_count=self.wheelchair_passenger_count,
            required_vehicle_type=_vehicle_type_from_dto(self.required_vehicle_type),
            required_driver_qualifications={
                _qualification_from_dto(q) for q in self.required_driver_qualifications
            },
            appointment_time=self.appointment_time,
            dropoff_window=(
                _window_to_domain(self.dropoff_window) if self.dropoff_window is not None else None
            ),
            max_ride_minutes=self.max_ride_minutes,
            dwell_time_minutes=self.dwell_time_minutes,
            return_trip_id=TripId(self.return_trip_id) if self.return_trip_id is not None else None,
        )


class VehicleDTO(BaseModel):
    model_config = {"extra": "forbid"}

    vehicle_id: str
    vehicle_type: VehicleTypeDTO
    seat_capacity: int
    wheelchair_capacity: int
    availability_window: TimeWindowDTO

    def to_domain(self) -> Vehicle:
        return Vehicle(
            vehicle_id=VehicleId(self.vehicle_id),
            vehicle_type=_vehicle_type_from_dto(self.vehicle_type),
            seat_capacity=self.seat_capacity,
            wheelchair_capacity=self.wheelchair_capacity,
            availability_window=_window_to_domain(self.availability_window),
        )


class DriverDTO(BaseModel):
    model_config = {"extra": "forbid"}

    driver_id: str
    shift: TimeWindowDTO
    qualifications: list[DriverQualificationDTO] = []
    qualified_vehicle_types: list[VehicleTypeDTO] = []

    def to_domain(self) -> Driver:
        return Driver(
            driver_id=DriverId(self.driver_id),
            shift=_window_to_domain(self.shift),
            qualifications={_qualification_from_dto(q) for q in self.qualifications},
            qualified_vehicle_types={
                _vehicle_type_from_dto(v) for v in self.qualified_vehicle_types
            },
        )


class DriverVehiclePairingDTO(BaseModel):
    model_config = {"extra": "forbid"}

    driver_id: str
    vehicle_id: str
    start_location: LocationDTO
    end_location: LocationDTO | None = None

    def to_domain(self) -> DriverVehiclePairing:
        return DriverVehiclePairing(
            driver_id=DriverId(self.driver_id),
            vehicle_id=VehicleId(self.vehicle_id),
            start_location=_location_to_domain(self.start_location),
            end_location=(
                _location_to_domain(self.end_location) if self.end_location is not None else None
            ),
        )


class SchedulingRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}

    operating_day: date
    operating_day_timezone: str
    trips: list[TripDTO]
    vehicles: list[VehicleDTO]
    drivers: list[DriverDTO]
    pairings: list[DriverVehiclePairingDTO]
    vehicle_type_compatibility: dict[VehicleTypeDTO, list[VehicleTypeDTO]]

    def to_domain(self) -> SchedulingRequest:
        """May raise ValueError (e.g. malformed IANA timezone id) from SchedulingRequest's own
        __post_init__ -- the router maps that to 422 REQUEST_SCHEMA_INVALID, same as any other
        structural failure (docs/specs/scheduling-api.md section 4)."""
        return SchedulingRequest(
            operating_day=self.operating_day,
            operating_day_timezone=self.operating_day_timezone,
            trips=[t.to_domain() for t in self.trips],
            vehicles=[v.to_domain() for v in self.vehicles],
            drivers=[d.to_domain() for d in self.drivers],
            pairings=[p.to_domain() for p in self.pairings],
            vehicle_type_compatibility={
                _vehicle_type_from_dto(k): {_vehicle_type_from_dto(v) for v in values}
                for k, values in self.vehicle_type_compatibility.items()
            },
        )


# --- from-domain: real dataclasses -> DTOs (docs/specs/frontend.md section 8) -----------------
#
# The reverse of to_domain() above, completing a bidirectional mapping this file already had one
# direction of. Used only by POST /v1/imports/csv to serialize dispatch_api.connectors.csv's
# output SchedulingRequest into the exact same shape /v1/schedules/generate and /simulate already
# accept as a request body -- no new request shape, no duplicated field mapping.


def _vehicle_type_to_dto(value: VehicleType) -> VehicleTypeDTO:
    return value.value


def _qualification_to_dto(value: DriverQualification) -> DriverQualificationDTO:
    return value.value


def _location_dto(location: Location) -> LocationDTO:
    return LocationDTO(
        latitude=location.latitude, longitude=location.longitude, label=location.label
    )


def _window_dto(window: TimeWindow) -> TimeWindowDTO:
    return TimeWindowDTO(start=window.start, end=window.end)


def trip_dto(trip: Trip) -> TripDTO:
    return TripDTO(
        trip_id=str(trip.trip_id),
        pickup_location=_location_dto(trip.pickup_location),
        dropoff_location=_location_dto(trip.dropoff_location),
        pickup_window=_window_dto(trip.pickup_window),
        passenger_count=trip.passenger_count,
        wheelchair_passenger_count=trip.wheelchair_passenger_count,
        required_vehicle_type=_vehicle_type_to_dto(trip.required_vehicle_type),
        required_driver_qualifications=sorted(
            _qualification_to_dto(q) for q in trip.required_driver_qualifications
        ),
        appointment_time=trip.appointment_time,
        dropoff_window=(
            _window_dto(trip.dropoff_window) if trip.dropoff_window is not None else None
        ),
        max_ride_minutes=trip.max_ride_minutes,
        dwell_time_minutes=trip.dwell_time_minutes,
        return_trip_id=str(trip.return_trip_id) if trip.return_trip_id is not None else None,
    )


def vehicle_dto(vehicle: Vehicle) -> VehicleDTO:
    return VehicleDTO(
        vehicle_id=str(vehicle.vehicle_id),
        vehicle_type=_vehicle_type_to_dto(vehicle.vehicle_type),
        seat_capacity=vehicle.seat_capacity,
        wheelchair_capacity=vehicle.wheelchair_capacity,
        availability_window=_window_dto(vehicle.availability_window),
    )


def driver_dto(driver: Driver) -> DriverDTO:
    return DriverDTO(
        driver_id=str(driver.driver_id),
        shift=_window_dto(driver.shift),
        qualifications=sorted(_qualification_to_dto(q) for q in driver.qualifications),
        qualified_vehicle_types=sorted(
            _vehicle_type_to_dto(v) for v in driver.qualified_vehicle_types
        ),
    )


def pairing_dto(pairing: DriverVehiclePairing) -> DriverVehiclePairingDTO:
    return DriverVehiclePairingDTO(
        driver_id=str(pairing.driver_id),
        vehicle_id=str(pairing.vehicle_id),
        start_location=_location_dto(pairing.start_location),
        end_location=(
            _location_dto(pairing.end_location) if pairing.end_location is not None else None
        ),
    )


def scheduling_request_dto(request: SchedulingRequest) -> SchedulingRequestDTO:
    return SchedulingRequestDTO(
        operating_day=request.operating_day,
        operating_day_timezone=request.operating_day_timezone,
        trips=[trip_dto(t) for t in request.trips],
        vehicles=[vehicle_dto(v) for v in request.vehicles],
        drivers=[driver_dto(d) for d in request.drivers],
        pairings=[pairing_dto(p) for p in request.pairings],
        vehicle_type_compatibility={
            _vehicle_type_to_dto(vehicle_type): sorted(
                _vehicle_type_to_dto(compatible) for compatible in compatible_types
            )
            for vehicle_type, compatible_types in request.vehicle_type_compatibility.items()
        },
    )
