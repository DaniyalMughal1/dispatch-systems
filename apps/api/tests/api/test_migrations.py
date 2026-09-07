"""Permanent Alembic migration regression coverage
(docs/specs/database-persistence-completion.md item 2).

Replaces reliance on manual upgrade/downgrade/upgrade verification alone -- this is the
apps/api/tests/api/test_migrations.py file the original scheduling-api spec's file plan named
but never got created. SQLite-only, default tier -- the existing opt-in
apps/api/tests/api/live_db/test_postgres_integration.py already covers the same cycle against
real PostgreSQL and is unchanged by this file.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from dispatch_api.api import create_app
from dispatch_api.api.dependencies import get_db_session, get_travel_time_provider
from dispatch_api.api.persistence.legacy import LEGACY_ORGANIZATION_ID, LEGACY_ORGANIZATION_NAME
from dispatch_api.api.persistence.models import (
    ApiCredentialRow,
    ApprovalRow,
    AuditEventRow,
    ExportRow,
    IdempotencyRecordRow,
    ManualOverrideRow,
    OrganizationRow,
    ProposalRow,
    RoutingSnapshotRow,
    SchedulingRequestRow,
)
from dispatch_api.api.persistence.session import build_engine, build_session_factory
from scripts.bootstrap_api_credential import bootstrap
from tests.fakes import FakeTravelTimeProvider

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


# --- legacy data assignment (docs/specs/access-control.md sections 7, 20) ------------------------


def _legacy_graph_at_0005(db_url: str) -> dict[str, uuid.UUID]:
    """Inserts a complete pre-access-control graph through the 0005 schema (Core tables, so the
    dialect's own Uuid/JSON/DateTime formatting applies exactly as the old code's would have):
    request, proposal, routing snapshot, approval, export, override trace, audit event, and a
    settled idempotency record."""
    engine = build_engine(db_url)
    now = datetime.now(UTC)
    ids = {
        "proposal": uuid.uuid4(),
        "derived": uuid.uuid4(),
        "approval": uuid.uuid4(),
        "export": uuid.uuid4(),
        "snapshot": uuid.uuid4(),
        "override": uuid.uuid4(),
        "event": uuid.uuid4(),
    }
    fp = "legacy-input-fingerprint"
    requests = sa.table(
        "scheduling_requests",
        sa.column("input_fingerprint", sa.Text()),
        sa.column("operating_day", sa.Date()),
        sa.column("fingerprint_schema_version", sa.Text()),
        sa.column("canonical_request_json", sa.JSON()),
        sa.column("first_seen_at", sa.DateTime(timezone=True)),
    )
    proposals = sa.table(
        "proposals",
        sa.column("proposal_id", sa.Uuid()),
        sa.column("proposal_version", sa.Integer()),
        sa.column("kind", sa.Text()),
        sa.column("input_fingerprint", sa.Text()),
        sa.column("proposal_fingerprint", sa.Text()),
        sa.column("objective_set", sa.Text()),
        sa.column("fingerprint_schema_version", sa.Text()),
        sa.column("api_version", sa.Text()),
        sa.column("correlation_id", sa.Text()),
        sa.column("canonical_schedule_json", sa.JSON()),
        sa.column("canonical_explanation_json", sa.JSON()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    snapshots = sa.table(
        "routing_snapshots",
        sa.column("routing_snapshot_id", sa.Uuid()),
        sa.column("proposal_id", sa.Uuid()),
        sa.column("routing_snapshot_fingerprint", sa.Text()),
        sa.column("routing_snapshot_schema_version", sa.Text()),
        sa.column("provider_name", sa.Text()),
        sa.column("provider_version", sa.Text()),
        sa.column("routing_mode", sa.Text()),
        sa.column("leg_count", sa.Integer()),
        sa.column("unavailable_leg_count", sa.Integer()),
        sa.column("canonical_legs_json", sa.JSON()),
        sa.column("resolved_at", sa.DateTime(timezone=True)),
    )
    approvals = sa.table(
        "approvals",
        sa.column("approval_id", sa.Uuid()),
        sa.column("proposal_id", sa.Uuid()),
        sa.column("proposal_version", sa.Integer()),
        sa.column("proposal_fingerprint", sa.Text()),
        sa.column("input_fingerprint", sa.Text()),
        sa.column("approved_at", sa.DateTime(timezone=True)),
        sa.column("correlation_id", sa.Text()),
        sa.column("actor_id", sa.Text()),
        sa.column("note", sa.Text()),
    )
    exports = sa.table(
        "exports",
        sa.column("export_id", sa.Uuid()),
        sa.column("proposal_id", sa.Uuid()),
        sa.column("approval_id", sa.Uuid()),
        sa.column("export_type", sa.Text()),
        sa.column("export_schema_version", sa.Text()),
        sa.column("generated_at", sa.DateTime(timezone=True)),
        sa.column("correlation_id", sa.Text()),
        sa.column("content_sha256", sa.Text()),
        sa.column("outcome", sa.Text()),
    )
    overrides = sa.table(
        "manual_overrides",
        sa.column("override_id", sa.Uuid()),
        sa.column("baseline_proposal_id", sa.Uuid()),
        sa.column("baseline_proposal_fingerprint", sa.Text()),
        sa.column("resulting_simulation_proposal_id", sa.Uuid()),
        sa.column("submitted_at", sa.DateTime(timezone=True)),
        sa.column("correlation_id", sa.Text()),
        sa.column("actor_id", sa.Text()),
        sa.column("reason", sa.Text()),
        sa.column("override_command_json", sa.JSON()),
        sa.column("outcome", sa.Text()),
        sa.column("error_code", sa.Text()),
    )
    events = sa.table(
        "audit_events",
        sa.column("event_id", sa.Uuid()),
        sa.column("event_type", sa.Text()),
        sa.column("occurred_at", sa.DateTime(timezone=True)),
        sa.column("correlation_id", sa.Text()),
        sa.column("caller_type", sa.Text()),
        sa.column("actor_id", sa.Text()),
        sa.column("api_version", sa.Text()),
        sa.column("input_fingerprint", sa.Text()),
        sa.column("proposal_id", sa.Uuid()),
        sa.column("proposal_version", sa.Integer()),
        sa.column("proposal_fingerprint", sa.Text()),
        sa.column("outcome", sa.Text()),
        sa.column("error_code", sa.Text()),
    )
    idempotency = sa.table(
        "idempotency_records",
        sa.column("idempotency_key", sa.Text()),
        sa.column("endpoint", sa.Text()),
        sa.column("request_input_fingerprint", sa.Text()),
        sa.column("settled", sa.Boolean()),
        sa.column("response_status", sa.Integer()),
        sa.column("response_body_json", sa.JSON()),
        sa.column("proposal_id", sa.Uuid()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("expires_at", sa.DateTime(timezone=True)),
    )
    schedule = {"operating_day": "2026-03-05", "assignments": [], "exceptions": []}
    explanation = {
        "operating_day": "2026-03-05",
        "assignment_explanations": [],
        "exception_explanations": [],
    }
    with engine.begin() as conn:
        conn.execute(
            requests.insert().values(
                input_fingerprint=fp,
                operating_day=date(2026, 3, 5),
                fingerprint_schema_version="v1",
                canonical_request_json={"legacy": True},
                first_seen_at=now,
            )
        )
        for pid, kind in ((ids["proposal"], "generated"), (ids["derived"], "simulated")):
            conn.execute(
                proposals.insert().values(
                    proposal_id=pid,
                    proposal_version=1,
                    kind=kind,
                    input_fingerprint=fp,
                    proposal_fingerprint=f"legacy-proposal-{kind}",
                    objective_set="dispatch-scheduling-so1-so2-v1",
                    fingerprint_schema_version="v1",
                    api_version="v1",
                    correlation_id="legacy-corr",
                    canonical_schedule_json=schedule,
                    canonical_explanation_json=explanation,
                    created_at=now,
                )
            )
        conn.execute(
            snapshots.insert().values(
                routing_snapshot_id=ids["snapshot"],
                proposal_id=ids["proposal"],
                routing_snapshot_fingerprint="legacy-routing-fp",
                routing_snapshot_schema_version="v1",
                provider_name="google-routes",
                provider_version="google-routes-v1",
                routing_mode="TRAFFIC_UNAWARE",
                leg_count=0,
                unavailable_leg_count=0,
                canonical_legs_json=[],
                resolved_at=now,
            )
        )
        conn.execute(
            approvals.insert().values(
                approval_id=ids["approval"],
                proposal_id=ids["proposal"],
                proposal_version=1,
                proposal_fingerprint="legacy-proposal-generated",
                input_fingerprint=fp,
                approved_at=now,
                correlation_id="legacy-corr",
                actor_id=None,
                note="approved before access control",
            )
        )
        conn.execute(
            exports.insert().values(
                export_id=ids["export"],
                proposal_id=ids["proposal"],
                approval_id=ids["approval"],
                export_type="approved_schedule_bundle",
                export_schema_version="v1",
                generated_at=now,
                correlation_id="legacy-corr",
                content_sha256="0" * 64,
                outcome="success",
            )
        )
        conn.execute(
            overrides.insert().values(
                override_id=ids["override"],
                baseline_proposal_id=ids["proposal"],
                baseline_proposal_fingerprint="legacy-proposal-generated",
                resulting_simulation_proposal_id=ids["derived"],
                submitted_at=now,
                correlation_id="legacy-corr",
                actor_id=None,
                reason=None,
                override_command_json=[],
                outcome="success",
                error_code=None,
            )
        )
        conn.execute(
            events.insert().values(
                event_id=ids["event"],
                event_type="schedule_generate_succeeded",
                occurred_at=now,
                correlation_id="legacy-corr",
                caller_type="http_api",
                actor_id=None,
                api_version="v1",
                input_fingerprint=fp,
                proposal_id=ids["proposal"],
                proposal_version=1,
                proposal_fingerprint="legacy-proposal-generated",
                outcome="success",
                error_code=None,
            )
        )
        conn.execute(
            idempotency.insert().values(
                idempotency_key="legacy-key",
                endpoint="/v1/schedules/generate",
                request_input_fingerprint=fp,
                settled=True,
                response_status=201,
                response_body_json={"proposal_id": str(ids["proposal"])},
                proposal_id=ids["proposal"],
                created_at=now,
                expires_at=now,
            )
        )
    engine.dispose()
    return ids


def test_legacy_history_is_assigned_to_the_designated_organization_and_stays_readable(
    db_url: str,
) -> None:
    config = _config(db_url)
    command.upgrade(config, "0005")
    ids = _legacy_graph_at_0005(db_url)

    command.upgrade(config, "0006")

    engine = build_engine(db_url)
    factory = build_session_factory(engine)
    session = factory()
    try:
        organizations = session.query(OrganizationRow).all()
        assert [(o.organization_id, o.name) for o in organizations] == [
            (LEGACY_ORGANIZATION_ID, LEGACY_ORGANIZATION_NAME)
        ]
        # Exactly one legacy tenant owns every directly-owned row; children inherit via FK.
        assert {p.organization_id for p in session.query(ProposalRow).all()} == {
            LEGACY_ORGANIZATION_ID
        }
        assert {r.organization_id for r in session.query(SchedulingRequestRow).all()} == {
            LEGACY_ORGANIZATION_ID
        }
        assert {e.organization_id for e in session.query(AuditEventRow).all()} == {
            LEGACY_ORGANIZATION_ID
        }
        assert {i.organization_id for i in session.query(IdempotencyRecordRow).all()} == {
            LEGACY_ORGANIZATION_ID
        }
        assert session.query(ProposalRow).count() == 2
        assert session.query(ApprovalRow).count() == 1
        assert session.query(ExportRow).count() == 1
        assert session.query(ManualOverrideRow).count() == 1
        assert session.query(RoutingSnapshotRow).count() == 1
        # Unknown legacy actors stay NULL -- never fabricated.
        assert session.query(ApprovalRow).one().actor_id is None
        assert session.query(ExportRow).one().actor_id is None
        # No credential is created by the migration.
        assert session.query(ApiCredentialRow).count() == 0
    finally:
        session.close()

    # Readable only through an explicitly bootstrapped legacy credential ...
    legacy = bootstrap(
        organization_name=LEGACY_ORGANIZATION_NAME, actor_id="legacy-reader", database_url=db_url
    )
    assert legacy["organization_id"] == str(LEGACY_ORGANIZATION_ID)
    other = bootstrap(organization_name="other-org", actor_id="other", database_url=db_url)

    app = create_app()

    def _get_db_session() -> Iterator[Session]:
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db_session] = _get_db_session
    app.dependency_overrides[get_travel_time_provider] = lambda: FakeTravelTimeProvider()
    with TestClient(app, raise_server_exceptions=False) as client:
        legacy_headers = {"Authorization": f"Bearer {legacy['token']}"}
        other_headers = {"Authorization": f"Bearer {other['token']}"}

        listed = client.get("/v1/schedules", headers=legacy_headers).json()
        assert {p["proposal_id"] for p in listed["proposals"]} == {
            str(ids["proposal"]),
            str(ids["derived"]),
        }
        detail = client.get(f"/v1/schedules/{ids['proposal']}", headers=legacy_headers).json()
        assert detail["approval"]["approval_id"] == str(ids["approval"])
        assert detail["routing_snapshot"]["routing_snapshot_id"] == str(ids["snapshot"])
        assert [e["export_id"] for e in detail["exports"]] == [str(ids["export"])]
        derived = client.get(f"/v1/schedules/{ids['derived']}", headers=legacy_headers).json()
        assert derived["lineage"]["override_id"] == str(ids["override"])

        # ... and invisible to every other organization.
        assert client.get("/v1/schedules", headers=other_headers).json()["proposals"] == []
        assert (
            client.get(f"/v1/schedules/{ids['proposal']}", headers=other_headers).status_code == 404
        )

    # Downgrade keeps the history (ownership is forgotten, nothing is destroyed).
    command.downgrade(config, "0005")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT COUNT(*) FROM proposals")).scalar_one() == 2
        assert conn.execute(sa.text("SELECT COUNT(*) FROM scheduling_requests")).scalar_one() == 1
        assert conn.execute(sa.text("SELECT COUNT(*) FROM audit_events")).scalar_one() == 1
        assert conn.execute(sa.text("SELECT COUNT(*) FROM idempotency_records")).scalar_one() == 1
        columns = {c["name"] for c in inspect(conn).get_columns("proposals")}
        assert "organization_id" not in columns
        assert "organizations" not in inspect(conn).get_table_names()
    command.upgrade(config, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT COUNT(*) FROM proposals")).scalar_one() == 2
    engine.dispose()
