"""Typed domain models for the V1 scheduling problem.

Transcribed from the approved spec (GitHub issue #1 — "V1 Scheduling Problem
Definition"). This module defines shape only: no scheduling logic, hard
constraints, or optimizer code lives here (see docs/ARCHITECTURE.md's Phase 3B
decision log entry for what was decided and why while implementing this).

Entity relationships::

    SchedulingRequest
      +-- trips: [Trip] ------+-- pickup_location / dropoff_location: Location
      |                       +-- pickup_window / dropoff_window: TimeWindow
      |                       +-- required_vehicle_type / required_driver_qualifications
      +-- vehicles: [Vehicle] ---- availability_window: TimeWindow
      +-- drivers: [Driver] ------ shift: TimeWindow
      +-- pairings: [DriverVehiclePairing] ---- links a Driver + a Vehicle,
      |                                         start_location / end_location
      +-- vehicle_type_compatibility: {VehicleType: {VehicleType}}

    SchedulingResult
      +-- assignments: [Assignment]         (successfully scheduled trips)
      +-- exceptions: [SchedulingException] ---- violated_constraints: [ConstraintViolation]
"""

from dataclasses import dataclass, fields
from datetime import UTC, date, datetime
from enum import Enum
from typing import TYPE_CHECKING, NewType
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

TripId = NewType("TripId", str)
DriverId = NewType("DriverId", str)
VehicleId = NewType("VehicleId", str)


def _to_aware_utc(value: datetime, field_name: str) -> datetime:
    """Normalize a timezone-aware datetime to UTC.

    Raises ValueError for a naive datetime — this is a structural
    representation rule (see docs/ARCHITECTURE.md's Architectural Decision
    Log entry on DateTime fields / _to_aware_utc), not a business invariant,
    so it belongs at construction time rather than in
    validate_scheduling_request().
    """
    if value.tzinfo is None:
        raise ValueError(f"{field_name} must be timezone-aware (naive datetimes are not accepted)")
    return value.astimezone(UTC)


def _hashable(value: object) -> object:
    """Convert a field value to a hashable equivalent for use in __hash__.

    Mirrors the value-equality semantics dataclass-generated __eq__ already
    uses (set/list/dict equality is content-based, not identity-based), so
    the resulting hash stays consistent with == for the same field content
    regardless of set/dict insertion order.
    """
    if isinstance(value, dict):
        return frozenset((key, _hashable(val)) for key, val in value.items())
    if isinstance(value, set):
        return frozenset(value)
    if isinstance(value, list):
        return tuple(value)
    return value


def _fields_hash(instance: "DataclassInstance") -> int:
    """__hash__ for a frozen dataclass whose eq-fields may include set/list/
    dict values (which have no native __hash__ of their own).

    Hashes the same fields dataclass-generated __eq__ compares (every field
    with compare=True, the default), so a == b still implies hash(a) ==
    hash(b) — Python's hash contract.

    Caveat: these fields remain runtime-mutable despite frozen=True (frozen
    only blocks attribute *reassignment*, not mutation of a field's own
    contents, e.g. `.add()` on a set field) — do not mutate a set/list/dict
    field in place after an instance has been hashed or used as a dict/set
    member.
    """
    return hash(tuple(_hashable(getattr(instance, f.name)) for f in fields(instance) if f.compare))


@dataclass(frozen=True)
class Location:
    latitude: float
    longitude: float
    label: str | None = None


@dataclass(frozen=True)
class TimeWindow:
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "start", _to_aware_utc(self.start, "TimeWindow.start"))
        object.__setattr__(self, "end", _to_aware_utc(self.end, "TimeWindow.end"))


class VehicleType(Enum):
    """Placeholder V1 membership — NOT the production taxonomy.

    The approved spec deferred real membership ("do not invent values at
    implementation time"). These two values exist only so Phase 3B's models
    and tests compile and run. Do not add further values speculatively
    (stretcher, bariatric, oxygen, etc.) — real values come from the
    operator-approved fixtures in Phase 4. See docs/ARCHITECTURE.md's
    Phase 3B decision log entry.
    """

    AMBULATORY = "ambulatory"
    WHEELCHAIR = "wheelchair"


class DriverQualification(Enum):
    """Placeholder V1 membership — NOT the production taxonomy. See VehicleType."""

    WHEELCHAIR_SERVICE = "wheelchair_service"


@dataclass(frozen=True)
class Trip:
    trip_id: TripId
    pickup_location: Location
    dropoff_location: Location
    pickup_window: TimeWindow
    passenger_count: int
    wheelchair_passenger_count: int
    required_vehicle_type: VehicleType
    required_driver_qualifications: set[DriverQualification]
    appointment_time: datetime | None = None
    dropoff_window: TimeWindow | None = None
    max_ride_minutes: int | None = None
    dwell_time_minutes: int | None = None
    return_trip_id: TripId | None = None

    def __post_init__(self) -> None:
        if self.appointment_time is not None:
            object.__setattr__(
                self,
                "appointment_time",
                _to_aware_utc(self.appointment_time, "Trip.appointment_time"),
            )

    def __hash__(self) -> int:
        return _fields_hash(self)


