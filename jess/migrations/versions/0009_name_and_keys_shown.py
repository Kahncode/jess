"""
The user's name and whether keys show on buttons, in the settings

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("name", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_settings_name"), "settings", "name = btrim(name) AND length(name) BETWEEN 1 AND 100"
    )
    op.add_column("settings", sa.Column("keys_shown", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    op.drop_column("settings", "keys_shown")
    op.drop_column("settings", "name")
