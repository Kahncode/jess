"""
The goals review beside the weekly one: both in `reviews`, the goals each went through, and how long each keeps

Revision ID: 0131
Revises: 0130
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0131"
down_revision: str | None = "0130"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BEFORE, REVIEWS, QUESTIONS, GOALS, TIMES = (
    "weekly_reviews",
    "reviews",
    "review_questions",
    "review_goals",
    "review_times",
)
ROUTINES = "made_routines"
OF_REVIEW = (QUESTIONS, "review_left_out")
# The weekly one's answers, then those of a number and of a goal that stalled
ANSWERS = (
    "CASE about WHEN 'no_step' THEN answer IN ('wait', 'step', 'done')"
    " WHEN 'never' THEN answer IN ('next_week', 'not_next_week', 'leave_alone')"
    " WHEN 'in_the_way' THEN answer IN ('first_step', 'avoiding', 'something_else', 'leave_alone')"
)
STALLED = (
    " WHEN 'number' THEN answer IN ('said', 'wait')"
    " WHEN 'nothing_serves' THEN answer IN ('step', 'wait', 'give_up')"
    " WHEN 'behind' THEN answer IN ('step', 'wait', 'give_up')"
    " WHEN 'not_moved' THEN answer IN ('step', 'wait', 'give_up')"
)
ROUTINE_CHECKS = {
    "rhythm": "NOT (monthly AND quarterly) AND (at IS NOT NULL OR NOT quarterly)",
    "length": (
        "length_min BETWEEN 15 AND 480"
        " AND (length_min IS NOT NULL) = (shipped IS NOT NULL AND shipped IN ('weekly_review', 'goals_review'))"
    ),
}
FOLLOWS = "'first_window', 'work_end', 'work_week_end'"
SHIPS = "'brief', 'wrap', 'send_list', 'weekly_review'"


def _check(table: str, name: str, rule: str) -> None:
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _uncheck(table: str, *names: str) -> None:
    for name in names:
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")


def _unrecorded(table: str, statement: str) -> None:
    """A change of the migration's own, which no command records."""
    op.execute(f"ALTER TABLE {table} DISABLE TRIGGER record_change")
    op.execute(statement)
    op.execute(f"ALTER TABLE {table} ENABLE TRIGGER record_change")


def _rename(was: str, now: str) -> None:
    op.rename_table(was, now)
    # What is undone names its table
    op.execute(f"UPDATE changes SET table_name = '{now}' WHERE table_name = '{was}'")
    for name in ("pk_{}", "fk_{}_user_id_users", "fk_{}_run_id_runs", "ck_{}_state", "ck_{}_ended"):
        op.execute(f"ALTER TABLE {now} RENAME CONSTRAINT {name.format(was)} TO {name.format(now)}")
    for table in OF_REVIEW:
        key = f"fk_{table}_review_id_"
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {key}{was} TO {key}{now}")


def _keep_both() -> None:
    op.drop_index("uq_weekly_reviews_user_id_week", BEFORE)
    op.drop_index("uq_weekly_reviews_open", BEFORE)
    _uncheck(BEFORE, "week")
    _rename(BEFORE, REVIEWS)
    op.alter_column(REVIEWS, "week", new_column_name="for_day")
    op.add_column(REVIEWS, sa.Column("kind", sa.Text(), nullable=False, server_default="weekly"))
    op.alter_column(REVIEWS, "kind", server_default=None)
    _check(REVIEWS, "kind", "kind IN ('weekly', 'goals')")
    weekly = "(kind <> 'weekly' OR EXTRACT(isodow FROM for_day) IN (1, 5, 6, 7))"
    _check(REVIEWS, "for_day", f"for_day > '2001-01-01' AND {weekly}")
    same_week = sa.text("((for_day - '2001-01-01'::date + 3) / 7)")
    for name, columns, where in (
        ("uq_reviews_user_id_week", ["user_id", same_week], "kind = 'weekly'"),
        ("uq_reviews_user_id_for_day", ["user_id", "for_day"], "kind = 'goals'"),
        ("uq_reviews_open", ["user_id", "kind"], "state = 'open'"),
    ):
        op.create_index(name, REVIEWS, columns, unique=True, postgresql_where=sa.text(where))


