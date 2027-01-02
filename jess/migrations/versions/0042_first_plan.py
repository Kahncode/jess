"""
The first plan, shown before it is written: a kind of run, the plan it shows, and the run that writes it

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KIND = sa.schema.conv("ck_plan_runs_kind")


def upgrade() -> None:
    op.add_column("plan_runs", sa.Column("keeps", sa.Uuid(), nullable=True))
    op.add_column("plan_runs", sa.Column("draft", JSONB(none_as_null=True), nullable=True))
    op.create_foreign_key(op.f("fk_plan_runs_keeps_plan_runs"), "plan_runs", "plan_runs", ["keeps"], ["id"])
    op.drop_constraint(KIND, "plan_runs")
    op.create_check_constraint(KIND, "plan_runs", "kind IN ('replan', 'exception', 'preview')")
    op.create_check_constraint(
        op.f("ck_plan_runs_draft"), "plan_runs", "(draft IS NOT NULL) = (kind = 'preview' AND status = 'planned')"
    )
    op.create_check_constraint(op.f("ck_plan_runs_keeps"), "plan_runs", "keeps IS NULL OR kind <> 'exception'")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_plan_runs_keeps"), "plan_runs")
    op.drop_constraint(op.f("ck_plan_runs_draft"), "plan_runs")
    # No other table refers to these runs, and the kind they have is gone
    op.execute("UPDATE plan_runs SET keeps = NULL")
    op.execute("DELETE FROM plan_runs WHERE kind = 'preview'")
    op.drop_constraint(KIND, "plan_runs")
    op.create_check_constraint(KIND, "plan_runs", "kind IN ('replan', 'exception')")
    op.drop_constraint(op.f("fk_plan_runs_keeps_plan_runs"), "plan_runs")
    op.drop_column("plan_runs", "draft")
    op.drop_column("plan_runs", "keeps")
