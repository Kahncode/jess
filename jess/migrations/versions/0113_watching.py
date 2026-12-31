"""
Watching a page of the web, or a read of a connected service, by a script of the library

Revision ID: 0113
Revises: 0112
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0113"
down_revision: str | None = "0112"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS = "'items.status', 'time.passed', 'events.ended', 'events.changed', 'mail.replied'"
_WATCH = (
    "CASE kind WHEN 'watch.script' THEN says IS NOT NULL AND script IS NOT NULL AND every_min BETWEEN 15 AND 10080"
    " AND (page IS NULL) <> (tool_id IS NULL) AND (tool_id IS NULL) = (arguments IS NULL)"
    " ELSE says IS NULL AND script IS NULL AND every_min IS NULL"
    " AND page IS NULL AND tool_id IS NULL AND arguments IS NULL END"
)


def _columns() -> tuple[sa.Column, ...]:
    return (
        sa.Column("says", sa.Text()),
        sa.Column("script", sa.Text()),
        sa.Column("page", sa.Text()),
        sa.Column("tool_id", sa.Uuid()),
        sa.Column("arguments", JSONB()),
        sa.Column("every_min", sa.Integer()),
    )


def _kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_conditions_kind"), "conditions", type_="check")
    op.create_check_constraint(op.f("ck_conditions_kind"), "conditions", f"kind IN ({kinds})")


def upgrade() -> None:
    for column in _columns():
        op.add_column("conditions", column)
    _kinds(f"{_KINDS}, 'watch.script'")
    op.create_check_constraint(op.f("ck_conditions_watch"), "conditions", _WATCH)
    op.add_column("condition_states", sa.Column("run_id", sa.Uuid()))
    op.create_foreign_key(op.f("fk_condition_states_run_id_runs"), "condition_states", "runs", ["run_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint(op.f("fk_condition_states_run_id_runs"), "condition_states", type_="foreignkey")
    op.drop_column("condition_states", "run_id")
    op.drop_constraint(op.f("ck_conditions_watch"), "conditions", type_="check")
    # Such a condition is none of those before
    op.execute(
        "UPDATE reminders SET kind = 'at', at = now(), condition_id = NULL WHERE condition_id IN"
        " (SELECT id FROM conditions WHERE kind = 'watch.script')"
    )
    op.execute("DELETE FROM conditions WHERE kind = 'watch.script'")
    _kinds(_KINDS)
    for column in reversed(_columns()):
        op.drop_column("conditions", column.name)
