"""
Models with their prices, the ones chosen, what each call cost and your limits; the soul file with its revisions

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-25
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

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = "'chat', 'planning', 'drafting', 'research', 'vision', 'classifier', 'summaries'"
ROUTINE = r"routine ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$' AND length(routine) <= 100"
PRICE, DOLLARS = sa.Numeric(20, 12), sa.Numeric(16, 8)
RECORDED = ("model_choices", "allowances", "agreement_docs", "agreement_revisions")
TABLES = ("model_prices", "cost_entries", *RECORDED)


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), nullable=False)


def _keys(table: str) -> tuple[sa.Constraint, ...]:
    return user_fk(table), sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}"))


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _prices() -> None:
    table = "model_prices"
    op.create_table(
        table,
        _id(),
        user_id_column(),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("read_price", PRICE, nullable=False),
        sa.Column("written_price", PRICE, nullable=False),
        sa.Column("call_price", PRICE, nullable=False),
        sa.Column("context_tokens", sa.Integer(), nullable=False),
        sa.Column("max_written_tokens", sa.Integer(), nullable=False),
        sa.Column("tools", sa.Boolean(), nullable=False),
        sa.Column("sees", sa.Boolean(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        _check(table, "names", "length(model) BETWEEN 1 AND 200 AND length(name) BETWEEN 1 AND 200"),
        _check(table, "prices", "read_price >= 0 AND written_price >= 0 AND call_price >= 0"),
        _check(table, "tokens", "context_tokens > 0 AND max_written_tokens > 0"),
        sa.UniqueConstraint("user_id", "model", name=op.f("uq_model_prices_user_id_model")),
        *_keys(table),
    )


def _choices() -> None:
    table = "model_choices"
    op.create_table(
        table,
        _id(),
        user_id_column(),
        sa.Column("slot", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        _check(table, "slot", f"slot IN ('main', 'cheap', {ROLES})"),
        _check(table, "model", "length(model) BETWEEN 1 AND 200"),
        sa.UniqueConstraint("user_id", "slot", name=op.f("uq_model_choices_user_id_slot")),
        *_keys(table),
    )


def _entries() -> None:
    table = "cost_entries"
    op.create_table(
        table,
        _id(),
        user_id_column(),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("routine", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("typed", sa.Boolean(), nullable=False),
        sa.Column("reserved", DOLLARS, nullable=False),
        sa.Column("cost", DOLLARS, nullable=True),
        sa.Column("read_tokens", sa.Integer(), nullable=True),
        sa.Column("written_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        _check(table, "role", f"role IN ({ROLES})"),
        _check(table, "amounts", "reserved >= 0 AND cost >= 0"),
        _check(table, "settled", "(cost IS NULL) = (settled_at IS NULL)"),
        _check(table, "tokens", "read_tokens >= 0 AND written_tokens >= 0"),
        *_keys(table),
    )
    op.create_index("ix_cost_entries_user_id_created_at", table, ["user_id", "created_at"])
    op.create_index("ix_cost_entries_run_id", table, ["run_id"], postgresql_where=sa.text("run_id IS NOT NULL"))


def _allowances() -> None:
    table = "allowances"
    op.create_table(
        table,
        _id(),
        user_id_column(),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("routine", sa.Text(), nullable=True),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        _check(table, "target", "num_nonnulls(space_id, project_id, routine) <= 1"),
        _check(table, "amount", "amount >= 0 AND amount <= 100000"),
        _check(table, "routine", ROUTINE),
        sa.UniqueConstraint(
            "user_id",
            "space_id",
            "project_id",
            "routine",
            name=op.f("uq_allowances_user_id_space_id_project_id_routine"),
            postgresql_nulls_not_distinct=True,
        ),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f("fk_allowances_space_id_spaces")),
        item_fk(table, "project_id"),
        *_keys(table),
    )


def _agreement() -> None:
    op.create_table(
        "agreement_docs",
        _id(),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("revision_id", sa.Uuid(), nullable=False),
        _check("agreement_docs", "kind", "kind IN ('soul')"),
        _check("agreement_docs", "body", "length(body) <= 2000"),
        sa.UniqueConstraint("user_id", "kind", name=op.f("uq_agreement_docs_user_id_kind")),
        *_keys("agreement_docs"),
    )
    op.create_table(
        "agreement_revisions",
        _id(),
        user_id_column(),
        sa.Column("doc_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        created_at_column(),
        _check("agreement_revisions", "body", "length(body) <= 2000"),
        sa.ForeignKeyConstraint(
            ["doc_id"], ["agreement_docs.id"], name=op.f("fk_agreement_revisions_doc_id_agreement_docs")
        ),
        *_keys("agreement_revisions"),
    )
    op.create_index(op.f("ix_agreement_revisions_doc_id"), "agreement_revisions", ["doc_id"])


def upgrade() -> None:
    _prices()
    _choices()
    _entries()
    _allowances()
    _agreement()
    run_sql_script("".join(protect_user_rows(table) for table in TABLES))
    run_sql_script("".join(record_changes(table) for table in RECORDED))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
