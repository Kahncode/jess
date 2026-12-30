"""
Rules in your own words: what you said, the script that says so, whether it is on, and what it answered

Revision ID: 0099
Revises: 0098
Create Date: 2026-12-29
"""

from collections.abc import Mapping, Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0099"
down_revision: str | None = "0098"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ANSWERS = "rule_answers"
CHECKS = {
    "words": "length(words) BETWEEN 1 AND 200",
    "script": "script ~ '^[a-z][a-z0-9_]{0,59}$'",
    "version": "version ~ '^[0-9a-f]{40}$'",
    "is_on": "is_on OR kind = 'own_words'",
}
COLUMNS = ("minutes", "tasks", "break_minutes", "days", "starts", "ends")
OWN = ("words", "script", "version")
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
}


def _parameters(columns: tuple[str, ...], kinds: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]]) -> str:
    whens = []
    for kind, (needed, allowed) in kinds.items():
        parts = [f"{name} IS NOT NULL" for name in needed]
        parts += [f"{name} IS NULL" for name in columns if name not in {*needed, *allowed}]
        parts += ["num_nonnulls(minutes, tasks) = 1"] if kind == "limit_day" else []
        whens.append(f"WHEN '{kind}' THEN {' AND '.join(parts)}")
    return f"CASE kind {' '.join(whens)} ELSE false END"


def _check_parameters(check: str) -> None:
    op.drop_constraint(op.f("ck_rules_parameters"), "rules", type_="check")
    op.create_check_constraint(op.f("ck_rules_parameters"), "rules", check)


def upgrade() -> None:
    for name in OWN:
        op.add_column("rules", sa.Column(name, sa.Text(), nullable=True))
    op.add_column("rules", sa.Column("is_on", sa.Boolean(), server_default=sa.true(), nullable=False))
    for name, check in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_rules_{name}"), "rules", check)
    _check_parameters(_parameters((*COLUMNS, *OWN), KINDS | {"own_words": (OWN, ())}))
    op.create_table(
        ANSWERS,
        user_id_column(),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("answers", JSONB(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name=op.f(f"ck_{ANSWERS}_digest")),
        sa.CheckConstraint("jsonb_typeof(answers) = 'object'", name=op.f(f"ck_{ANSWERS}_answers")),
        user_fk(ANSWERS),
        sa.PrimaryKeyConstraint("user_id", "digest", name=op.f(f"pk_{ANSWERS}")),
    )
    run_sql_script(protect_user_rows(ANSWERS))


def downgrade() -> None:
    op.drop_table(ANSWERS)
    op.execute("ALTER TABLE rules DISABLE TRIGGER USER")
    op.execute("DELETE FROM rules WHERE kind = 'own_words'")
    op.execute("ALTER TABLE rules ENABLE TRIGGER USER")
    _check_parameters(_parameters(COLUMNS, KINDS))
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_rules_{name}"), "rules", type_="check")
    for name in ("is_on", *OWN):
        op.drop_column("rules", name)
