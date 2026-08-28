"""Composition root: constructs shared, request-independent resources once and injects them
via FastAPI's Depends (docs/specs/scheduling-api.md section 12).

GoogleRoutesTravelTimeProvider is constructed exactly once here, never per-request, never
inside a route handler's own business code. Tests override get_travel_time_provider/get_db_session
via FastAPI's dependency-override mechanism -- the default test suite never makes a real network
call.
"""

from collections.abc import Iterator

from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.production_travel import GoogleRoutesTravelTimeProvider
from dispatch_api.travel import TravelTimeProvider

from .persistence.session import build_engine, build_session_factory

_engine = build_engine()
_session_factory: sessionmaker[Session] = build_session_factory(_engine)
_travel_provider: TravelTimeProvider | None = None


def get_db_session() -> Iterator[Session]:
    session = _session_factory()
    try:
        yield session
    finally:
        session.close()


def get_travel_time_provider() -> TravelTimeProvider:
    global _travel_provider
    if _travel_provider is None:
        _travel_provider = GoogleRoutesTravelTimeProvider()
    return _travel_provider
