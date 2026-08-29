"""DTOs for POST /v1/schedules/{proposal_id}/overrides/simulate
(docs/specs/manual-overrides.md sections 4, 13).

A Pydantic discriminated union over the nine V1 change types (`change_type` tag per variant) --
not a generic JSON Patch shape. Each variant's to_domain() mirrors TripDTO.to_domain()'s exact
pattern: a pure, lossless mapping to dispatch_api.overrides' domain dataclasses.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from dispatch_api.models import DriverId, TimeWindow, TripId, VehicleId, VehicleType
from dispatch_api.overrides import (
    DriverShiftOverride,
    OverrideChangeFact,
    TripAppointmentTimeOverride,
    TripDropoffWindowOverride,
    TripExclusionOverride,
    TripPassengerCountOverride,
    TripPickupWindowOverride,
    TripRequiredVehicleTypeOverride,
    TripWheelchairPassengerCountOverride,
    VehicleAvailabilityWindowOverride,
)

from .common import TimeWindowDTO, VehicleTypeDTO
from .schedule_result import ScheduleProposalResponseDTO


def _window_to_domain(dto: TimeWindowDTO) -> TimeWindow:
    return TimeWindow(start=dto.start, end=dto.end)


class TripPickupWindowOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["trip_pickup_window"]
    trip_id: str
    new_pickup_window: TimeWindowDTO

    def to_domain(self) -> TripPickupWindowOverride:
        return TripPickupWindowOverride(
            trip_id=TripId(self.trip_id),
            new_pickup_window=_window_to_domain(self.new_pickup_window),
        )


class TripDropoffWindowOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["trip_dropoff_window"]
    trip_id: str
    new_dropoff_window: TimeWindowDTO | None

    def to_domain(self) -> TripDropoffWindowOverride:
        return TripDropoffWindowOverride(
            trip_id=TripId(self.trip_id),
            new_dropoff_window=(
                _window_to_domain(self.new_dropoff_window)
                if self.new_dropoff_window is not None
                else None
            ),
        )


class TripAppointmentTimeOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["trip_appointment_time"]
    trip_id: str
    new_appointment_time: datetime | None

    def to_domain(self) -> TripAppointmentTimeOverride:
        return TripAppointmentTimeOverride(
            trip_id=TripId(self.trip_id), new_appointment_time=self.new_appointment_time
        )


class TripRequiredVehicleTypeOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["trip_required_vehicle_type"]
    trip_id: str
    new_required_vehicle_type: VehicleTypeDTO

    def to_domain(self) -> TripRequiredVehicleTypeOverride:
        return TripRequiredVehicleTypeOverride(
            trip_id=TripId(self.trip_id),
            new_required_vehicle_type=VehicleType(self.new_required_vehicle_type),
        )


class TripPassengerCountOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["trip_passenger_count"]
    trip_id: str
    new_passenger_count: int

    def to_domain(self) -> TripPassengerCountOverride:
        return TripPassengerCountOverride(
            trip_id=TripId(self.trip_id), new_passenger_count=self.new_passenger_count
        )


class TripWheelchairPassengerCountOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["trip_wheelchair_passenger_count"]
    trip_id: str
    new_wheelchair_passenger_count: int

    def to_domain(self) -> TripWheelchairPassengerCountOverride:
        return TripWheelchairPassengerCountOverride(
            trip_id=TripId(self.trip_id),
            new_wheelchair_passenger_count=self.new_wheelchair_passenger_count,
        )


class TripExclusionOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["trip_exclusion"]
    trip_id: str

    def to_domain(self) -> TripExclusionOverride:
        return TripExclusionOverride(trip_id=TripId(self.trip_id))


class VehicleAvailabilityWindowOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["vehicle_availability_window"]
    vehicle_id: str
    new_availability_window: TimeWindowDTO

    def to_domain(self) -> VehicleAvailabilityWindowOverride:
        return VehicleAvailabilityWindowOverride(
            vehicle_id=VehicleId(self.vehicle_id),
            new_availability_window=_window_to_domain(self.new_availability_window),
        )


class DriverShiftOverrideDTO(BaseModel):
    model_config = {"extra": "forbid"}

    change_type: Literal["driver_shift"]
    driver_id: str
    new_shift: TimeWindowDTO

    def to_domain(self) -> DriverShiftOverride:
        return DriverShiftOverride(
            driver_id=DriverId(self.driver_id), new_shift=_window_to_domain(self.new_shift)
        )


OverrideChangeDTO = Annotated[
    TripPickupWindowOverrideDTO
    | TripDropoffWindowOverrideDTO
    | TripAppointmentTimeOverrideDTO
    | TripRequiredVehicleTypeOverrideDTO
    | TripPassengerCountOverrideDTO
    | TripWheelchairPassengerCountOverrideDTO
    | TripExclusionOverrideDTO
    | VehicleAvailabilityWindowOverrideDTO
    | DriverShiftOverrideDTO,
    Field(discriminator="change_type"),
]


class ManualOverrideRequestDTO(BaseModel):
    model_config = {"extra": "forbid"}

    baseline_proposal_fingerprint: str
    changes: list[OverrideChangeDTO] = Field(min_length=1)
    reason: str | None = None


class OverrideChangeFactDTO(BaseModel):
    change_code: str
    entity_type: str
    entity_id: str
    old_value: str
    new_value: str | None


class ManualOverrideResponseDTO(BaseModel):
    override_id: uuid.UUID
    baseline_proposal_id: uuid.UUID
    simulation_proposal: ScheduleProposalResponseDTO
    change_facts: list[OverrideChangeFactDTO]


def override_change_fact_dto(fact: OverrideChangeFact) -> OverrideChangeFactDTO:
    return OverrideChangeFactDTO(
        change_code=fact.change_code,
        entity_type=fact.entity_type,
        entity_id=fact.entity_id,
        old_value=fact.old_value,
        new_value=fact.new_value,
    )
