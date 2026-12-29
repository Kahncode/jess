"""
What searches the web, and the search engines left alone for a while

Revision ID: 0097
Revises: 0096
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0097"
down_revision: str | None = "0096"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "ck_settings_web_search"


def upgrade() -> None:
    op.add_column("settings", sa.Column("web_search", sa.Text(), server_default=sa.text("'jess'"), nullable=False))
    op.create_check_constraint(op.f(CHECK), "settings", "web_search IN ('jess', 'provider')")
    op.create_table(
        "engine_rests",
        sa.Column("engine", sa.Text(), nullable=False),
        sa.Column("refusals", sa.Integer(), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("refusals >= 1", name=op.f("ck_engine_rests_refusals")),
        sa.PrimaryKeyConstraint("engine", name=op.f("pk_engine_rests")),
    )


def downgrade() -> None:
    op.drop_table("engine_rests")
    op.drop_constraint(op.f(CHECK), "settings", type_="check")
    op.drop_column("settings", "web_search")
