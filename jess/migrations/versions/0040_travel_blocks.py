"""
Travel blocks: the way to an event or a planned block with a place, and back

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-25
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

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MODES = "('bike', 'transit', 'driving', 'walking', 'taxi')"
CHECKS = {
    "way": "way IN ('there', 'back')",
    "for": "(calendar_id IS NULL) = (event_id IS NULL) AND (event_id IS NULL) <> (block_id IS NULL)",
    "when": "(starts_at IS NULL) = (ends_at IS NULL) AND starts_at < ends_at AND (starts_at IS NULL OR why IS NULL)",
    "modes": f"mode IN {_MODES} AND instead_of IN {_MODES} AND asked_mode IN {_MODES}",
    "event": (
        "(google_event_id IS NULL) = (google_calendar_id IS NULL) AND (google_event_id IS NULL) = (account_id IS NULL)"
        " AND (google_event_id IS NULL OR starts_at IS NOT NULL)"
    ),
}
_TEXTS = ("origin", "destination")
_MODE_TEXTS = ("mode", "reason", "instead_of", "asked_mode")


def _text(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _time(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "travel_blocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        _text("way", nullable=False),
        _text("calendar_id"),
        _text("event_id"),
        sa.Column("block_id", sa.Uuid(), nullable=True),
        _time("at", nullable=False),
        *(_text(name) for name in _TEXTS),
        _text("made_from", nullable=False),
        *(_text(name) for name in _MODE_TEXTS),
        _time("starts_at"),
        _time("ends_at"),
        _text("why"),
        sa.Column("in_time", sa.Boolean(), nullable=False),
        *(_text(name) for name in ("account_id", "google_calendar_id", "google_event_id")),
        sa.Column("yours", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_travel_blocks_{name}")) for name, check in CHECKS.items()),
        user_fk("travel_blocks"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_travel_blocks")),
    )
    for name, columns in {
        "event": ["user_id", "calendar_id", "event_id", "way"],
        "block": ["user_id", "block_id", "way"],
    }.items():
        op.create_index(f"uq_travel_blocks_{name}", "travel_blocks", columns, unique=True)
    op.create_index("ix_travel_blocks_at", "travel_blocks", ["at"])
    run_sql_script(protect_user_rows("travel_blocks") + record_changes("travel_blocks"))
    # Travel has its own table now
    op.drop_constraint(op.f("ck_blocks_kind"), "blocks")
    op.create_check_constraint(op.f("ck_blocks_kind"), "blocks", "kind IN ('work', 'joint')")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_blocks_kind"), "blocks")
    op.create_check_constraint(op.f("ck_blocks_kind"), "blocks", "kind IN ('work', 'travel', 'joint')")
    op.drop_table("travel_blocks")
