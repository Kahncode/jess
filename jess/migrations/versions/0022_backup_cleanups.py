"""
The cleanups of the backups in your bucket that you said yes to

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-23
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

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "backup_cleanups",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("secret_id", sa.Uuid(), nullable=False),
        sa.Column("before", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("not_before", sa.DateTime(timezone=True), nullable=False),
        created_at_column(),
        sa.CheckConstraint("state IN ('waiting', 'running', 'done', 'failed')", name=op.f("ck_backup_cleanups_state")),
        sa.CheckConstraint("count > 0", name=op.f("ck_backup_cleanups_count")),
        user_fk("backup_cleanups"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_backup_cleanups")),
    )
    run_sql_script(protect_user_rows("backup_cleanups") + record_changes("backup_cleanups"))


def downgrade() -> None:
    op.drop_table("backup_cleanups")
