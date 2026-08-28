"""One test per docs/specs/scheduling-api.md section 4 error-mapping row. Asserts exact status/
code and that no stack trace/vendor detail ever appears in the body.
"""

import pytest
from fastapi.testclient import TestClient

from dispatch_api.explanations import ExplanationInternalError
from dispatch_api.independent_validator import ValidationViolation, ValidationViolationCode
from dispatch_api.optimizer import OptimizerInternalError
from dispatch_api.services.errors import (
    ExplanationGenerationFailedError,
    ScheduleGenerationFailedError,
    ScheduleValidationFailedError,
)
from dispatch_api.services.types import CorrelationId

from .conftest import first_trip, small_request_body


def test_iv1_iv9_failure_maps_to_422_schedule_command_invalid(client: TestClient) -> None:
    body = small_request_body()
    first_trip(body)["passenger_count"] = 0  # IV-invalid: below minimum

    response = client.post("/v1/schedules/generate", json=body)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "SCHEDULE_COMMAND_INVALID"
    assert error["correlation_id"]
    assert "Traceback" not in str(response.json())


def test_optimizer_failure_maps_to_500(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    def failing_generate(command: object, provider: object) -> None:
        raise ScheduleGenerationFailedError(
            correlation_id=CorrelationId("c-1"), cause=OptimizerInternalError("boom")
        )

    monkeypatch.setattr("dispatch_api.api.routers.schedules.generate_schedule", failing_generate)

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "SCHEDULE_GENERATION_FAILED"
    assert "boom" not in str(response.json())
    assert "Traceback" not in str(response.json())


def test_independent_validation_failure_maps_to_500(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    def failing_generate(command: object, provider: object) -> None:
        raise ScheduleValidationFailedError(
            correlation_id=CorrelationId("c-1"),
            violations=(ValidationViolation(code=ValidationViolationCode.UNKNOWN_TRIP_ID),),
        )

    monkeypatch.setattr("dispatch_api.api.routers.schedules.generate_schedule", failing_generate)

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "SCHEDULE_VALIDATION_FAILED"


def test_explanation_failure_maps_to_500(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    def failing_generate(command: object, provider: object) -> None:
        raise ExplanationGenerationFailedError(
            correlation_id=CorrelationId("c-1"), cause=ExplanationInternalError("boom")
        )

    monkeypatch.setattr("dispatch_api.api.routers.schedules.generate_schedule", failing_generate)

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "EXPLANATION_GENERATION_FAILED"


def test_persistence_failure_maps_to_500(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    def failing_insert_proposal(*args: object, **kwargs: object) -> None:
        raise RuntimeError("simulated DB outage")

    monkeypatch.setattr(
        "dispatch_api.api.routers.schedules.insert_proposal", failing_insert_proposal
    )

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "PERSISTENCE_FAILED"
    assert "simulated DB outage" not in str(response.json())


def test_unexpected_exception_maps_to_internal_error(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    def exploding_generate(command: object, provider: object) -> None:
        raise RuntimeError("totally unexpected")

    monkeypatch.setattr("dispatch_api.api.routers.schedules.generate_schedule", exploding_generate)

    response = client.post("/v1/schedules/generate", json=small_request_body())

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert "totally unexpected" not in str(response.json())
    assert "Traceback" not in str(response.json())
