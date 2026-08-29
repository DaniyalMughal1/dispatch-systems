"""add manual_overrides

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-29 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "manual_overrides",
        sa.Column("override_id", sa.Uuid(), nullable=False),
        sa.Column("baseline_proposal_id", sa.Uuid(), nullable=False),
        sa.Column("baseline_proposal_fingerprint", sa.Text(), nullable=False),
        sa.Column("resulting_simulation_proposal_id", sa.Uuid(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlation_id", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("override_command_json", sa.JSON(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["baseline_proposal_id"],
            ["proposals.proposal_id"],
        ),
        sa.ForeignKeyConstraint(
            ["resulting_simulation_proposal_id"],
            ["proposals.proposal_id"],
        ),
        sa.PrimaryKeyConstraint("override_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("manual_overrides")
