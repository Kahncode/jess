"""
What Jess writes in the calendars: its own calendar, the writes with what they replaced, and each block's event

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JESS_CALENDAR_CHECKS = {
    "provider": "provider IN ('google')",
    "ids": "length(account_id) BETWEEN 1 AND 255 AND length(external_id) BETWEEN 1 AND 1024",
}
WRITE_CHECKS = {
    "state": "state IN ('open', 'done', 'taken_back', 'left')",
    "done": "(state = 'done') = (change_set_id IS NOT NULL)",
    "content": "before IS NOT NULL OR after IS NOT NULL",
}
BLOCK_EVENT = "(google_event_id IS NULL) = (google_calendar_id IS NULL)"


def _checks(table: str, checks: dict[str, str]) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in checks.items()]


def _text(*names: str, nullable: bool = False) -> list[sa.Column]:
    return [sa.Column(name, sa.Text(), nullable=nullable) for name in names]


def _create_jess_calendars() -> None:
    op.create_table(
        "jess_calendars",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *_text("provider", "account_id", "external_id"),
        created_at_column(),
        *_checks("jess_calendars", JESS_CALENDAR_CHECKS),
        user_fk("jess_calendars"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jess_calendars")),
        sa.UniqueConstraint("user_id", name=op.f("uq_jess_calendars_user_id")),
    )


def _create_writes() -> None:
    op.create_table(
        "calendar_writes",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("set_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        *_text("state"),
        sa.Column("change_set_id", sa.Uuid(), nullable=True),
        *_text("account_id", "calendar_id"),
        sa.Column("main", sa.Boolean(), nullable=False),
        *_text("event_id"),
        sa.Column("before", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("after", postgresql.JSONB(none_as_null=True), nullable=True),
        *_text("etag_before", "etag_after", nullable=True),
        sa.Column("check_at", sa.DateTime(timezone=True), nullable=False),
        created_at_column(),
        *_checks("calendar_writes", WRITE_CHECKS),
        user_fk("calendar_writes"),
        sa.ForeignKeyConstraint(
            ["change_set_id"], ["change_sets.id"], name=op.f("fk_calendar_writes_change_set_id_change_sets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calendar_writes")),
    )
    op.create_index(op.f("ix_calendar_writes_change_set_id"), "calendar_writes", ["change_set_id"])
    op.create_index(
        op.f("ix_calendar_writes_check_at"),
        "calendar_writes",
        ["check_at"],
        postgresql_where=sa.text("state = 'open'"),
    )


def upgrade() -> None:
    _create_jess_calendars()
    _create_writes()
    op.add_column("blocks", sa.Column("google_calendar_id", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_blocks_event"), "blocks", BLOCK_EVENT)
    recorded = protect_user_rows("jess_calendars") + record_changes("jess_calendars")
    run_sql_script(recorded + protect_user_rows("calendar_writes"))


def downgrade() -> None:
    op.drop_constraint(op.f("ck_blocks_event"), "blocks", type_="check")
    op.drop_column("blocks", "google_calendar_id")
    op.drop_table("calendar_writes")
    op.drop_table("jess_calendars")
