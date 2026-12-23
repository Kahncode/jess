"""
Late wakes: runs that ran late or were missed while Jess was offline, and your late limit per routine

A run from a wake that came due while Jess was offline keeps the time it was for (`late_for`). One past its late limit
is `missed`: it has no job, and belongs to the missed card (`decision_id`). `routines.late_limit` is your late limit for
a routine, once set (`late_limit_set`): a duration, or always when empty.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_CHECKS = {
    "status": "status IN ('running', 'finished', 'interrupted', 'skipped', 'blocked', 'missed')",
    "finished": (
        "(status = 'finished') = (result IS NOT NULL)"
        " AND (status IN ('finished', 'skipped', 'blocked', 'missed')) = (output IS NOT NULL AND finished_at IS NOT NULL)"
    ),
    "missed": (
        "(status = 'missed') = (job_id IS NULL) AND (status = 'missed') = (decision_id IS NOT NULL)"
        " AND (status <> 'missed' OR late_for IS NOT NULL)"
    ),
}
OLD_CHECKS = {
    "status": "status IN ('running', 'finished', 'interrupted', 'skipped', 'blocked')",
    "finished": (
        "(status = 'finished') = (result IS NOT NULL)"
        " AND (status IN ('finished', 'skipped', 'blocked')) = (output IS NOT NULL AND finished_at IS NOT NULL)"
    ),
}


def _replace_checks(checks: dict[str, str], dropped: Sequence[str]) -> None:
    for name in dropped:
        op.drop_constraint(op.f(f"ck_runs_{name}"), "runs", type_="check")
    for name, check in checks.items():
        op.create_check_constraint(op.f(f"ck_runs_{name}"), "runs", check)


def upgrade() -> None:
    op.add_column("runs", sa.Column("late_for", sa.DateTime(timezone=True), nullable=True))
    op.add_column("runs", sa.Column("decision_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_runs_decision_id_decisions"), "runs", "decisions", ["decision_id"], ["id"])
    op.create_index("ix_runs_decision_id", "runs", ["decision_id"], postgresql_where=sa.text("decision_id IS NOT NULL"))
    op.alter_column("runs", "job_id", nullable=True)
    _replace_checks(NEW_CHECKS, ["status", "finished"])
    op.add_column("routines", sa.Column("late_limit_set", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("routines", sa.Column("late_limit", sa.Interval(), nullable=True))
    op.create_check_constraint(op.f("ck_routines_late_limit_set"), "routines", "late_limit_set OR late_limit IS NULL")
    op.create_check_constraint(op.f("ck_routines_late_limit"), "routines", "late_limit >= interval '0'")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_routines_late_limit"), "routines", type_="check")
    op.drop_constraint(op.f("ck_routines_late_limit_set"), "routines", type_="check")
    op.drop_column("routines", "late_limit")
    op.drop_column("routines", "late_limit_set")
    # Missed runs have no job: the previous schema can't hold them
    op.execute("DELETE FROM runs WHERE status = 'missed'")
    _replace_checks(OLD_CHECKS, ["status", "finished", "missed"])
    op.alter_column("runs", "job_id", nullable=False)
    op.drop_index("ix_runs_decision_id", table_name="runs")
    op.drop_constraint(op.f("fk_runs_decision_id_decisions"), "runs", type_="foreignkey")
    op.drop_column("runs", "decision_id")
    op.drop_column("runs", "late_for")
