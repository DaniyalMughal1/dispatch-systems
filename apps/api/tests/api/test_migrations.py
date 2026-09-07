"""Permanent Alembic migration regression coverage
(docs/specs/database-persistence-completion.md item 2).

Replaces reliance on manual upgrade/downgrade/upgrade verification alone -- this is the
apps/api/tests/api/test_migrations.py file the original scheduling-api spec's file plan named
but never got created. SQLite-only, default tier -- the existing opt-in
apps/api/tests/api/live_db/test_postgres_integration.py already covers the same cycle against
real PostgreSQL and is unchanged by this file.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from dispatch_api.api.persistence.session import build_engine

_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"

_TABLES = {
    "scheduling_requests",
    "proposals",
    "idempotency_records",
    "audit_events",
    "manual_overrides",
    "approvals",
    "exports",
    "routing_snapshots",
    "organizations",
    "api_credentials",
}


def _config(db_url: str) -> Config:
    config = Config(str(_ALEMBIC_INI))
    config.set_main_option("script_location", str(_MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", db_url)
    return config


def _current_heads(db_url: str) -> tuple[str, ...]:
    engine = build_engine(db_url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection)
            return tuple(context.get_current_heads())
    finally:
        engine.dispose()


def _existing_tables(db_url: str) -> set[str]:
    engine = build_engine(db_url)
    try:
        with engine.connect() as connection:
            return set(inspect(connection).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_downgrade_upgrade_reaches_expected_states(db_url: str) -> None:
    config = _config(db_url)
    script = ScriptDirectory.from_config(config)
    head_revision = script.get_current_head()
    assert head_revision is not None

    command.upgrade(config, "head")
    assert _current_heads(db_url) == (head_revision,)
    assert _TABLES <= _existing_tables(db_url)

    command.downgrade(config, "base")
    # Walks the full chain back down (now two migrations: 0001 initial schema, 0002
    # manual_overrides) to the pre-migration state: no head revision, and none of the
    # api-stage tables present.
    assert _current_heads(db_url) == ()
    tables_after_downgrade = _existing_tables(db_url)
    assert not (_TABLES & tables_after_downgrade)

    command.upgrade(config, "head")
    assert _current_heads(db_url) == (head_revision,)
    assert _TABLES <= _existing_tables(db_url)
