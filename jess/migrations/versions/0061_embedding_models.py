"""
The models that find pages of the brain by their meaning, and their role

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "embedding_models"
ROLES = "'chat', 'planning', 'drafting', 'research', 'vision', 'classifier', 'summaries', 'speech_to_text'"
WITH_EMBEDDINGS = f"{ROLES}, 'embeddings'"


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
        sa.Column("read_price", sa.Numeric(20, 12), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        _check("names", "length(model) BETWEEN 1 AND 200 AND length(name) BETWEEN 1 AND 200"),
        _check("price", "read_price >= 0"),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("user_id", "model", name=op.f(f"uq_{TABLE}_user_id_model")),
    )
    run_sql_script(protect_user_rows(TABLE))
    _roles(WITH_EMBEDDINGS)


def downgrade() -> None:
    # Outside a command: its trigger refuses any other write
    op.execute("ALTER TABLE model_choices DISABLE TRIGGER USER")
    op.execute("DELETE FROM model_choices WHERE slot = 'embeddings'")
    op.execute("ALTER TABLE model_choices ENABLE TRIGGER USER")
    op.execute("DELETE FROM cost_entries WHERE role = 'embeddings'")
    _roles(ROLES)
    op.drop_table(TABLE)
