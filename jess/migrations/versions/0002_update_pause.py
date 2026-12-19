"""
The update pause: one row the host updater sets through the admin API, read by every transaction and job fetch

Jess starts unpaused. The app account reads and updates the row, and can neither add nor remove one.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "update_pause",
        sa.Column("id", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("id", name=op.f("ck_update_pause_single_row")),
        sa.CheckConstraint("state IN ('none', 'draining', 'read_only')", name=op.f("ck_update_pause_state")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_update_pause")),
    )
    op.execute("INSERT INTO update_pause (state, changed_at) VALUES ('none', now())")
    op.execute("REVOKE INSERT, DELETE ON update_pause FROM jess_app")


def downgrade() -> None:
    op.drop_table("update_pause")
