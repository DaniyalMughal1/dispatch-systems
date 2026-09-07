"""Shared fixtures for the api-stage HTTP test suite.

Every test gets a fresh, throwaway SQLite database migrated via the real Alembic chain (never a
hand-written CREATE TABLE script) and a fake, network-free TravelTimeProvider injected through
FastAPI's dependency-override mechanism -- no test in this suite makes a real network call.
"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api import create_app
from dispatch_api.api.dependencies import get_db_session, get_travel_time_provider
from dispatch_api.api.persistence.session import build_engine, build_session_factory
from dispatch_api.travel import TravelTimeProvider
from tests.fakes import FakeTravelTimeProvider

_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'test_dispatch_api.db'}"


@pytest.fixture
def migrated_session_factory(db_url: str) -> sessionmaker[Session]:
    config = Config(str(_ALEMBIC_INI))
    config.set_main_option("script_location", str(_MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(config, "head")
    engine = build_engine(db_url)
    return build_session_factory(engine)


@pytest.fixture
def client(migrated_session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    app = create_app()

    def _get_db_session() -> Iterator[Session]:
        session = migrated_session_factory()
        try:
            yield session
        finally:
            session.close()

    def _get_travel_time_provider() -> FakeTravelTimeProvider:
        return FakeTravelTimeProvider()

    app.dependency_overrides[get_db_session] = _get_db_session
    app.dependency_overrides[get_travel_time_provider] = _get_travel_time_provider
    # raise_server_exceptions=False: this app's own exception handlers always turn an
    # unhandled exception into a proper mapped response (docs/specs/scheduling-api.md section
    # 4); tests assert on that response rather than on TestClient's default behavior of
    # re-raising the original exception for the test process to see.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def client_factory(
    migrated_session_factory: sessionmaker[Session],
) -> Iterator[Callable[[TravelTimeProvider], TestClient]]:
    """Builds a client over the same migrated database with a caller-chosen travel provider --
    for tests that need a specific provider (unavailable legs, drifted durations, an undescribed
    provider) rather than the default FakeTravelTimeProvider. Every client shares one database,
    so a proposal generated through one client is visible through the next."""
    opened: list[TestClient] = []

    def _get_db_session() -> Iterator[Session]:
        session = migrated_session_factory()
        try:
            yield session
        finally:
            session.close()

    def _make(provider: TravelTimeProvider) -> TestClient:
        app = create_app()
        app.dependency_overrides[get_db_session] = _get_db_session
        app.dependency_overrides[get_travel_time_provider] = lambda: provider
        test_client = TestClient(app, raise_server_exceptions=False)
        test_client.__enter__()
        opened.append(test_client)
        return test_client

    try:
        yield _make
    finally:
        for test_client in opened:
            test_client.__exit__(None, None, None)


@pytest.fixture
def db_session(migrated_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = migrated_session_factory()
    try:
        yield session
    finally:
        session.close()


def first_trip(body: dict[str, object]) -> dict[str, object]:
    """Typed access to body["trips"][0] for tests that mutate one field -- avoids repeating the
    same isinstance-narrowing boilerplate in every test that needs to perturb a trip field."""
    trips = body["trips"]
    assert isinstance(trips, list)
    trip = trips[0]
    assert isinstance(trip, dict)
    return trip


def small_request_body() -> dict[str, object]:
    """A minimal, valid SchedulingRequestDTO body -- one trip, one vehicle, one driver, one
    pairing, mirroring the `tiny` sample dataset's shape."""
    return {
        "operating_day": "2026-05-01",
        "operating_day_timezone": "UTC",
        "trips": [
            {
                "trip_id": "trip-1",
                "pickup_location": {"latitude": 43.65, "longitude": -79.38},
                "dropoff_location": {"latitude": 43.66, "longitude": -79.39},
                "pickup_window": {
                    "start": "2026-05-01T08:00:00+00:00",
                    "end": "2026-05-01T09:00:00+00:00",
                },
                "passenger_count": 1,
                "wheelchair_passenger_count": 0,
                "required_vehicle_type": "ambulatory",
            }
        ],
        "vehicles": [
            {
                "vehicle_id": "vehicle-1",
                "vehicle_type": "ambulatory",
                "seat_capacity": 4,
                "wheelchair_capacity": 2,
                "availability_window": {
                    "start": "2026-05-01T06:00:00+00:00",
                    "end": "2026-05-01T20:00:00+00:00",
                },
            }
        ],
        "drivers": [
            {
                "driver_id": "driver-1",
                "shift": {"start": "2026-05-01T06:00:00+00:00", "end": "2026-05-01T20:00:00+00:00"},
                "qualified_vehicle_types": ["ambulatory"],
            }
        ],
        "pairings": [
            {
                "driver_id": "driver-1",
                "vehicle_id": "vehicle-1",
                "start_location": {"latitude": 43.645, "longitude": -79.375},
            }
        ],
        "vehicle_type_compatibility": {"ambulatory": ["ambulatory"], "wheelchair": ["wheelchair"]},
    }
