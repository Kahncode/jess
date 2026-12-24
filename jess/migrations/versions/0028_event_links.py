"""
The page of each event at its provider, in the copy of the calendars

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("calendar_events", sa.Column("link", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_calendar_events_link"), "calendar_events", "link ~ '^https://' AND length(link) <= 2048"
    )


def downgrade() -> None:
    op.drop_column("calendar_events", "link")
