"""
The size of the backups in your bucket to be warned at, in the settings

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("backup_limit_gb", sa.Integer(), server_default=sa.text("5"), nullable=False))
    op.create_check_constraint(op.f("ck_settings_backup_limit_gb"), "settings", "backup_limit_gb > 0")


def downgrade() -> None:
    op.drop_column("settings", "backup_limit_gb")
