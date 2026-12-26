"""
Learning: your answers to what Jess proposed, and the areas that none of your labels covers

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-26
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

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ANSWER_CHECKS = {
    "source": "source IN ('pasted', 'picture', 'shared')",
    "kind": "kind IN ('task', 'project', 'waiting', 'someday', 'note')",
    "answer": "answer IN ('accepted', 'changed', 'refused')",
}
AREA_CHECKS = {"name": "name = btrim(name) AND length(name) BETWEEN 1 AND 40"}


def _table(name: str, *parts: sa.schema.SchemaItem, one_per: str, checks: Mapping[str, str]) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *parts,
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{name}_{rule}")) for rule, check in checks.items()),
        user_fk(name),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
        sa.UniqueConstraint(one_per, name=op.f(f"uq_{name}_{one_per}")),
    )
    run_sql_script(protect_user_rows(name) + record_changes(name))


def upgrade() -> None:
    answers = "proposal_answers"
    _table(
        answers,
        sa.Column("thing_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        *(sa.Column(name, sa.Text(), nullable=False) for name in ("source", "kind", "answer")),
        sa.ForeignKeyConstraint(
            ["thing_id"], ["capture_things.id"], name=op.f(f"fk_{answers}_thing_id_capture_things"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f(f"fk_{answers}_space_id_spaces")),
        one_per="thing_id",
        checks=ANSWER_CHECKS,
    )
    op.create_index("ix_proposal_answers_space_id_source_kind", answers, ["space_id", "source", "kind"])
    _table(
        "item_areas",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f("fk_item_areas_item_id_items")),
        one_per="item_id",
        checks=AREA_CHECKS,
    )


def downgrade() -> None:
    op.drop_table("item_areas")
    op.drop_table("proposal_answers")
