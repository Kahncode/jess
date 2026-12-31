"""
Imported notes: the question that asks who wrote them

Revision ID: 0119
Revises: 0118
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0119"
down_revision: str | None = "0118"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QUESTIONS = "import_questions"


def upgrade() -> None:
    op.add_column(QUESTIONS, sa.Column("written_pieces", postgresql.ARRAY(sa.Uuid()), nullable=True))


def downgrade() -> None:
    op.drop_column(QUESTIONS, "written_pieces")