def _keep_goals() -> None:
    op.create_table(
        GOALS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("said", sa.Text(), nullable=True),
        sa.CheckConstraint("said IN ('reached', 'partly_reached', 'not_reached')", name=op.f(f"ck_{GOALS}_said")),
        sa.ForeignKeyConstraint(["review_id"], [f"{REVIEWS}.id"], name=op.f(f"fk_{GOALS}_review_id_{REVIEWS}")),
        item_fk(GOALS),
        user_fk(GOALS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{GOALS}")),
        sa.UniqueConstraint("review_id", "item_id", name=op.f(f"uq_{GOALS}_review_id_item_id")),
    )
    run_sql_script(protect_user_rows(GOALS) + record_changes(GOALS))


def _time_each() -> None:
    op.add_column(TIMES, sa.Column("kind", sa.Text(), nullable=False, server_default="weekly"))
    op.add_column(TIMES, sa.Column("length_min", sa.Integer(), nullable=False, server_default="30"))
    for column in ("kind", "length_min"):
        op.alter_column(TIMES, column, server_default=None)
    _check(TIMES, "kind", "kind IN ('weekly', 'goals')")
    _check(TIMES, "length", "length_min > 0")
    op.drop_constraint(op.f("uq_review_times_user_id_for_at"), TIMES, type_="unique")
    op.create_unique_constraint(op.f("uq_review_times_user_id_kind_for_at"), TIMES, ["user_id", "kind", "for_at"])


def upgrade() -> None:
    _keep_both()
    _keep_goals()
    _time_each()
    _uncheck(QUESTIONS, "answer")
    _check(QUESTIONS, "answer", f"{ANSWERS}{STALLED} ELSE false END")
    op.drop_constraint(op.f("uq_review_questions_review_id_item_id"), QUESTIONS, type_="unique")
    once = ["review_id", "item_id", "about"]
    op.create_unique_constraint(op.f("uq_review_questions_review_id_item_id_about"), QUESTIONS, once)
    op.add_column(ROUTINES, sa.Column("quarterly", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(ROUTINES, sa.Column("length_min", sa.Integer(), nullable=True))
    _unrecorded(ROUTINES, "UPDATE made_routines SET length_min = 30 WHERE shipped = 'weekly_review'")
    _uncheck(ROUTINES, "follows", "shipped")
    _check(ROUTINES, "follows", f"follows IN ({FOLLOWS}, 'quarter_end')")
    _check(ROUTINES, "shipped", f"shipped IN ({SHIPS}, 'goals_review')")
    for name, rule in ROUTINE_CHECKS.items():
        _check(ROUTINES, name, rule)


def _forget_goals_reviews() -> None:
    """The release before has no place for them."""
    op.drop_table(GOALS)
    for table in OF_REVIEW:
        of_goals = f"review_id IN (SELECT id FROM {REVIEWS} WHERE kind = 'goals')"
        _unrecorded(table, f"DELETE FROM {table} WHERE {of_goals}")
    _unrecorded(QUESTIONS, f"DELETE FROM {QUESTIONS} WHERE about = 'number'")
    for table in (REVIEWS, TIMES):
        _unrecorded(table, f"DELETE FROM {table} WHERE kind = 'goals'")


def _keep_one() -> None:
    for name in ("uq_reviews_user_id_week", "uq_reviews_user_id_for_day", "uq_reviews_open"):
        op.drop_index(name, REVIEWS)
    _uncheck(REVIEWS, "kind", "for_day")
    op.drop_column(REVIEWS, "kind")
    op.alter_column(REVIEWS, "for_day", new_column_name="week")
    _rename(REVIEWS, BEFORE)
    _check(BEFORE, "week", "week > '2001-01-01' AND EXTRACT(isodow FROM week) IN (1, 5, 6, 7)")
    same_week = sa.text("((week - '2001-01-01'::date + 3) / 7)")
    op.create_index("uq_weekly_reviews_user_id_week", BEFORE, ["user_id", same_week], unique=True)
    is_open = sa.text("state = 'open'")
    op.create_index("uq_weekly_reviews_open", BEFORE, ["user_id"], unique=True, postgresql_where=is_open)


def downgrade() -> None:
    _forget_goals_reviews()
    _uncheck(ROUTINES, *ROUTINE_CHECKS, "follows", "shipped")
    # It stays, as one of yours, each quarter's end being each month for the release before
    week_ends = "follows = CASE follows WHEN 'quarter_end' THEN 'work_week_end' ELSE follows END"
    shipped = "shipped = NULLIF(shipped, 'goals_review')"
    _unrecorded(ROUTINES, f"UPDATE made_routines SET {shipped}, {week_ends}, monthly = monthly OR quarterly")
    op.drop_column(ROUTINES, "length_min")
    op.drop_column(ROUTINES, "quarterly")
    _check(ROUTINES, "follows", f"follows IN ({FOLLOWS})")
    _check(ROUTINES, "shipped", f"shipped IN ({SHIPS})")
    op.drop_constraint(op.f("uq_review_questions_review_id_item_id_about"), QUESTIONS, type_="unique")
    op.create_unique_constraint(op.f("uq_review_questions_review_id_item_id"), QUESTIONS, ["review_id", "item_id"])
    _uncheck(QUESTIONS, "answer")
    _check(QUESTIONS, "answer", f"{ANSWERS} ELSE false END")
    op.drop_constraint(op.f("uq_review_times_user_id_kind_for_at"), TIMES, type_="unique")
    op.create_unique_constraint(op.f("uq_review_times_user_id_for_at"), TIMES, ["user_id", "for_at"])
    _uncheck(TIMES, "kind", "length")
    op.drop_column(TIMES, "length_min")
    op.drop_column(TIMES, "kind")
    _keep_one()
