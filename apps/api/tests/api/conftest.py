"""Shared fixtures for the api-stage HTTP test suite.

Every test gets a fresh, throwaway SQLite database migrated via the real Alembic chain (never a
hand-written CREATE TABLE script), two seeded organizations with one API credential each
(docs/specs/access-control.md section 15), and a fake, network-free TravelTimeProvider injected
through FastAPI's dependency-override mechanism -- no test in this suite makes a real network
call. `client` authenticates as ORG_A by default; `client_for(credential)` builds a client for
either organization; `anonymous_client` sends no credential.
"""

import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api import create_app
from dispatch_api.api.auth import generate_api_token, hash_api_token
from dispatch_api.api.dependencies import get_db_session, get_travel_time_provider
from dispatch_api.api.persistence.repository import insert_api_credential, insert_organization
from dispatch_api.api.persistence.session import build_engine, build_session_factory
from dispatch_api.travel import TravelTimeProvider
from tests.fakes import FakeTravelTimeProvider

_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


@dataclass(frozen=True)
class SeededCredential:
    """A bootstrapped organization + credential. `token` is the raw bearer secret, held only by
    the test process (exactly as an operator would hold it after the bootstrap CLI printed it)."""

    organization_id: uuid.UUID
    organization_name: str
    credential_id: uuid.UUID
    actor_id: str
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def seed_credential(
    session_factory: sessionmaker[Session], *, organization_name: str, actor_id: str
) -> SeededCredential:
    """Creates an organization and one credential through the same repository primitives the
    bootstrap CLI uses. Only the token's SHA-256 hash is persisted."""
    token = generate_api_token()
    organization_id = uuid.uuid4()
    credential_id = uuid.uuid4()
    session = session_factory()
    try:
        insert_organization(session, organization_id=organization_id, name=organization_name)
        insert_api_credential(
            session,
            credential_id=credential_id,
            organization_id=organization_id,
            token_hash=hash_api_token(token),
            actor_id=actor_id,
        )
        session.commit()
    finally:
        session.close()
    return SeededCredential(
        organization_id=organization_id,
        organization_name=organization_name,
        credential_id=credential_id,
        actor_id=actor_id,
        token=token,
    )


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
def org_a(migrated_session_factory: sessionmaker[Session]) -> SeededCredential:
    return seed_credential(
        migrated_session_factory, organization_name="org-a", actor_id="org-a-operator"
    )


@pytest.fixture
def org_b(migrated_session_factory: sessionmaker[Session]) -> SeededCredential:
    return seed_credential(
        migrated_session_factory, organization_name="org-b", actor_id="org-b-operator"
    )


ClientFor = Callable[..., TestClient]


@pytest.fixture
def client_for(
    migrated_session_factory: sessionmaker[Session],
) -> Iterator[ClientFor]:
    """`client_for(credential, provider=None)` builds an authenticated client over the shared
    migrated database. `client_for(None)` builds an anonymous one. Every client shares one
    database, so a proposal generated through one client is visible (to its own organization)
    through the next."""
    opened: list[TestClient] = []

    def _get_db_session() -> Iterator[Session]:
        session = migrated_session_factory()
        try:
            yield session
        finally:
            session.close()

    def _make(
        credential: SeededCredential | None, provider: TravelTimeProvider | None = None
    ) -> TestClient:
        app = create_app()
        injected = provider if provider is not None else FakeTravelTimeProvider()
        app.dependency_overrides[get_db_session] = _get_db_session
        app.dependency_overrides[get_travel_time_provider] = lambda: injected
        # raise_server_exceptions=False: this app's own exception handlers always turn an
        # unhandled exception into a proper mapped response (docs/specs/scheduling-api.md
        # section 4); tests assert on that response rather than on TestClient's default
        # behavior of re-raising the original exception for the test process to see.
        test_client = TestClient(app, raise_server_exceptions=False)
        if credential is not None:
            test_client.headers.update(credential.headers)
        test_client.__enter__()
        opened.append(test_client)
        return test_client

    try:
        yield _make
    finally:
        for test_client in opened:
            test_client.__exit__(None, None, None)


@pytest.fixture
def client(client_for: ClientFor, org_a: SeededCredential) -> TestClient:
    """The default client: authenticated as ORG_A with the default fake provider."""
    return client_for(org_a)


@pytest.fixture
def client_b(client_for: ClientFor, org_b: SeededCredential) -> TestClient:
    return client_for(org_b)


@pytest.fixture
def anonymous_client(client_for: ClientFor) -> TestClient:
    return client_for(None)


@pytest.fixture
def client_factory(
    client_for: ClientFor, org_a: SeededCredential
) -> Callable[[TravelTimeProvider], TestClient]:
    """Backwards-compatible shape used by the routing-snapshot tests: a caller-chosen travel
    provider, authenticated as ORG_A."""
    return lambda provider: client_for(org_a, provider)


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
