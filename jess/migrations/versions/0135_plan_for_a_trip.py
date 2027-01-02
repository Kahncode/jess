"""
Planning for a trip: a limit for the days you travel, a bike there, and the tasks that wait until you are home

Revision ID: 0135
Revises: 0134
Create Date: 2027-01-02
"""

from collections.abc import Mapping, Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script, user_fk, user_id_column

revision: str = "0135"
down_revision: str | None = "0134"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ITEMS, ASKS = "trip_items", "trip_asks"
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
KIND = "limit_travel_day"
SINGLE = ("hours", "gap", "limit_week", "longest_task", "longest_without_break", "break_per_hour")
ONE_OF_EACH = "uq_rules_single"


def _parameters(kinds: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]]) -> str:
    whens = []
    for kind, (needed, allowed) in kinds.items():
        parts = [f"{name} IS NOT NULL" for name in needed]
        parts += [f"{name} IS NULL" for name in COLUMNS if name not in {*needed, *allowed}]
        parts += ["num_nonnulls(minutes, tasks) = 1"] if kind == "limit_day" else []
        whens.append(f"WHEN '{kind}' THEN {' AND '.join(parts)}")
    return f"CASE kind {' '.join(whens)} ELSE false END"


def _rule_kinds(kinds: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]], single: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_rules_parameters"), "rules", type_="check")
    op.create_check_constraint(op.f("ck_rules_parameters"), "rules", _parameters(kinds))
    op.drop_index(ONE_OF_EACH, "rules")
    op.create_index(
        ONE_OF_EACH,
        "rules",
        ["user_id", "kind", "space_id", "item_id", "mode"],
        unique=True,
        postgresql_where=sa.text(f"kind IN {single}"),
        postgresql_nulls_not_distinct=True,
    )


def _goes_with(table: str, column: str, of: str) -> sa.ForeignKeyConstraint:
    name = op.f(f"fk_{table}_{column}_{of}")
    return sa.ForeignKeyConstraint([column], [f"{of}.id"], name=name, ondelete="CASCADE")


def upgrade() -> None:
    _rule_kinds(KINDS | {KIND: (("minutes",), ())}, (*SINGLE, KIND))
    op.add_column("trips", sa.Column("bike", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table(
        ITEMS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("place_id", sa.Uuid(), nullable=True),
        sa.Column("waits", sa.Boolean(), nullable=False),
        sa.Column("yours", sa.Boolean(), server_default=sa.false(), nullable=False),
        user_fk(ITEMS),
        _goes_with(ITEMS, "trip_id", "trips"),
        _goes_with(ITEMS, "item_id", "items"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{ITEMS}")),
        sa.UniqueConstraint("trip_id", "item_id", name=op.f(f"uq_{ITEMS}_trip_id_item_id")),
    )
    op.create_index(op.f(f"ix_{ITEMS}_item_id"), ITEMS, ["item_id"])
    op.create_table(
        ASKS,
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("tries", sa.Integer(), server_default="1", nullable=False),
        user_fk(ASKS),
        _goes_with(ASKS, "trip_id", "trips"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{ASKS}_run_id_runs")),
        sa.PrimaryKeyConstraint("trip_id", name=op.f(f"pk_{ASKS}")),
    )
    run_sql_script(protect_user_rows(ITEMS) + record_changes(ITEMS) + protect_user_rows(ASKS))


def downgrade() -> None:
    op.drop_table(ASKS)
    op.drop_table(ITEMS)
    op.drop_column("trips", "bike")
    op.execute("ALTER TABLE rules DISABLE TRIGGER USER")
    op.execute(f"DELETE FROM rules WHERE kind = '{KIND}'")
    op.execute("ALTER TABLE rules ENABLE TRIGGER USER")
    _rule_kinds(KINDS, SINGLE)
