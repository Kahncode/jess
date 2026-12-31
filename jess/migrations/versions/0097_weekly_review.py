"""
The weekly review: one for each week, what you settled in it, and the time kept for it

Revision ID: 0097
Revises: 0096
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0097"
down_revision: str | None = "0096"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REVIEWS, QUESTIONS, LEFT_OUT, TIMES = "weekly_reviews", "review_questions", "review_left_out", "review_times"
REVIEW_CHECKS = {
    "week": "week > '2001-01-01' AND EXTRACT(isodow FROM week) IN (1, 5, 6, 7)",
    "state": "state IN ('open', 'done', 'skipped', 'replaced')",
    "ended": "(state = 'open') = (ended_at IS NULL)",
}
QUESTION_CHECKS = {
    "answer": (
        "CASE about WHEN 'no_step' THEN answer IN ('wait', 'step', 'done')"
        " WHEN 'never' THEN answer IN ('next_week', 'not_next_week', 'leave_alone')"
        " WHEN 'in_the_way' THEN answer IN ('first_step', 'avoiding', 'something_else', 'leave_alone') ELSE false END"
    ),
}
TIME_CHECKS = {
    "times": "starts_at < ends_at",
    "event": "(event_id IS NULL) = (calendar_id IS NULL)",
}
ADDED = {
    "routine_runs": sa.Column("at_part_id", sa.Uuid(), nullable=True),
    "routine_run_parts": sa.Column("kind", sa.Text(), nullable=True),
    "plan_runs": sa.Column("week", sa.Date(), nullable=True),
    "week_objectives": sa.Column("said", sa.Text(), nullable=True),
}


def _checks(table: str, checks: dict[str, str]) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}")) for name, rule in checks.items()]


def _of_review(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["review_id"], [f"{REVIEWS}.id"], name=op.f(f"fk_{table}_review_id_{REVIEWS}"))


def _once(table: str, *columns: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint(*columns, name=op.f(f"uq_{table}_{'_'.join(columns)}"))


def _add_reviews() -> None:
    op.create_table(
        REVIEWS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("week", sa.Date(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        *_checks(REVIEWS, REVIEW_CHECKS),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{REVIEWS}_run_id_runs")),
        user_fk(REVIEWS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{REVIEWS}")),
    )
    same_week = sa.text("((week - '2001-01-01'::date + 3) / 7)")
    op.create_index("uq_weekly_reviews_user_id_week", REVIEWS, ["user_id", same_week], unique=True)
    is_open = sa.text("state = 'open'")
    op.create_index("uq_weekly_reviews_open", REVIEWS, ["user_id"], unique=True, postgresql_where=is_open)


def _add_what_you_settle() -> None:
    op.create_table(
        QUESTIONS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("about", sa.Text(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        *_checks(QUESTIONS, QUESTION_CHECKS),
        _of_review(QUESTIONS),
        item_fk(QUESTIONS),
        user_fk(QUESTIONS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{QUESTIONS}")),
        _once(QUESTIONS, "review_id", "item_id"),
    )
    op.create_table(
        LEFT_OUT,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        _of_review(LEFT_OUT),
        item_fk(LEFT_OUT),
        user_fk(LEFT_OUT),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{LEFT_OUT}")),
        _once(LEFT_OUT, "review_id", "item_id"),
    )


def _add_times() -> None:
    op.create_table(
        TIMES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("for_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("calendar_id", sa.Text(), nullable=True),
        sa.Column("event_id", sa.Text(), nullable=True),
        created_at_column(),
        *_checks(TIMES, TIME_CHECKS),
        user_fk(TIMES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TIMES}")),
        _once(TIMES, "user_id", "for_at"),
    )


def _ship(names: str) -> None:
    op.drop_constraint(op.f("ck_made_routines_shipped"), "made_routines", type_="check")
    op.create_check_constraint(op.f("ck_made_routines_shipped"), "made_routines", f"shipped IN ({names})")


def upgrade() -> None:
    _add_reviews()
    _add_what_you_settle()
    _add_times()
    run_sql_script(
        "".join(protect_user_rows(each) + record_changes(each) for each in (REVIEWS, QUESTIONS, LEFT_OUT, TIMES))
    )
    for table, column in ADDED.items():
        op.add_column(table, column)
    _ship("'brief', 'wrap', 'send_list', 'weekly_review'")
    said = "said IN ('done', 'partly_done', 'not_touched')"
    op.create_check_constraint(op.f("ck_week_objectives_said"), "week_objectives", said)


def downgrade() -> None:
    # The release before doesn't know it: it stays, as one of yours
    op.execute("ALTER TABLE made_routines DISABLE TRIGGER record_change")
    op.execute("UPDATE made_routines SET shipped = NULL WHERE shipped = 'weekly_review'")
    op.execute("ALTER TABLE made_routines ENABLE TRIGGER record_change")
    _ship("'brief', 'wrap', 'send_list'")
    for table, column in ADDED.items():
        op.drop_column(table, column.name)
    for table in (TIMES, LEFT_OUT, QUESTIONS, REVIEWS):
        op.drop_table(table)
