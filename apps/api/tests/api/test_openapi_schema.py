"""OpenAPI contract stability tests (docs/specs/scheduling-api.md section 16)."""

from dispatch_api.api import create_app

_EXPECTED_OPERATION_IDS = {
    ("/v1/schedules/generate", "post"): "generateScheduleV1",
    ("/v1/schedules/simulate", "post"): "simulateScheduleV1",
    ("/v1/schedules/compare", "post"): "compareSchedulesV1",
    ("/v1/schedules/{proposal_id}", "get"): "getScheduleProposalV1",
    ("/v1/schedules", "get"): "listScheduleProposalsV1",
    ("/healthz", "get"): "healthCheck",
}


def test_operation_ids_are_stable() -> None:
    schema = create_app().openapi()

    for (path, method), expected_operation_id in _EXPECTED_OPERATION_IDS.items():
        assert schema["paths"][path][method]["operationId"] == expected_operation_id


def test_every_documented_response_has_a_registered_schema() -> None:
    schema = create_app().openapi()

    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            for status_code, response in operation["responses"].items():
                if status_code == "422":
                    continue  # FastAPI's own default validation-error schema
                content = response.get("content")
                assert content is not None, (
                    f"{method.upper()} {path} -> {status_code} has no schema"
                )
                assert "application/json" in content
