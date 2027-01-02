"""
Coaching: the question it asks, and a day's limit for some days or for one week alone

Revision ID: 0132
Revises: 0131
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0132"
down_revision: str | None = "0131"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QUESTIONS = "coaching_questions"
CHECKS = {
    "mode": "mode IN ('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')",
    "weekday": "weekday BETWEEN 0 AND 6",
    "about": (
        "CASE about WHEN 'limit' THEN num_nonnulls(minutes, tasks) = 1 AND item_id IS NULL"
        " WHEN 'objective' THEN item_id IS NOT NULL AND num_nonnulls(minutes, tasks, weekday, mode) = 0 ELSE false END"
    ),
    "limit": "minutes BETWEEN 1 AND 1440 AND tasks BETWEEN 1 AND 100",
    "answer": "answer IN ('yes', 'no')",
}
COLUMNS = ("minutes", "tasks", "break_minutes", "days", "starts", "ends", "words", "script", "version")
# The parameters of each kind: those it needs, then those it may have
KINDS = {
    "hours": ((), ("days",)),
    "gap": (("minutes",), ()),
    "no_go": (("starts", "ends"), ("days",)),
    "limit_day": ((), ("minutes", "tasks", "starts", "ends")),
    "limit_week": (("minutes",), ()),
    "longest_task": (("minutes",), ()),
    "preferred": (("starts", "ends"), ("days",)),
    "longest_without_break": (("minutes", "break_minutes"), ()),
    "break_per_hour": (("break_minutes",), ()),
    "own_words": (("words", "script", "version"), ()),
}
NOW = KINDS | {"limit_day": ((), ("minutes", "tasks", "days", "starts", "ends", "week"))}


def _check_parameters(columns: tuple[str, ...], kinds: dict[str, tuple[tuple[str, ...], tuple[str, ...]]]) -> None:
    whens = []
    for kind, (needed, allowed) in kinds.items():
        parts = [f"{name} IS NOT NULL" for name in needed]
        parts += [f"{name} IS NULL" for name in columns if name not in {*needed, *allowed}]
        parts += ["num_nonnulls(minutes, tasks) = 1"] if kind == "limit_day" else []
        whens.append(f"WHEN '{kind}' THEN {' AND '.join(parts)}")
    op.drop_constraint(op.f("ck_rules_parameters"), "rules", type_="check")
    op.create_check_constraint(op.f("ck_rules_parameters"), "rules", f"CASE kind {' '.join(whens)} ELSE false END")


def upgrade() -> None:
    op.add_column("rules", sa.Column("week", sa.Date(), nullable=True))
    _check_parameters((*COLUMNS, "week"), NOW)
    op.create_table(
        QUESTIONS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("part_id", sa.Uuid(), nullable=False),
        sa.Column("week", sa.Date(), nullable=False),
        sa.Column("about", sa.Text(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("tasks", sa.Integer(), nullable=True),
        sa.Column("weekday", sa.SmallInteger(), nullable=True),
        sa.Column("mode", sa.Text(), nullable=True),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{QUESTIONS}_{name}")) for name, check in CHECKS.items()),
        sa.ForeignKeyConstraint(
            ["part_id"], ["routine_run_parts.id"], name=op.f(f"fk_{QUESTIONS}_part_id_routine_run_parts")
        ),
        item_fk(QUESTIONS),
        user_fk(QUESTIONS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{QUESTIONS}")),
        sa.UniqueConstraint("part_id", name=op.f(f"uq_{QUESTIONS}_part_id")),
    )
    run_sql_script(protect_user_rows(QUESTIONS))
    # The run that asks writes it; only what you answer is a command's
    run_sql_script(f"""
        CREATE TRIGGER record_change AFTER UPDATE OR DELETE ON {QUESTIONS}
            FOR EACH ROW EXECUTE FUNCTION jess_record_change('id');
    """)


def downgrade() -> None:
    op.drop_table(QUESTIONS)
    op.execute("ALTER TABLE rules DISABLE TRIGGER USER")
    op.execute("DELETE FROM rules WHERE week IS NOT NULL OR (kind = 'limit_day' AND days IS NOT NULL)")
    op.execute("ALTER TABLE rules ENABLE TRIGGER USER")
    _check_parameters(COLUMNS, KINDS)
    op.drop_column("rules", "week")
