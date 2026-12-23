"""
A reminder that came late keeps until when Jess was offline, for the Inbox to say why it is late

`late_until` on `reminders`: set when a reminder arrives late, cleared when it arrives on time.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("reminders", sa.Column("late_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("reminders", "late_until")
