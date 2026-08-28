from typing import Literal

from pydantic import BaseModel


class HealthResponseDTO(BaseModel):
    status: Literal["ok"] = "ok"
