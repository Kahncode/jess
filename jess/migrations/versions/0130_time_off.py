"""
Time off in a space, tied to its event; the public holidays that count; and what a model said of events like it

Revision ID: 0130
Revises: 0129
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0130"
down_revision: str | None = "0129"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_IDS = "length(calendar_id) BETWEEN 1 AND 1024 AND length(event_id) BETWEEN 1 AND 1024"
_CALENDAR = "length(calendar_id) BETWEEN 1 AND 1024"
_TIME_OFF = {
    "ids": _IDS,
    "when": (
        "(starts_at IS NULL) = (ends_at IS NULL) AND (starts_on IS NULL) = (ends_on IS NULL)"
        " AND (starts_at IS NULL) <> (starts_on IS NULL)"
    ),
    "order": "ends_at > starts_at AND ends_on > starts_on",
    "description": "length(description) <= 2000",
    "confirmed": "rules IS NOT NULL OR NOT confirmed",
}
RECORDED = ("time_off", "holiday_calendars", "holidays_left_out", "holidays_worked")
TABLES = (*RECORDED, "time_off_looks")


def _create(table: str, *columns: sa.Column, checks: dict[str, str], unique: tuple[str, ...]) -> None:
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *columns,
        *(sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in checks.items()),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("user_id", *unique, name=op.f(f"uq_{table}_{'_'.join(('user_id', *unique))}")),
    )


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def upgrade() -> None:
    _create(
        "time_off",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        _text("calendar_id"),
        _text("event_id"),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("starts_on", sa.Date()),
        sa.Column("ends_on", sa.Date()),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("rules", JSONB()),
        sa.Column("confirmed", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        checks=_TIME_OFF,
        unique=("calendar_id", "event_id", "space_id"),
    )
    op.create_foreign_key(op.f("fk_time_off_space_id_spaces"), "time_off", "spaces", ["space_id"], ["id"])
    op.create_index("ix_time_off_space_id", "time_off", ["space_id"])
    _create(
        "holiday_calendars",
        _text("calendar_id"),
        sa.Column("is_on", sa.Boolean(), nullable=False),
        created_at_column(),
        checks={"calendar": _CALENDAR},
        unique=("calendar_id",),
    )
    _create(
        "holidays_left_out",
        _text("calendar_id"),
        _text("name"),
        created_at_column(),
        checks={"calendar": _CALENDAR, "name": "length(name) BETWEEN 1 AND 1024"},
        unique=("calendar_id", "name"),
    )
    _create(
        "holidays_worked",
        sa.Column("day", sa.Date(), nullable=False),
        created_at_column(),
        checks={},
        unique=("day",),
    )
    _create(
        "time_off_looks",
        _text("calendar_id"),
        _text("event_id"),
        _text("title"),
        sa.Column("looks_off", sa.Boolean()),
        sa.Column("tries", sa.Integer(), server_default="1", nullable=False),
        created_at_column("looked_at"),
        checks={"ids": _IDS, "tries": "tries > 0"},
        unique=("calendar_id", "event_id"),
    )
    run_sql_script("".join(protect_user_rows(table) for table in TABLES))
    run_sql_script("".join(record_changes(table) for table in RECORDED))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
