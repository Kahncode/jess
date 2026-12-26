"""
Your own words in a message Jess wrote around your answer to a card

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057"
down_revision: str | None = "0056"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "ck_messages_own_words"


def upgrade() -> None:
    op.add_column("messages", sa.Column("own_words", sa.Text(), nullable=True))
    op.create_check_constraint(op.f(CHECK), "messages", "author = 'you' OR own_words IS NULL")


def downgrade() -> None:
    op.drop_constraint(op.f(CHECK), "messages", type_="check")
    op.drop_column("messages", "own_words")
