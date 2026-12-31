"""
The routines Jess ships, how long a task took, and the messages that left the send list

Revision ID: 0096
Revises: 0095
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0096"
down_revision: str | None = "0095"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEFT = "send_list_left"


def upgrade() -> None:
    op.add_column("made_routines", sa.Column("shipped", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_made_routines_shipped"), "made_routines", "shipped IN ('brief', 'wrap', 'send_list')"
    )
    op.create_unique_constraint(op.f("uq_made_routines_user_id_shipped"), "made_routines", ["user_id", "shipped"])
    # One that Jess ships goes on without a test-fire
    op.alter_column("routines", "tested_run_id", nullable=True)
    op.add_column("items", sa.Column("took", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_items_took"), "items", "took IN ('quicker', 'about_right', 'longer')")
    op.create_table(
        _LEFT,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        sa.Column("how", sa.Text(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("how IN ('opened', 'skipped')", name=op.f(f"ck_{_LEFT}_how")),
        user_fk(_LEFT),
        sa.ForeignKeyConstraint(["decision_id"], ["decisions.id"], name=op.f(f"fk_{_LEFT}_decision_id_decisions")),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{_LEFT}")),
        sa.UniqueConstraint("decision_id", name=op.f(f"uq_{_LEFT}_decision_id")),
    )
    run_sql_script(f"GRANT UPDATE (took) ON items TO {APP_ROLE};" + protect_user_rows(_LEFT) + record_changes(_LEFT))


def downgrade() -> None:
    op.drop_table(_LEFT)
    op.drop_column("items", "took")
    # The release before has no routine that was never tried: its wake goes with it
    op.execute("DELETE FROM routines WHERE tested_run_id IS NULL")
    op.alter_column("routines", "tested_run_id", nullable=False)
    op.drop_constraint(op.f("uq_made_routines_user_id_shipped"), "made_routines", type_="unique")
    op.drop_column("made_routines", "shipped")
