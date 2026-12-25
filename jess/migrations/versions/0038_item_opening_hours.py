"""
The opening hours of an item, for one with no place

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _of(check: str) -> None:
    op.drop_constraint(op.f("ck_opening_hours_of"), "opening_hours", type_="check")
    op.create_check_constraint(op.f("ck_opening_hours_of"), "opening_hours", check)


def _delete_those_of_items() -> None:
    # The command layer's trigger refuses a write outside a command, such as this one
    for table in ("time_ranges", "opening_hours"):
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER record_change")
    op.execute(
        "DELETE FROM time_ranges USING opening_hours"
        " WHERE opening_hours.id = time_ranges.opening_hours_id AND opening_hours.item_id IS NOT NULL"
    )
    op.execute("DELETE FROM opening_hours WHERE item_id IS NOT NULL")
    for table in ("time_ranges", "opening_hours"):
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER record_change")


def upgrade() -> None:
    op.add_column("opening_hours", sa.Column("item_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_opening_hours_item_id_items"), "opening_hours", "items", ["item_id"], ["id"])
    op.create_unique_constraint(op.f("uq_opening_hours_user_id_item_id"), "opening_hours", ["user_id", "item_id"])
    _of("num_nonnulls(place_id, item_id, mode) = 1")


def downgrade() -> None:
    _delete_those_of_items()
    _of("num_nonnulls(place_id, mode) = 1")
    op.drop_column("opening_hours", "item_id")
