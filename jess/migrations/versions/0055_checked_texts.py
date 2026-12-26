"""
The texts from outside that were checked for orders to Jess, by their hash

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "checked_texts"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        created_at_column(),
        sa.CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name=op.f(f"ck_{TABLE}_digest")),
        sa.ForeignKeyConstraint(["decision_id"], ["decisions.id"], name=op.f(f"fk_{TABLE}_decision_id_decisions")),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("user_id", "digest", name=op.f(f"uq_{TABLE}_user_id_digest")),
    )
    op.create_index(f"ix_{TABLE}_decision_id", TABLE, ["decision_id"])
    run_sql_script(protect_user_rows(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
