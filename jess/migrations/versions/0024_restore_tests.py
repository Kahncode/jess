"""
The monthly restore tests: what each one found, as the host tools report it

Revision ID: 0024
Revises: 0023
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

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "restore_tests",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("happened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("outcome IN ('passed', 'failed')", name=op.f("ck_restore_tests_outcome")),
        sa.CheckConstraint("(outcome = 'failed') = (reason IS NOT NULL)", name=op.f("ck_restore_tests_reason")),
        sa.CheckConstraint("length(reason) <= 2000", name=op.f("ck_restore_tests_reason_length")),
        user_fk("restore_tests"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restore_tests")),
    )
    op.create_index("ix_restore_tests_user_id_happened_at", "restore_tests", ["user_id", "happened_at"])
    run_sql_script(protect_user_rows("restore_tests") + f"REVOKE UPDATE, DELETE ON restore_tests FROM {APP_ROLE};")


def downgrade() -> None:
    op.drop_table("restore_tests")
