"""
Conditions on a calendar event, and how many changes the reads of each calendar found

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EVENT_COLUMNS = ("account_id", "calendar_id", "event_id")
BEFORE = {
    "kind": "kind IN ('items.status', 'time.passed')",
    "what": (
        "CASE kind WHEN 'items.status' THEN item_id IS NOT NULL AND at IS NULL"
        " ELSE item_id IS NULL AND status IS NULL AND at IS NOT NULL END"
    ),
}
AFTER = {
    "kind": "kind IN ('items.status', 'time.passed', 'events.ended', 'events.changed')",
    "what": (
        "CASE kind WHEN 'items.status' THEN item_id IS NOT NULL AND at IS NULL"
        " WHEN 'time.passed' THEN item_id IS NULL AND status IS NULL AND at IS NOT NULL"
        " ELSE item_id IS NULL AND status IS NULL AND at IS NULL END"
    ),
}
EVENT = (
    "CASE WHEN kind IN ('events.ended', 'events.changed')"
    " THEN account_id IS NOT NULL AND calendar_id IS NOT NULL AND event_id IS NOT NULL"
    " ELSE account_id IS NULL AND calendar_id IS NULL AND event_id IS NULL END"
)


def _replace_checks(checks: dict[str, str]) -> None:
    for name, check in checks.items():
        op.drop_constraint(op.f(f"ck_conditions_{name}"), "conditions", type_="check")
        op.create_check_constraint(op.f(f"ck_conditions_{name}"), "conditions", check)


def upgrade() -> None:
    for column in EVENT_COLUMNS:
        op.add_column("conditions", sa.Column(column, sa.Text(), nullable=True))
    _replace_checks(AFTER)
    op.create_check_constraint(op.f("ck_conditions_event"), "conditions", EVENT)
    op.add_column("calendar_syncs", sa.Column("changes", sa.Integer(), server_default="0", nullable=False))
    op.create_check_constraint(op.f("ck_calendar_syncs_changes"), "calendar_syncs", "changes >= 0")
    # An event's writes are looked up at each check of a condition on it
    op.create_index("ix_calendar_writes_event_id", "calendar_writes", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_calendar_writes_event_id", table_name="calendar_writes")
    op.drop_column("calendar_syncs", "changes")
    op.drop_constraint(op.f("ck_conditions_event"), "conditions", type_="check")
    _replace_checks(BEFORE)
    for column in reversed(EVENT_COLUMNS):
        op.drop_column("conditions", column)
