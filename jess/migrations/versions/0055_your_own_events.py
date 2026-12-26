"""
Your own events: what Jess did to them, and the note of a write that says it was to one of them

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANGES = "event_changes"


def upgrade() -> None:
    op.add_column("calendar_writes", sa.Column("yours", sa.Boolean(), server_default="false", nullable=False))
    op.create_table(
        CHANGES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("effect_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Text(), nullable=False),
        sa.Column("event_id", sa.Text(), nullable=False),
        created_at_column(),
        user_fk(CHANGES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{CHANGES}")),
    )
    run_sql_script(protect_user_rows(CHANGES) + record_changes(CHANGES))


def downgrade() -> None:
    op.drop_table(CHANGES)
    op.drop_column("calendar_writes", "yours")
