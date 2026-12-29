"""
Skills: what is in use, their checked examples, the runs that read them, and a release's changes that wait

Revision ID: 0098
Revises: 0097
Create Date: 2026-12-29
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

revision: str = "0098"
down_revision: str | None = "0097"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SKILLS, CHECKS, USES, DRAFTS = "skills", "skill_checks", "skill_uses", "library_drafts"
_DIGEST = "~ '^[0-9a-f]{64}$'"
_NAME = "~ '^[a-z0-9][a-z0-9-]{0,63}$'"
SKILL_CHECKS = {
    "name": f"name {_NAME}",
    "somewhere": "num_nonnulls(text, problem, shipped_text) > 0",
    "in_use": "(text IS NULL) = (description IS NULL) AND (text IS NOT NULL OR example IS NULL)",
    "problem": f"(problem IS NULL) = (seen IS NULL) AND seen {_DIGEST}",
    "shipped": "shipped_text IS NOT NULL OR shipped_example IS NULL",
}


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _texts(*names: str) -> list[sa.Column]:
    return [sa.Column(name, sa.Text(), nullable=True) for name in names]


def _create_skills() -> None:
    op.create_table(
        SKILLS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("name", sa.Text(), nullable=False),
        *_texts("text", "example", "description"),
        sa.Column("scripts", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        *_texts("problem", "seen"),
        sa.Column("pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_texts("shipped_text", "shipped_example"),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        *(_check(SKILLS, name, rule) for name, rule in SKILL_CHECKS.items()),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f(f"fk_{SKILLS}_space_id_spaces")),
        user_fk(SKILLS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{SKILLS}")),
        sa.UniqueConstraint("user_id", "name", name=op.f(f"uq_{SKILLS}_user_id_name")),
    )


def _create_history() -> None:
    op.create_table(
        CHECKS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        created_at_column(),
        _check(CHECKS, "digest", f"digest {_DIGEST}"),
        user_fk(CHECKS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{CHECKS}")),
        sa.UniqueConstraint("user_id", "digest", name=op.f(f"uq_{CHECKS}_user_id_digest")),
    )
    op.create_table(
        USES,
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("skill", sa.Text(), nullable=False),
        user_id_column(),
        *_texts("digest", "seen", "routine", "corrected"),
        sa.Column("retry", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        _check(USES, "skill", f"skill {_NAME}"),
        _check(USES, "digest", f"digest {_DIGEST} AND seen {_DIGEST}"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{USES}_run_id_runs")),
        user_fk(USES),
        sa.PrimaryKeyConstraint("run_id", "skill", name=op.f(f"pk_{USES}")),
    )
    op.create_index("ix_skill_uses_skill", USES, ["user_id", "skill", "created_at"])


def upgrade() -> None:
    _create_skills()
    _create_history()
    run_sql_script("".join(protect_user_rows(each) for each in (SKILLS, CHECKS, USES)) + record_changes(SKILLS))
    op.add_column(DRAFTS, sa.Column("release", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column(DRAFTS, "release")
    for table in (USES, CHECKS, SKILLS):
        op.drop_table(table)
