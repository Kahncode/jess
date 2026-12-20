"""
The tables later milestones fill: measures and their readings, item windows, and planned blocks

Tables only, under row-level security and recorded by the command layer like every table of user data. No command
writes them yet.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("measures", "measure_readings", "item_windows", "blocks")


def _create_measures() -> None:
    op.create_table(
        "measures",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("target", sa.Numeric(), nullable=True),
        sa.Column("method", sa.Text(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("method IN ('script', 'derived', 'asked')", name=op.f("ck_measures_method")),
        sa.CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 200", name=op.f("ck_measures_name")),
        item_fk("measures"),
        user_fk("measures"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_measures")),
    )
    op.create_index(op.f("ix_measures_item_id"), "measures", ["item_id"])
    op.create_table(
        "measure_readings",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("measure_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.Numeric(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["measure_id"], ["measures.id"], name=op.f("fk_measure_readings_measure_id_measures")),
        user_fk("measure_readings"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_measure_readings")),
    )
    op.create_index(op.f("ix_measure_readings_measure_id"), "measure_readings", ["measure_id"])


def _create_planning() -> None:
    op.create_table(
        "item_windows",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("starts", sa.Time(), nullable=False),
        sa.Column("ends", sa.Time(), nullable=False),
        sa.CheckConstraint("starts < ends", name=op.f("ck_item_windows_range")),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name=op.f("ck_item_windows_weekday")),
        item_fk("item_windows"),
        user_fk("item_windows"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_windows")),
    )
    op.create_index(op.f("ix_item_windows_item_id"), "item_windows", ["item_id"])
    op.create_table(
        "blocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("on_date", sa.Date(), nullable=True),
        sa.Column("google_event_id", sa.Text(), nullable=True),
        sa.Column("solver_run_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("kind IN ('work', 'travel', 'joint')", name=op.f("ck_blocks_kind")),
        sa.CheckConstraint(
            "(on_date IS NULL AND starts_at < ends_at)"
            " OR (on_date IS NOT NULL AND starts_at IS NULL AND ends_at IS NULL)",
            name=op.f("ck_blocks_when"),
        ),
        item_fk("blocks"),
        user_fk("blocks"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_blocks")),
    )
    op.create_index(op.f("ix_blocks_item_id"), "blocks", ["item_id"])


def upgrade() -> None:
    _create_measures()
    _create_planning()
    run_sql_script("".join(protect_user_rows(table) + record_changes(table) for table in TABLES))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
