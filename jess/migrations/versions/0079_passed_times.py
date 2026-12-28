"""
The planned times that passed with their task not done, and where each went

Revision ID: 0079
Revises: 0078
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0079"
down_revision: str | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "passed_times"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("block_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_there", sa.Boolean(), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=True),
        created_at_column(),
        sa.CheckConstraint("starts_at < ends_at", name=op.f(f"ck_{TABLE}_when")),
        # Undoing the item's creation takes it along
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f(f"fk_{TABLE}_item_id_items"), ondelete="CASCADE"),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("block_id", "starts_at", name=op.f(f"uq_{TABLE}_block_id_starts_at")),
    )
    op.create_index(op.f(f"ix_{TABLE}_item_id"), TABLE, ["item_id"])
    op.create_index(op.f(f"ix_{TABLE}_day"), TABLE, ["day"])
    run_sql_script(protect_user_rows(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
