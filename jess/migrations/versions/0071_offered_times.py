"""
The free times offered for a meeting, until one is taken

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0071"
down_revision: str | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OFFERS = "offered_times"
_CHECKS = {
    "people": "cardinality(person_ids) BETWEEN 1 AND 20",
    "times": "cardinality(starts_at) BETWEEN 1 AND 3",
    "minutes": "minutes BETWEEN 5 AND 720",
    "outcome": "outcome IN ('answered', 'taken', 'past', 'replaced')",
}


def upgrade() -> None:
    op.create_table(
        OFFERS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("person_ids", postgresql.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("starts_at", postgresql.ARRAY(sa.DateTime(timezone=True)), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("offered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{OFFERS}_{name}")) for name, check in _CHECKS.items()),
        user_fk(OFFERS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{OFFERS}")),
    )
    op.create_index(f"ix_{OFFERS}_open", OFFERS, ["user_id"], postgresql_where=sa.text("outcome IS NULL"))
    run_sql_script(protect_user_rows(OFFERS))


def downgrade() -> None:
    op.drop_table(OFFERS)
