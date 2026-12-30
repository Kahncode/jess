"""
What you decide of a script or a skill: pinned, locked, and one that was parked brought back

Revision ID: 0109
Revises: 0108
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0109"
down_revision: str | None = "0108"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILES, SKILLS = "library_files", "skills"


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.text("false"), nullable=False)


def upgrade() -> None:
    op.add_column(FILES, _flag("pinned"))
    op.add_column(FILES, _flag("locked"))
    op.add_column(SKILLS, _flag("locked"))
    op.add_column(SKILLS, sa.Column("brought_back_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column(SKILLS, "brought_back_at")
    op.drop_column(SKILLS, "locked")
    op.drop_column(FILES, "locked")
    op.drop_column(FILES, "pinned")
