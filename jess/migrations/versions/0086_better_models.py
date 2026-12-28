"""
What the monthly look at models compares: a model's public score, and when it ends

Revision ID: 0086
Revises: 0085
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0086"
down_revision: str | None = "0085"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENDING = ("model_prices", "speech_models", "embedding_models")


def upgrade() -> None:
    op.add_column("model_prices", sa.Column("score", sa.Numeric(5, 2), nullable=True))
    op.create_check_constraint(op.f("ck_model_prices_score"), "model_prices", "score > 0 AND score <= 100")
    for table in ENDING:
        op.add_column(table, sa.Column("ends_on", sa.Date(), nullable=True))


def downgrade() -> None:
    for table in ENDING:
        op.drop_column(table, "ends_on")
    op.drop_column("model_prices", "score")
