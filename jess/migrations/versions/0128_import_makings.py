"""
Jobs, scripts and skills of an import: in parts of one kind, and how far the writing of each is

Revision ID: 0128
Revises: 0127
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0128"
down_revision: str | None = "0127"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PARTS, MAKINGS = "import_parts", "import_makings"
_CHECKS = {
    "state": "state IN ('waiting', 'writing', 'written', 'made', 'failed')",
    "run": "(state = 'writing') = (run_id IS NOT NULL)",
    "draft": "(state = 'written') = (draft_id IS NOT NULL)",
    "missing": "(state = 'failed') = (missing IS NOT NULL) AND tries >= 0",
}


def _kinds(kinds: str) -> None:
    name = op.f(f"ck_{PARTS}_kind")
    op.create_check_constraint(name, PARTS, f"kind IN ({kinds})")


def upgrade() -> None:
    op.drop_constraint(op.f(f"ck_{PARTS}_kind"), PARTS)
    op.execute(f"UPDATE {PARTS} SET kind = 'work' WHERE kind IN ('jobs', 'scripts', 'skills')")
    _kinds("'tasks', 'rules', 'notes', 'work'")
    op.create_table(
        MAKINGS,
        sa.Column("thing_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("state", sa.Text(), server_default="waiting", nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("draft_id", sa.Uuid(), nullable=True),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("missing", sa.Text(), nullable=True),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{MAKINGS}_{name}")) for name, check in _CHECKS.items()),
        sa.ForeignKeyConstraint(["thing_id"], ["import_things.id"], name=op.f(f"fk_{MAKINGS}_thing_id_import_things")),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{MAKINGS}_run_id_runs")),
        user_fk(MAKINGS),
        sa.PrimaryKeyConstraint("thing_id", name=op.f(f"pk_{MAKINGS}")),
    )
    run_sql_script(protect_user_rows(MAKINGS))


def downgrade() -> None:
    op.drop_table(MAKINGS)
    op.drop_constraint(op.f(f"ck_{PARTS}_kind"), PARTS)
    op.execute(f"UPDATE {PARTS} SET kind = 'jobs' WHERE kind = 'work'")
    _kinds("'tasks', 'rules', 'notes', 'jobs', 'scripts', 'skills'")
