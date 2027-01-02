"""
Imported notes: the question that asks who wrote them, and the lines whose links wait for a later part

Revision ID: 0126
Revises: 0125
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0126"
down_revision: str | None = "0125"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QUESTIONS, THINGS = "import_questions", "import_things"


def upgrade() -> None:
    op.add_column(QUESTIONS, sa.Column("written_pieces", postgresql.ARRAY(sa.Uuid()), nullable=True))
    op.add_column(THINGS, sa.Column("waiting_lines", postgresql.ARRAY(sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column(THINGS, "waiting_lines")
    op.drop_column(QUESTIONS, "written_pieces")
