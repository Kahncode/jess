"""
Trying a part of a routine before it is saved: what starts such a run

Revision ID: 0090
Revises: 0089
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0090"
down_revision: str | None = "0089"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TRIGGERS = "'wake', 'test_fire', 'chat', 'background', 'routine_part', 'run', 'answer'"


def _triggers(more: str) -> None:
    op.drop_constraint(op.f("ck_runs_trigger"), "runs", type_="check")
    op.create_check_constraint(op.f("ck_runs_trigger"), "runs", f"trigger IN ({_TRIGGERS}{more})")


def upgrade() -> None:
    _triggers(", 'part_try'")


def downgrade() -> None:
    # A try means nothing to the release before, which has no such trigger
    op.execute("UPDATE runs SET trigger = 'background' WHERE trigger = 'part_try'")
    _triggers("")