@dataclass(frozen=True)
class Vehicle:
    vehicle_id: VehicleId
    vehicle_type: VehicleType
    seat_capacity: int
    wheelchair_capacity: int
    availability_window: TimeWindow


@dataclass(frozen=True)
class Driver:
    driver_id: DriverId
    shift: TimeWindow
    qualifications: set[DriverQualification]
    qualified_vehicle_types: set[VehicleType]

    def __hash__(self) -> int:
        return _fields_hash(self)


@dataclass(frozen=True)
class DriverVehiclePairing:
    driver_id: DriverId
    vehicle_id: VehicleId
    start_location: Location
    end_location: Location | None = None


type VehicleTypeCompatibility = dict[VehicleType, set[VehicleType]]


@dataclass(frozen=True)
class TravelEstimate:
    duration_seconds: int
    distance_meters: int

    def __post_init__(self) -> None:
        # Structural representation rule (like timezone-aware datetimes), not an IV/HC rule: a
        # travel estimate is a non-negative quantity. A provider that reports a negative value
        # is malformed and must surface as unavailable, never as a negative arc the scheduler
        # could exploit.
        if self.duration_seconds < 0 or self.distance_meters < 0:
            raise ValueError(
                "TravelEstimate must be non-negative, got "
                f"duration_seconds={self.duration_seconds}, distance_meters={self.distance_meters}"
            )


@dataclass(frozen=True)
class SchedulingRequest:
    operating_day: date
    operating_day_timezone: str
    trips: list[Trip]
    vehicles: list[Vehicle]
    drivers: list[Driver]
    pairings: list[DriverVehiclePairing]
    vehicle_type_compatibility: VehicleTypeCompatibility

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.operating_day_timezone)
        except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
            # ZoneInfo raises ZoneInfoNotFoundError for a well-formed but
            # unknown key, ValueError for a malformed key (empty string,
            # absolute path, path traversal), and TypeError for a non-str
            # value — all three mean "not a valid IANA zone id" here.
            raise ValueError(
                "operating_day_timezone is not a valid IANA zone id: "
                f"{self.operating_day_timezone!r}"
            ) from exc

    def __hash__(self) -> int:
        return _fields_hash(self)


class ConstraintType(Enum):
    SEAT_CAPACITY_EXCEEDED = "seat_capacity_exceeded"
    WHEELCHAIR_CAPACITY_EXCEEDED = "wheelchair_capacity_exceeded"
    VEHICLE_TYPE_INCOMPATIBLE = "vehicle_type_incompatible"
    DRIVER_VEHICLE_QUALIFICATION_MISMATCH = "driver_vehicle_qualification_mismatch"
    TRIP_DRIVER_QUALIFICATION_MISMATCH = "trip_driver_qualification_mismatch"
    OUTSIDE_PICKUP_WINDOW = "outside_pickup_window"
    OUTSIDE_DROPOFF_WINDOW = "outside_dropoff_window"
    OUTSIDE_RESOURCE_WINDOW = "outside_resource_window"
    START_OF_DAY_UNREACHABLE = "start_of_day_unreachable"
    INTER_TRIP_UNREACHABLE = "inter_trip_unreachable"
    END_OF_DAY_UNREACHABLE = "end_of_day_unreachable"
    TRAVEL_DURATION_MISMATCH = "travel_duration_mismatch"
    MAX_RIDE_TIME_EXCEEDED = "max_ride_time_exceeded"
    NO_STATICALLY_ELIGIBLE_PAIRING = "no_statically_eligible_pairing"
    RESOURCE_CONTENTION = "resource_contention"
    TRAVEL_ESTIMATE_UNAVAILABLE = "travel_estimate_unavailable"


@dataclass(frozen=True)
class ConstraintViolation:
    """Structured reason a Trip could not be assigned.

    RESOURCE_CONTENTION's extra structured-context fields (conflicting_trip_ids,
    exhausted_pairings) are deliberately NOT included here — the approved V1
    spec (GitHub issue #1) marks them provisional pending Phase 3C's solver
    choice, and they have zero callers until then.
    """

    constraint_type: ConstraintType
    trip_id: TripId
    message: str
    candidate_driver_id: DriverId | None = None
    candidate_vehicle_id: VehicleId | None = None


@dataclass(frozen=True)
class Assignment:
    trip_id: TripId
    driver_id: DriverId
    vehicle_id: VehicleId
    scheduled_pickup_time: datetime
    scheduled_dropoff_time: datetime

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "scheduled_pickup_time",
            _to_aware_utc(self.scheduled_pickup_time, "Assignment.scheduled_pickup_time"),
        )
        object.__setattr__(
            self,
            "scheduled_dropoff_time",
            _to_aware_utc(self.scheduled_dropoff_time, "Assignment.scheduled_dropoff_time"),
        )


@dataclass(frozen=True)
class SchedulingException:
    trip_id: TripId
    violated_constraints: list[ConstraintViolation]

    def __hash__(self) -> int:
        return _fields_hash(self)


@dataclass(frozen=True)
class SchedulingResult:
    operating_day: date
    assignments: list[Assignment]
    exceptions: list[SchedulingException]

    def __hash__(self) -> int:
        return _fields_hash(self)
