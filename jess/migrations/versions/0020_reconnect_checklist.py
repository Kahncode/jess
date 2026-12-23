"""
The reconnect checklist: which secrets the vault lost, and which are back

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("secrets", sa.Column("missing_since", sa.DateTime(timezone=True), nullable=True))
    op.add_column("secrets", sa.Column("back_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f("ck_secrets_back"), "secrets", "back_at IS NULL OR missing_since IS NOT NULL")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_secrets_back"), "secrets")
    op.drop_column("secrets", "back_at")
    op.drop_column("secrets", "missing_since")
