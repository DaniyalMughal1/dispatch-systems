"""Database engine/session factory (docs/specs/scheduling-api.md section 7/12).

DISPATCH_DATABASE_URL selects the target database (production: PostgreSQL via psycopg;
default local/test: SQLite). Schema state is defined exclusively by the Alembic migration
history under apps/api/migrations/ -- Base.metadata.create_all() is never used as a runtime or
production strategy anywhere in this package.
"""

import os
from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

_DEFAULT_SQLITE_URL = "sqlite:///./dispatch_api.db"


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or os.environ.get("DISPATCH_DATABASE_URL", _DEFAULT_SQLITE_URL)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """FastAPI dependency: yields one Session per request, always closed afterward."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
