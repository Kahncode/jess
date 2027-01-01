"""
What Jess changed by itself in its skills and scripts, in plain words, and which drafts are fixes

Revision ID: 0123
Revises: 0122
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0123"
down_revision: str | None = "0122"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE, DRAFTS = "library_changes", "library_drafts"
_DIGEST = "~ '^[0-9a-f]{64}$'"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("names", ARRAY(sa.Text()), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("different", sa.Text(), nullable=False),
        sa.Column("before", sa.Text(), nullable=False),
        sa.Column("after", sa.Text(), nullable=False),
        sa.Column("from_outside", sa.Boolean(), nullable=False),
        sa.Column("made_on", sa.Text(), nullable=True),
        sa.Column("digest", sa.Text(), nullable=True),
        sa.Column("was", sa.Text(), nullable=True),
        created_at_column(),
        sa.CheckConstraint("kind IN ('script', 'skill')", name=op.f(f"ck_{TABLE}_kind")),
        sa.CheckConstraint(
            "source IN ('fix', 'look_back', 'upkeep', 'release', 'draft')", name=op.f(f"ck_{TABLE}_source")
        ),
        sa.CheckConstraint(f"made_on {_DIGEST} AND digest {_DIGEST}", name=op.f(f"ck_{TABLE}_digests")),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
    )
    run_sql_script(protect_user_rows(TABLE) + record_changes(TABLE))
    op.add_column(DRAFTS, sa.Column("of_fix", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column(DRAFTS, "of_fix")
    op.drop_table(TABLE)
