"""
The rules of time off: the title they were confirmed with, your yes to one thing during it, and what Jess asked already

Revision ID: 0137
Revises: 0136
Create Date: 2027-01-02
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

revision: str = "0137"
down_revision: str | None = "0136"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

YESES, OFFERS, ASKS = "time_off_yeses", "time_off_offers", "time_off_asks"
TABLES = (YESES, OFFERS, ASKS)


def _of_item(table: str) -> tuple[sa.Column, sa.ForeignKeyConstraint]:
    name = op.f(f"fk_{table}_item_id_items")
    return sa.Column("item_id", sa.Uuid(), nullable=False), sa.ForeignKeyConstraint(["item_id"], ["items.id"], name)


def upgrade() -> None:
    op.add_column("time_off", sa.Column("title", sa.Text(), server_default="", nullable=False))
    op.create_table(
        YESES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *_of_item(YESES),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        created_at_column(),
        sa.CheckConstraint("ends_at > starts_at", name=op.f(f"ck_{YESES}_order")),
        user_fk(YESES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{YESES}")),
    )
    op.create_index(f"ix_{YESES}_item_id", YESES, ["item_id"])
    op.create_table(
        OFFERS,
        sa.Column("time_off_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("done", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("tries", sa.Integer(), server_default="1", nullable=False),
        created_at_column("tried_at"),
        sa.CheckConstraint("tries > 0", name=op.f(f"ck_{OFFERS}_tries")),
        user_fk(OFFERS),
        sa.PrimaryKeyConstraint("time_off_id", name=op.f(f"pk_{OFFERS}")),
    )
    op.create_table(
        ASKS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *_of_item(ASKS),
        sa.Column("words", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("is_it", sa.Boolean()),
        sa.Column("tries", sa.Integer(), server_default="1", nullable=False),
        created_at_column("asked_at"),
        sa.CheckConstraint("tries > 0", name=op.f(f"ck_{ASKS}_tries")),
        user_fk(ASKS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{ASKS}")),
        sa.UniqueConstraint("user_id", "item_id", "words", name=op.f(f"uq_{ASKS}_user_id_item_id_words")),
    )
    run_sql_script("".join(protect_user_rows(table) for table in TABLES))
    run_sql_script(record_changes(YESES))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    op.drop_column("time_off", "title")
