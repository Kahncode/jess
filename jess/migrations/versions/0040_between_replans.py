"""
Planning between replans: what is new and not planned yet, the conflicts looked at, and what a card's kind keeps

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "new_tasks",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        user_id_column(),
        created_at_column(),
        # Undoing the item's creation takes it along
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f("fk_new_tasks_item_id_items"), ondelete="CASCADE"),
        user_fk("new_tasks"),
        sa.PrimaryKeyConstraint("item_id", name=op.f("pk_new_tasks")),
    )
    op.create_table(
        "seen_conflicts",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        user_fk("seen_conflicts"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_seen_conflicts")),
    )
    op.create_index("uq_seen_conflicts_user_id_key", "seen_conflicts", ["user_id", "key"], unique=True)
    op.add_column("decisions", sa.Column("about", JSONB(none_as_null=True), nullable=True))
    run_sql_script(protect_user_rows("new_tasks") + protect_user_rows("seen_conflicts"))


def downgrade() -> None:
    op.drop_column("decisions", "about")
    op.drop_table("seen_conflicts")
    op.drop_table("new_tasks")
