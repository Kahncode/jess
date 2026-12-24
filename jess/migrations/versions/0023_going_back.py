"""
Going back to a time and undoing it: what each one did, as the host updater reports it

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "go_backs",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("undo_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("happened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        created_at_column(),
        sa.CheckConstraint(
            "action IN ('go_back', 'undo') AND outcome IN ('done', 'failed')", name=op.f("ck_go_backs_outcome")
        ),
        sa.CheckConstraint("(action = 'go_back') = (at IS NOT NULL)", name=op.f("ck_go_backs_at")),
        sa.CheckConstraint(
            "(undo_until IS NOT NULL) = (action = 'go_back' AND outcome = 'done')",
            name=op.f("ck_go_backs_undo_until"),
        ),
        sa.CheckConstraint("length(reason) <= 2000", name=op.f("ck_go_backs_reason")),
        user_fk("go_backs"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_go_backs")),
    )
    op.create_index("ix_go_backs_user_id_happened_at", "go_backs", ["user_id", "happened_at"])
    run_sql_script(protect_user_rows("go_backs") + f"REVOKE UPDATE, DELETE ON go_backs FROM {APP_ROLE};")


def downgrade() -> None:
    op.drop_table("go_backs")
