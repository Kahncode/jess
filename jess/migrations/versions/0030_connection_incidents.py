"""
Since when an account can't be read, what changed since its last sign-in, and where the Jess calendar is moving

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("connections", sa.Column("broken_since", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_connections_broken_since"), "connections", "broken_since IS NULL OR health = 'broken'"
    )
    op.add_column("connection_reads", sa.Column("changed", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint(op.f("ck_connection_reads_changed"), "connection_reads", "changed >= 0")
    op.add_column("jess_calendars", sa.Column("moving_to", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("jess_calendars", "moving_to")
    op.drop_column("connection_reads", "changed")
    op.drop_column("connections", "broken_since")
