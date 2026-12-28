"""
The day an address or a person's hours were said, by you or by whoever claims them

Revision ID: 0092
Revises: 0091
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0092"
down_revision: str | None = "0091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("contact_addresses", "opening_hours")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("said_on", sa.Date(), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "said_on")
