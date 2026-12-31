"""
What Jess learns from its work: scripts that broke and were mended, tasks asked for before, and looking back

Revision ID: 0112
Revises: 0111
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0112"
down_revision: str | None = "0111"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REPAIRS, TASKS, LOOKS, SETTINGS = "script_repairs", "asked_tasks", "look_backs", "settings"


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _fk(table: str, column: str, to: str, ondelete: str | None = None) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{to}.id"], name=op.f(f"fk_{table}_{column}_{to}"), ondelete=ondelete)


def _create_repairs() -> None:
    op.create_table(
        REPAIRS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *(sa.Column(name, sa.Text(), nullable=False) for name in ("script", "version", "digest", "state")),
        sa.Column("tries", sa.Integer(), server_default="0", nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=True),
        sa.Column("given", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("journal", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        created_at_column(),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        _check(REPAIRS, "state", "state IN ('mending', 'mended', 'stuck', 'ended')"),
        _check(REPAIRS, "digests", "version ~ '^[0-9a-f]{40}$' AND digest ~ '^[0-9a-f]{64}$'"),
        _check(REPAIRS, "tries", "tries >= 0"),
        _check(REPAIRS, "card", "state = 'stuck' OR decision_id IS NULL"),
        _check(REPAIRS, "journal", "state = 'stuck' OR journal IS NULL"),
        _check(REPAIRS, "rule", "rule_id IS NULL OR given IS NOT NULL"),
        _fk(REPAIRS, "run_id", "runs"),
        _fk(REPAIRS, "decision_id", "decisions"),
        user_fk(REPAIRS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{REPAIRS}")),
    )
    op.create_index("ix_script_repairs_script", REPAIRS, ["user_id", "script", "digest"])
    op.create_index("ix_script_repairs_decision_id", REPAIRS, ["decision_id"])


def _create_tasks() -> None:
    op.create_table(
        TASKS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("said", sa.Text(), nullable=False),
        sa.Column("words", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("steps", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("settled", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        _check(TASKS, "said", "length(said) BETWEEN 1 AND 4000"),
        _fk(TASKS, "run_id", "runs"),
        _fk(TASKS, "chat_id", "chats", "CASCADE"),
        user_fk(TASKS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TASKS}")),
        sa.UniqueConstraint("run_id", name=op.f(f"uq_{TASKS}_run_id")),
    )
    op.create_index("ix_asked_tasks_words", TASKS, ["words"], postgresql_using="gin")
    op.create_index("ix_asked_tasks_chat_id", TASKS, ["chat_id"])


def _create_looks() -> None:
    op.create_table(
        LOOKS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        created_at_column(),
        _fk(LOOKS, "chat_id", "chats", "CASCADE"),
        _fk(LOOKS, "run_id", "runs"),
        user_fk(LOOKS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{LOOKS}")),
        sa.UniqueConstraint("chat_id", name=op.f(f"uq_{LOOKS}_chat_id")),
        sa.UniqueConstraint("run_id", name=op.f(f"uq_{LOOKS}_run_id")),
    )


def upgrade() -> None:
    _create_repairs()
    _create_tasks()
    _create_looks()
    run_sql_script("".join(protect_user_rows(each) for each in (REPAIRS, TASKS, LOOKS)))
    op.add_column(SETTINGS, sa.Column("looks_back", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    op.drop_column(SETTINGS, "looks_back")
    for table in (LOOKS, TASKS, REPAIRS):
        op.drop_table(table)
