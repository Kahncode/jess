"""
The emails Jess archived or labelled, so that it can be undone

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MOVES = "mail_moves"
_CHECKS = {
    "emails": "cardinality(email_ids) BETWEEN 1 AND 100",
    "place": "num_nonnulls(added, removed) = 1",
}


def upgrade() -> None:
    op.create_table(
        MOVES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("effect_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("email_ids", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("added", sa.Text(), nullable=True),
        sa.Column("removed", sa.Text(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{MOVES}_{name}")) for name, check in _CHECKS.items()),
        user_fk(MOVES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{MOVES}")),
    )
    run_sql_script(protect_user_rows(MOVES) + record_changes(MOVES))


def downgrade() -> None:
    op.drop_table(MOVES)
