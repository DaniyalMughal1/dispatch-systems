"""The live demo API: bounded input, rate limiting, caching, honest errors, no writes."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from demo_site import server


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DEMO_RATE_BURST", "100")
        mp.setenv("DEMO_RATE_SECONDS", "60")
        mp.setenv("DEMO_ALLOWED_ORIGINS", "http://localhost:3000")
        app = server.create_app()
        with TestClient(app) as test_client:
            yield test_client


def test_health_reports_the_recorded_router_not_google(client: TestClient) -> None:
    body = client.get("/healthz").json()
    assert body["status"] == "ok"
    assert body["travel"]["provider_name"] == "osrm"


def test_a_typed_edit_is_solved_live_validated_and_cached(client: TestClient) -> None:
    payload = {"scenario": "toronto-day", "changes": [{"type": "trip_exclusion", "trip_id": "T19"}]}
    first = client.post("/v1/demo/solve", json=payload)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["source"] == "live" and body["cache"] == "miss"
    assert body["validation"]["valid"] and body["solver"]["status"] == "OPTIMAL"
    assert body["what_if"]["change_facts"][0]["change_code"] == "TRIP_EXCLUDED"
    assert "T19" not in {a["trip"] for a in body["assignments"]}
    assert body["comparison"]["candidate_metrics"]["scheduled_count"] == len(body["assignments"])
    assert isinstance(body["geometry"], dict) and body["geometry"]
    second = client.post("/v1/demo/solve", json=payload)
    assert second.json()["cache"] == "hit"
    assert second.json()["proposal_fingerprint"] == body["proposal_fingerprint"]


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (
            {"scenario": "toronto-day", "changes": [{"type": "trip_exclusion", "trip_id": "X"}]},
            "INVALID_CHANGE",
        ),
        ({"scenario": "elsewhere", "changes": []}, "INVALID_REQUEST"),
        ({"scenario": "toronto-day", "changes": [], "extra": 1}, "INVALID_REQUEST"),
        ({"scenario": "toronto-day", "changes": []}, "INVALID_CHANGE"),
        ({"scenario": "toronto-day", "new_trip": "L99"}, "INVALID_CHANGE"),
    ],
)
def test_bad_input_is_rejected_before_any_solve(
    client: TestClient, payload: dict[str, object], code: str
) -> None:
    response = client.post("/v1/demo/solve", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


def test_oversized_bodies_are_refused(client: TestClient) -> None:
    response = client.post(
        "/v1/demo/solve",
        content=b"{" + b" " * 9000 + b"}",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413


def test_a_client_is_rate_limited_after_its_burst() -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DEMO_RATE_BURST", "2")
        mp.setenv("DEMO_RATE_SECONDS", "3600")
        app = server.create_app()
        with TestClient(app) as limited:
            bad = {"scenario": "toronto-day", "changes": [{"type": "nope"}]}
            assert limited.post("/v1/demo/solve", json=bad).status_code == 422
            assert limited.post("/v1/demo/solve", json=bad).status_code == 422
            blocked = limited.post("/v1/demo/solve", json=bad)
            assert blocked.status_code == 429
            assert int(blocked.headers["retry-after"]) > 0
