"""
Notes before a meeting

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0072"
down_revision: str | None = "0071"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOTES = "meeting_notes"
_CHECKS = {
    "digest": "digest ~ '^[0-9a-f]{64}$'",
    "tries": "tries >= 0",
    "made": "(notes IS NULL) = (made_at IS NULL)",
}


def upgrade() -> None:
    op.create_table(
        NOTES,
        sa.Column("event_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("tries", sa.Integer(), nullable=False),
        sa.Column("notes", JSONB(), nullable=True),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=True),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{NOTES}_{name}")) for name, check in _CHECKS.items()),
        user_fk(NOTES),
        sa.ForeignKeyConstraint(
            ["event_id"], ["calendar_events.id"], name=op.f(f"fk_{NOTES}_event_id_calendar_events"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f(f"pk_{NOTES}")),
    )
    run_sql_script(protect_user_rows(NOTES))


def downgrade() -> None:
    op.drop_table(NOTES)
