"""Tests for GET /healthz (docs/specs/scheduling-api.md D7)."""

from fastapi.testclient import TestClient

from dispatch_api.api import create_app
from dispatch_api.api.dependencies import get_db_session, get_travel_time_provider


def test_healthz_returns_ok_with_no_business_logic() -> None:
    """No DB/provider dependency is overridden here -- if /healthz touched either, this test
    would fail with a real (unconfigured) DB/provider error instead of returning 200."""
    app = create_app()

    def _fail_db_session():  # type: ignore[no-untyped-def]
        raise AssertionError("/healthz must not touch the database")

    def _fail_provider():  # type: ignore[no-untyped-def]
        raise AssertionError("/healthz must not touch the travel provider")

    app.dependency_overrides[get_db_session] = _fail_db_session
    app.dependency_overrides[get_travel_time_provider] = _fail_provider

    with TestClient(app) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
