"""add routing_snapshots

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-07 00:00:00.000000

One immutable routing snapshot per proposal (docs/specs/proposal-history.md section 5.1,
decision D2). No existing table or column is changed; pre-migration proposals simply have no
routing_snapshots row (decision D5 -- never backfilled). Reversible: downgrade drops the table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "routing_snapshots",
        sa.Column("routing_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("proposal_id", sa.Uuid(), nullable=False),
        sa.Column("routing_snapshot_fingerprint", sa.Text(), nullable=False),
        sa.Column("routing_snapshot_schema_version", sa.Text(), nullable=False),
        sa.Column("provider_name", sa.Text(), nullable=False),
        sa.Column("provider_version", sa.Text(), nullable=False),
        sa.Column("routing_mode", sa.Text(), nullable=False),
        sa.Column("leg_count", sa.Integer(), nullable=False),
        sa.Column("unavailable_leg_count", sa.Integer(), nullable=False),
        sa.Column("canonical_legs_json", sa.JSON(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["proposal_id"],
            ["proposals.proposal_id"],
        ),
        sa.PrimaryKeyConstraint("routing_snapshot_id"),
        sa.UniqueConstraint("proposal_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("routing_snapshots")
