"""
What you never get to, prepared: when a task was looked at for it, and the steps left for you

Revision ID: 0122
Revises: 0121
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import run_sql_script

revision: str = "0122"
down_revision: str | None = "0121"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORIGINS = "origin_kind IN ('you', 'jess_breakdown', 'extracted', 'import', 'agent')"
ORIGINS_WITH_LEFT = "origin_kind IN ('you', 'jess_breakdown', 'jess_left', 'extracted', 'import', 'agent')"


def _replace_origins(rule: str) -> None:
    op.drop_constraint(op.f("ck_items_origin_kind"), "items", type_="check")
    op.create_check_constraint(op.f("ck_items_origin_kind"), "items", rule)


def upgrade() -> None:
    op.add_column("work_looks", sa.Column("never_at", sa.DateTime(timezone=True), nullable=True))
    _replace_origins(ORIGINS_WITH_LEFT)


def downgrade() -> None:
    # An item's origin never changes, but for this
    run_sql_script("""
        ALTER TABLE items DISABLE TRIGGER USER;
        UPDATE items SET origin_kind = 'jess_breakdown' WHERE origin_kind = 'jess_left';
        ALTER TABLE items ENABLE TRIGGER USER;
    """)
    _replace_origins(ORIGINS)
    op.drop_column("work_looks", "never_at")
