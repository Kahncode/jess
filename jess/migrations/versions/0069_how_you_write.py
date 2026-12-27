"""
How you write: the version of its page, the interview about it, and what you corrected in drafts

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PAGES, INTERVIEWS, QUESTIONS = "writing_pages", "writing_interviews", "writing_questions"
CORRECTIONS, DRAFTS = "writing_corrections", "writing_corrected_drafts"
TABLES = (PAGES, INTERVIEWS, QUESTIONS, CORRECTIONS, DRAFTS)


def _create(table: str, *parts: sa.Column | sa.Constraint) -> None:
    shared = (sa.Column("id", sa.Uuid(), nullable=False), user_id_column())
    op.create_table(table, *shared, *parts, user_fk(table), sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")))


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _key(table: str, column: str, to: str, ondelete: str | None = None) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{to}.id"], name=op.f(f"fk_{table}_{column}_{to}"), ondelete=ondelete)


def _once(table: str, *columns: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint(*columns, name=op.f(f"uq_{table}_{'_'.join(columns)}"))


def _create_interviews() -> None:
    _create(
        INTERVIEWS,
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        sa.Column("reading_run_id", sa.Uuid(), nullable=True),
        sa.Column("emails", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("seen", postgresql.JSONB(), server_default="[]", nullable=False),
        created_at_column(),
        sa.CheckConstraint("emails >= 0", name=op.f(f"ck_{INTERVIEWS}_emails")),
        _key(INTERVIEWS, "chat_id", "chats", "CASCADE"),
        _key(INTERVIEWS, "reading_run_id", "runs"),
        _once(INTERVIEWS, "chat_id"),
    )
    op.create_index(f"ix_{INTERVIEWS}_reading_run_id", INTERVIEWS, ["reading_run_id"])
    _create(
        QUESTIONS,
        sa.Column("interview_id", sa.Uuid(), nullable=False),
        _text("topic"),
        _text("part"),
        sa.Column("decision_id", sa.Uuid(), nullable=False),
        _key(QUESTIONS, "interview_id", INTERVIEWS, "CASCADE"),
        _once(QUESTIONS, "interview_id", "topic", "part"),
    )


def _create_corrections() -> None:
    _create(
        CORRECTIONS,
        sa.Column("part_id", sa.Uuid(), nullable=False),
        _text("line"),
        created_at_column(),
        sa.CheckConstraint("length(line) BETWEEN 1 AND 200", name=op.f(f"ck_{CORRECTIONS}_line")),
        _once(CORRECTIONS, "user_id", "part_id", "line"),
    )
    _create(
        DRAFTS,
        sa.Column("correction_id", sa.Uuid(), nullable=False),
        _text("draft"),
        _key(DRAFTS, "correction_id", CORRECTIONS, "CASCADE"),
        _once(DRAFTS, "correction_id", "draft"),
    )


def upgrade() -> None:
    _create(
        PAGES,
        _text("version"),
        sa.CheckConstraint("version ~ '^[0-9a-f]{40}$'", name=op.f(f"ck_{PAGES}_version")),
        _once(PAGES, "user_id"),
    )
    _create_interviews()
    _create_corrections()
    run_sql_script("".join(protect_user_rows(table) for table in TABLES) + record_changes(PAGES))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
