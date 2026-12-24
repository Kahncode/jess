"""
The app each connection signs in with: its id, for links to its project and the message for an admin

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
    op.add_column("connections", sa.Column("client_id", sa.Text(), nullable=True))
    check = "length(client_id) BETWEEN 1 AND 255"
    op.create_check_constraint(op.f("ck_connections_client_id"), "connections", check)


def downgrade() -> None:
    op.drop_column("connections", "client_id")
