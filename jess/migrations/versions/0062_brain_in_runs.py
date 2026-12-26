"""
What a run learned: the message or the run each fact comes from, and the brain's pages among what a run read

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script, user_fk, user_id_column

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE, SOURCES = "fact_sources", "run_sources"
KEY = ["run_id", "item_id", "calendar_id", "event_id"]
KIND = (
    "(kind = 'item') = (item_id IS NOT NULL) AND (kind = 'event') = (event_id IS NOT NULL)"
    " AND (kind = 'event') = (calendar_id IS NOT NULL) AND "
)


def _replace_rules(kind: str, key: list[str], old_key: list[str]) -> None:
    op.drop_constraint(op.f(f"ck_{SOURCES}_kind"), SOURCES, type_="check")
    op.create_check_constraint(op.f(f"ck_{SOURCES}_kind"), SOURCES, KIND + kind)
    op.drop_constraint(op.f(f"uq_{SOURCES}_{'_'.join(old_key)}"), SOURCES, type_="unique")
    name = op.f(f"uq_{SOURCES}_{'_'.join(key)}")
    op.create_unique_constraint(name, SOURCES, key, postgresql_nulls_not_distinct=True)


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint("length(path) BETWEEN 1 AND 500", name=op.f(f"ck_{TABLE}_path")),
        sa.CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name=op.f(f"ck_{TABLE}_digest")),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{TABLE}_run_id_runs")),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("user_id", "path", "digest", name=op.f(f"uq_{TABLE}_user_id_path_digest")),
    )
    run_sql_script(protect_user_rows(TABLE) + record_changes(TABLE))
    op.add_column(SOURCES, sa.Column("page", sa.Text(), nullable=True))
    for column in ("projects", "people"):
        texts = postgresql.ARRAY(sa.Text())
        op.add_column(SOURCES, sa.Column(column, texts, server_default="{}", nullable=False))
    _replace_rules("(kind = 'page') = (page IS NOT NULL) AND kind IN ('item', 'event', 'page')", [*KEY, "page"], KEY)


def downgrade() -> None:
    op.execute(f"DELETE FROM {SOURCES} WHERE kind = 'page'")
    _replace_rules("kind IN ('item', 'event')", KEY, [*KEY, "page"])
    for column in ("people", "projects", "page"):
        op.drop_column(SOURCES, column)
    op.drop_table(TABLE)
