"""
Quiet while you are off: time off that ended early, the return briefing, and the days nothing is learned from

Revision ID: 0140
Revises: 0139
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0140"
down_revision: str | None = "0139"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROUTINES, DAYS = "made_routines", "day_times"
SHIPS = "'brief', 'wrap', 'send_list', 'weekly_review', 'goals_review'"
WHAT = "'done', 'slipped', 'event', 'meetings'"


def _again(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _unrecorded(table: str, statement: str) -> None:
    """No change of yours: it is in no change set."""
    op.execute(f"ALTER TABLE {table} DISABLE TRIGGER record_change")
    op.execute(statement)
    op.execute(f"ALTER TABLE {table} ENABLE TRIGGER record_change")


def upgrade() -> None:
    op.add_column("time_off", sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True))
    _again(ROUTINES, "shipped", f"shipped IN ({SHIPS}, 'return_briefing')")
    _again(DAYS, "what", f"what IN ({WHAT}, 'off')")
    _again(DAYS, "item", "(what IN ('meetings', 'off')) = (item_id IS NULL)")


def downgrade() -> None:
    op.execute(f"DELETE FROM {DAYS} WHERE what = 'off'")
    _again(DAYS, "item", "(what = 'meetings') = (item_id IS NULL)")
    _again(DAYS, "what", f"what IN ({WHAT})")
    # It stays, as one of yours
    _unrecorded(ROUTINES, "UPDATE made_routines SET shipped = NULLIF(shipped, 'return_briefing')")
    _again(ROUTINES, "shipped", f"shipped IN ({SHIPS})")
    op.drop_column("time_off", "ended_at")
