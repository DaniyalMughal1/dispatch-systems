"""GET /healthz (docs/specs/scheduling-api.md section 2, D7).

Process/container liveness only: no scheduling work, no TravelTimeProvider/Google call, no
database read, no configuration/version dump, no business logic. No readiness/deep-dependency
probing -- not demonstrated as needed this stage.
"""

from fastapi import APIRouter

from ..dto.health import HealthResponseDTO

router = APIRouter(tags=["health"])


@router.get("/healthz", status_code=200, operation_id="healthCheck")
def health_check() -> HealthResponseDTO:
    return HealthResponseDTO(status="ok")
