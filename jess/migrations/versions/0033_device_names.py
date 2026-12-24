"""
What the app says of each signed-in device: its model, whether the browser is Brave, whether Jess is installed

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("model", sa.Text(), nullable=True))
    op.add_column("sessions", sa.Column("brave", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("sessions", sa.Column("installed", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_check_constraint(op.f("ck_sessions_model"), "sessions", "length(model) BETWEEN 1 AND 64")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_sessions_model"), "sessions", type_="check")
    for column in ("installed", "brave", "model"):
        op.drop_column("sessions", column)
