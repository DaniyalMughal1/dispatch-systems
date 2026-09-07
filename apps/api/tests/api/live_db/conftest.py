"""Shared opt-in PostgreSQL fixtures for tests/api/live_db/ (docs/specs/scheduling-api.md
sections 9, 15, D9; docs/specs/manual-overrides.md's PostgreSQL verification).

Extracted from test_postgres_integration.py so test_manual_overrides_postgres.py can reuse the
identical schema-reset/migrate machinery rather than a second integration harness. Skips cleanly
with no `DISPATCH_TEST_POSTGRES_URL` configured, never blocks default CI (mirrors the existing
`live_provider` opt-in-marker precedent).
"""

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from dispatch_api.api.persistence.session import build_engine, build_session_factory
from tests.api.conftest import SeededCredential, seed_credential

pytestmark = pytest.mark.live_db

_MIGRATIONS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "migrations"
)
_ALEMBIC_INI = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "alembic.ini"
)


def _postgres_url() -> str | None:
    return os.environ.get("DISPATCH_TEST_POSTGRES_URL")


@pytest.fixture
def postgres_url() -> str:
    url = _postgres_url()
    if not url:
        pytest.skip("DISPATCH_TEST_POSTGRES_URL not configured -- opt-in test, not run by default")
    return url


def _alembic_config(postgres_url: str) -> Config:
    config = Config(_ALEMBIC_INI)
    config.set_main_option("script_location", _MIGRATIONS_DIR)
    config.set_main_option("sqlalchemy.url", postgres_url)
    return config


@pytest.fixture
def migrated_postgres_session_factory(postgres_url: str) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(postgres_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    command.upgrade(_alembic_config(postgres_url), "head")

    yield build_session_factory(engine)
    engine.dispose()


@pytest.fixture
def postgres_credential(
    migrated_postgres_session_factory: sessionmaker[Session],
) -> SeededCredential:
    """One organization + credential in the live Postgres database (docs/specs/
    access-control.md); every postgres_client fixture authenticates with it."""
    return seed_credential(
        migrated_postgres_session_factory, organization_name="pg-org", actor_id="pg-operator"
    )
