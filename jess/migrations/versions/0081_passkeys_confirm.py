"""
A passkey confirms adding another, and going back to a time

Revision ID: 0081
Revises: 0080
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0081"
down_revision: str | None = "0080"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "passkey_challenges"
PURPOSE = "ck_passkey_challenges_purpose"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("go_back_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("undoes", sa.Uuid(), nullable=True))
    op.drop_constraint(op.f(PURPOSE), TABLE, type_="check")
    purposes = "purpose IN ('sign_in', 'setup', 'add', 'confirm_add', 'going_back')"
    op.create_check_constraint(op.f(PURPOSE), TABLE, purposes)
    one = "num_nonnulls(go_back_at, undoes) = (purpose = 'going_back')::integer"
    op.create_check_constraint(op.f("ck_passkey_challenges_going_back"), TABLE, one)


def downgrade() -> None:
    # Good for five minutes: whoever was asked is asked again
    op.execute(f"DELETE FROM {TABLE} WHERE purpose IN ('confirm_add', 'going_back')")
    op.drop_constraint(op.f("ck_passkey_challenges_going_back"), TABLE, type_="check")
    op.drop_constraint(op.f(PURPOSE), TABLE, type_="check")
    op.create_check_constraint(op.f(PURPOSE), TABLE, "purpose IN ('sign_in', 'setup', 'add')")
    op.drop_column(TABLE, "undoes")
    op.drop_column(TABLE, "go_back_at")
