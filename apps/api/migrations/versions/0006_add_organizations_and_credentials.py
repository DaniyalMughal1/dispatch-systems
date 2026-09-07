"""add organizations, api_credentials, and organization ownership

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-07 00:00:00.000000

docs/specs/access-control.md section 7. Every row persisted before access control existed is
assigned to the single designated legacy organization (never split into fabricated tenants);
scheduling_requests is re-keyed to (organization_id, input_fingerprint) and idempotency_records
to (organization_id, idempotency_key, endpoint). No credential is created here. Reversible:
downgrade restores the original keys and drops the new columns and tables; data survives.

Constraint names differ by dialect: PostgreSQL auto-names the original constraints
(<table>_pkey, <table>_<column>_fkey); SQLite leaves them unnamed, and Alembic's batch mode
names them through the naming convention below when it recreates a table. Both are handled by
reflecting the real name first and falling back to the convention name.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY_ORGANIZATION_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
LEGACY_ORGANIZATION_NAME = "legacy-development"

NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
}

_OWNED_TABLES = ("scheduling_requests", "proposals", "idempotency_records", "audit_events")


def _pk_name(table: str) -> str:
    reflected = sa.inspect(op.get_bind()).get_pk_constraint(table).get("name")
    return reflected or NAMING_CONVENTION["pk"] % {"table_name": table}


def _fk_name(table: str, column: str, referred_table: str) -> str:
    for fk in sa.inspect(op.get_bind()).get_foreign_keys(table):
        if fk["constrained_columns"] == [column] and fk["referred_table"] == referred_table:
            if fk.get("name"):
                return str(fk["name"])
            break
    return NAMING_CONVENTION["fk"] % {
        "table_name": table,
        "column_0_name": column,
        "referred_table_name": referred_table,
    }


def _owned_table(name: str) -> sa.Table:
    return sa.table(name, sa.column("organization_id", sa.Uuid()))


def upgrade() -> None:
    """Upgrade schema and assign all pre-existing rows to the legacy organization."""
    op.create_table(
        "organizations",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", name="pk_organizations"),
        sa.UniqueConstraint("name", name="uq_organizations_name"),
    )
    op.create_table(
        "api_credentials",
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.organization_id"],
            name="fk_api_credentials_organization_id_organizations",
        ),
        sa.PrimaryKeyConstraint("credential_id", name="pk_api_credentials"),
        sa.UniqueConstraint("token_hash", name="uq_api_credentials_token_hash"),
    )

    organizations = sa.table(
        "organizations",
        sa.column("organization_id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.execute(
        organizations.insert().values(
            organization_id=LEGACY_ORGANIZATION_ID,
            name=LEGACY_ORGANIZATION_NAME,
            created_at=datetime.now(UTC),
        )
    )

    # 1. Add the ownership columns nullable, backfill every existing row with the legacy
    #    organization through the SQLAlchemy Uuid type (never raw text, so the stored
    #    representation matches on every dialect).
    for table in _OWNED_TABLES:
        op.add_column(table, sa.Column("organization_id", sa.Uuid(), nullable=True))
        op.execute(_owned_table(table).update().values(organization_id=LEGACY_ORGANIZATION_ID))
    op.add_column("exports", sa.Column("actor_id", sa.Text(), nullable=True))

    # 2. proposals: the request FK must be dropped before scheduling_requests can be re-keyed.
    proposals_request_fk = _fk_name("proposals", "input_fingerprint", "scheduling_requests")
    with op.batch_alter_table("proposals", naming_convention=NAMING_CONVENTION) as batch:
        batch.drop_constraint(proposals_request_fk, type_="foreignkey")
        batch.alter_column("organization_id", existing_type=sa.Uuid(), nullable=False)
        batch.create_foreign_key(
            "fk_proposals_organization_id_organizations",
            "organizations",
            ["organization_id"],
            ["organization_id"],
        )

    # 3. scheduling_requests: (organization_id, input_fingerprint) is the key.
    requests_pk = _pk_name("scheduling_requests")
    with op.batch_alter_table("scheduling_requests", naming_convention=NAMING_CONVENTION) as batch:
        batch.alter_column("organization_id", existing_type=sa.Uuid(), nullable=False)
        batch.drop_constraint(requests_pk, type_="primary")
        batch.create_primary_key("pk_scheduling_requests", ["organization_id", "input_fingerprint"])
        batch.create_foreign_key(
            "fk_scheduling_requests_organization_id_organizations",
            "organizations",
            ["organization_id"],
            ["organization_id"],
        )

    # 4. proposals -> scheduling_requests composite FK.
    with op.batch_alter_table("proposals", naming_convention=NAMING_CONVENTION) as batch:
        batch.create_foreign_key(
            "fk_proposals_organization_request",
            "scheduling_requests",
            ["organization_id", "input_fingerprint"],
            ["organization_id", "input_fingerprint"],
        )

    # 5. idempotency_records: (organization_id, idempotency_key, endpoint) is the key.
    idempotency_pk = _pk_name("idempotency_records")
    with op.batch_alter_table("idempotency_records", naming_convention=NAMING_CONVENTION) as batch:
        batch.alter_column("organization_id", existing_type=sa.Uuid(), nullable=False)
        batch.drop_constraint(idempotency_pk, type_="primary")
        batch.create_primary_key(
            "pk_idempotency_records", ["organization_id", "idempotency_key", "endpoint"]
        )
        batch.create_foreign_key(
            "fk_idempotency_records_organization_id_organizations",
            "organizations",
            ["organization_id"],
            ["organization_id"],
        )

    # 6. audit_events: owned directly (failure rows have no proposal to inherit from).
    with op.batch_alter_table("audit_events", naming_convention=NAMING_CONVENTION) as batch:
        batch.alter_column("organization_id", existing_type=sa.Uuid(), nullable=False)
        batch.create_foreign_key(
            "fk_audit_events_organization_id_organizations",
            "organizations",
            ["organization_id"],
            ["organization_id"],
        )


def downgrade() -> None:
    """Restore the pre-access-control schema. Data survives; ownership is forgotten."""
    with op.batch_alter_table("audit_events", naming_convention=NAMING_CONVENTION) as batch:
        batch.drop_constraint("fk_audit_events_organization_id_organizations", type_="foreignkey")
        batch.drop_column("organization_id")

    with op.batch_alter_table("idempotency_records", naming_convention=NAMING_CONVENTION) as batch:
        batch.drop_constraint(
            "fk_idempotency_records_organization_id_organizations", type_="foreignkey"
        )
        batch.drop_constraint("pk_idempotency_records", type_="primary")
        batch.create_primary_key("pk_idempotency_records", ["idempotency_key", "endpoint"])
        batch.drop_column("organization_id")

    with op.batch_alter_table("proposals", naming_convention=NAMING_CONVENTION) as batch:
        batch.drop_constraint("fk_proposals_organization_request", type_="foreignkey")
        batch.drop_constraint("fk_proposals_organization_id_organizations", type_="foreignkey")

    with op.batch_alter_table("scheduling_requests", naming_convention=NAMING_CONVENTION) as batch:
        batch.drop_constraint(
            "fk_scheduling_requests_organization_id_organizations", type_="foreignkey"
        )
        batch.drop_constraint("pk_scheduling_requests", type_="primary")
        batch.create_primary_key("pk_scheduling_requests", ["input_fingerprint"])
        batch.drop_column("organization_id")

    with op.batch_alter_table("proposals", naming_convention=NAMING_CONVENTION) as batch:
        batch.create_foreign_key(
            "fk_proposals_input_fingerprint_scheduling_requests",
            "scheduling_requests",
            ["input_fingerprint"],
            ["input_fingerprint"],
        )
        batch.drop_column("organization_id")

    op.drop_column("exports", "actor_id")
    op.drop_table("api_credentials")
    op.drop_table("organizations")
