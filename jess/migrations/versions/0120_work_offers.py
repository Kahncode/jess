"""
Work Jess offers: its kinds, what it looked at, each offer with your answer, and the offer some work came from

Revision ID: 0120
Revises: 0119
Create Date: 2026-12-31
"""

from collections.abc import Mapping, Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0120"
down_revision: str | None = "0119"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS, OFFERS, LOOKS, WORK, THINGS = "work_kinds", "work_offers", "work_looks", "item_work", "capture_things"
KIND_CHECKS = {
    "name": "name = btrim(name) AND length(name) BETWEEN 1 AND 60",
    "belongs": "length(belongs) BETWEEN 1 AND 200",
}
OFFER_CHECKS = {
    "about": "item_id IS NOT NULL OR thing_id IS NOT NULL",
    "words": "length(does) BETWEEN 1 AND 100 AND length(asks_before) BETWEEN 1 AND 150",
    "state": "state IN ('waiting', 'open', 'accepted', 'refused', 'began', 'withdrawn')",
    "answered": "(state IN ('accepted', 'refused')) = (answered_at IS NOT NULL)",
    "corrected": "corrected_at IS NULL OR state IN ('accepted', 'began')",
}
LOOK_CHECKS = {"about": "(item_id IS NULL) <> (thing_id IS NULL)", "tries": "tries >= 0"}
OUTCOMES = "'added', 'matched', 'asked', 'proposed', 'skipped', 'nothing', 'unsorted', 'remembered'"
WITHOUT_ITEM = "'proposed', 'skipped', 'nothing', 'remembered'"


def _id(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Uuid(), nullable=nullable)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _fk(table: str, column: str, of: str, ondelete: str | None = None) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{of}.id"], name=op.f(f"fk_{table}_{column}_{of}"), ondelete=ondelete)


def _table(name: str, *parts: sa.schema.SchemaItem, checks: Mapping[str, str]) -> None:
    op.create_table(
        name,
        _id("id", nullable=False),
        user_id_column(),
        *parts,
        *(sa.CheckConstraint(check, name=op.f(f"ck_{name}_{rule}")) for rule, check in checks.items()),
        user_fk(name),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
    )


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _kinds() -> None:
    _table(
        KINDS,
        _id("space_id", nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("belongs", sa.Text(), nullable=True),
        sa.Column("outside", sa.Boolean(), nullable=False),
        created_at_column(),
        _fk(KINDS, "space_id", "spaces"),
        checks=KIND_CHECKS,
    )
    op.create_index(f"uq_{KINDS}_space_id_lower_name", KINDS, ["space_id", sa.text("lower(name)")], unique=True)


def _offers() -> None:
    _table(
        OFFERS,
        _id("item_id"),
        _id("thing_id"),
        _id("kind_id"),
        _id("run_id"),
        sa.Column("does", sa.Text(), nullable=False),
        sa.Column("asks_before", sa.Text(), nullable=True),
        sa.Column("words", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        _time("answered_at"),
        _time("corrected_at"),
        created_at_column(),
        _fk(OFFERS, "item_id", "items", "CASCADE"),
        _fk(OFFERS, "thing_id", THINGS, "CASCADE"),
        _fk(OFFERS, "kind_id", KINDS),
        _fk(OFFERS, "run_id", "runs"),
        checks=OFFER_CHECKS,
    )
    for column in ("item_id", "thing_id", "kind_id"):
        op.create_index(f"ix_{OFFERS}_{column}", OFFERS, [column])


def _looks() -> None:
    _table(
        LOOKS,
        _id("item_id"),
        _id("thing_id"),
        sa.Column("words", sa.Text(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        _id("run_id"),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _time("again_at"),
        _fk(LOOKS, "item_id", "items", "CASCADE"),
        _fk(LOOKS, "thing_id", THINGS, "CASCADE"),
        _fk(LOOKS, "run_id", "runs"),
        sa.UniqueConstraint("item_id", name=op.f(f"uq_{LOOKS}_item_id")),
        sa.UniqueConstraint("thing_id", name=op.f(f"uq_{LOOKS}_thing_id")),
        checks=LOOK_CHECKS,
    )


def upgrade() -> None:
    _kinds()
    _offers()
    _looks()
    run_sql_script("".join(protect_user_rows(each) for each in (KINDS, OFFERS, LOOKS)))
    run_sql_script(record_changes(KINDS) + record_changes(OFFERS))
    op.add_column(WORK, _id("offer_id"))
    _replace_check(THINGS, "outcome", f"outcome IN ({OUTCOMES}, 'offered')")
    _replace_check(THINGS, "item", f"(outcome IN ({WITHOUT_ITEM}, 'offered')) = (item_id IS NULL)")


def downgrade() -> None:
    # The table's trigger refuses a write outside a command
    op.execute(f"ALTER TABLE {THINGS} DISABLE TRIGGER USER")
    op.execute(f"UPDATE {THINGS} SET outcome = 'nothing' WHERE outcome = 'offered'")
    op.execute(f"ALTER TABLE {THINGS} ENABLE TRIGGER USER")
    _replace_check(THINGS, "outcome", f"outcome IN ({OUTCOMES})")
    _replace_check(THINGS, "item", f"(outcome IN ({WITHOUT_ITEM})) = (item_id IS NULL)")
    op.drop_column(WORK, "offer_id")
    for table in (LOOKS, OFFERS, KINDS):
        op.drop_table(table)
