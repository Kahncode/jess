"""
What was found of an effect's recipients, kept with it and with your yes

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("approval_grants", "effects")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("recipient_findings", JSONB(), server_default="[]", nullable=False))


def downgrade() -> None:
    for table in _TABLES:
        op.drop_column(table, "recipient_findings")
