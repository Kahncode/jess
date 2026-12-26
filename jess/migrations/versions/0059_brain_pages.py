"""
The brain's pages: which version of each file the command layer last left

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script, user_fk, user_id_column

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "brain_pages"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.CheckConstraint("length(path) BETWEEN 1 AND 500", name=op.f(f"ck_{TABLE}_path")),
        sa.CheckConstraint("version ~ '^[0-9a-f]{40}$'", name=op.f(f"ck_{TABLE}_version")),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("user_id", "path", name=op.f(f"uq_{TABLE}_user_id_path")),
    )
    run_sql_script(protect_user_rows(TABLE) + record_changes(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
