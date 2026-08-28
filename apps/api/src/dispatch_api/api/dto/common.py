"""Shared HTTP DTO primitives (docs/specs/scheduling-api.md section 3).

Deliberately separate from dispatch_api.models -- these enforce only structural validity
(types, required-ness); every business rule stays in dispatch_api.validation/independent_validator.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

VehicleTypeDTO = Literal["ambulatory", "wheelchair"]
DriverQualificationDTO = Literal["wheelchair_service"]


class LocationDTO(BaseModel):
    model_config = {"extra": "forbid"}

    latitude: float
    longitude: float
    label: str | None = None


class TimeWindowDTO(BaseModel):
    model_config = {"extra": "forbid"}

    start: datetime  # Pydantic rejects a malformed/naive-ambiguous value structurally (422)
    end: datetime
