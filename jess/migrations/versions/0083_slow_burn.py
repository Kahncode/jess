"""
What you never get to: where it is looked for, how much of it, and what is left alone

Revision ID: 0083
Revises: 0082
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0083"
down_revision: str | None = "0082"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "slow_burn"
SETTINGS = {"slow_burn_a_week": "1", "slow_burn_under_way": "2"}


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("item_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("passed_over", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("left_alone", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint("passed_over >= 0", name=op.f(f"ck_{TABLE}_passed_over")),
        item_fk(TABLE),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("item_id", name=op.f(f"pk_{TABLE}")),
    )
    run_sql_script(protect_user_rows(TABLE) + record_changes(TABLE, "item_id"))
    op.add_column("spaces", sa.Column("slow_burn", sa.Boolean(), server_default=sa.false(), nullable=False))
    for name, default in SETTINGS.items():
        op.add_column("settings", sa.Column(name, sa.Integer(), server_default=sa.text(default), nullable=False))
        op.create_check_constraint(op.f(f"ck_settings_{name}"), "settings", f"{name} BETWEEN 1 AND 7")


def downgrade() -> None:
    for name in SETTINGS:
        op.drop_column("settings", name)
    op.drop_column("spaces", "slow_burn")
    op.drop_table(TABLE)
