"""
The models that read aloud, their role, and the voice picked

Revision ID: 0084
Revises: 0083
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0084"
down_revision: str | None = "0083"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "voice_models"
ROLES = "'chat', 'planning', 'drafting', 'research', 'vision', 'classifier', 'summaries', 'speech_to_text', "
ROLES += "'embeddings'"
WITH_READING = f"{ROLES}, 'text_to_speech'"


def _check(name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{TABLE}_{name}"))


def _roles(roles: str) -> None:
    rules = {
        ("model_choices", "slot"): f"slot IN ('main', 'cheap', {roles})",
        ("cost_entries", "role"): f"role IN ({roles})",
    }
    for (table, name), rule in rules.items():
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("character_price", sa.Numeric(20, 12), nullable=False),
        sa.Column("second_price", sa.Numeric(20, 12), nullable=False),
        sa.Column("voices", sa.ARRAY(sa.Text()), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        _check("names", "length(model) BETWEEN 1 AND 200 AND length(name) BETWEEN 1 AND 200"),
        _check("prices", "character_price >= 0 AND second_price >= 0"),
        _check("voices", "cardinality(voices) > 0"),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("user_id", "model", name=op.f(f"uq_{TABLE}_user_id_model")),
    )
    run_sql_script(protect_user_rows(TABLE))
    _roles(WITH_READING)
    op.add_column("model_choices", sa.Column("voice", sa.Text(), nullable=True))
    rule = "(voice IS NOT NULL) = (slot = 'text_to_speech')"
    op.create_check_constraint(op.f("ck_model_choices_voice"), "model_choices", rule)


def downgrade() -> None:
    # Outside a command: its trigger refuses any other write
    op.execute("ALTER TABLE model_choices DISABLE TRIGGER USER")
    op.execute("DELETE FROM model_choices WHERE slot = 'text_to_speech'")
    op.execute("ALTER TABLE model_choices ENABLE TRIGGER USER")
    op.execute("DELETE FROM cost_entries WHERE role = 'text_to_speech'")
    op.drop_constraint(op.f("ck_model_choices_voice"), "model_choices", type_="check")
    op.drop_column("model_choices", "voice")
    _roles(ROLES)
    op.drop_table(TABLE)
