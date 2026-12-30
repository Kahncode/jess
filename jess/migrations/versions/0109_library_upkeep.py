"""
Keeping scripts and skills in order: how often, what was looked at, what is pinned or locked, and skills made one

Revision ID: 0109
Revises: 0108
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0109"
down_revision: str | None = "0108"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILES, SKILLS, LOOKS, SETTINGS = "library_files", "skills", "library_looks", "settings"
SOMEWHERE = "ck_skills_somewhere"
NAME = "~ '^[a-z0-9][a-z0-9-]{0,63}$'"


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False)


def upgrade() -> None:
    op.add_column(SETTINGS, sa.Column("upkeep", sa.Text(), server_default=sa.text("'weekly'"), nullable=False))
    op.create_check_constraint(op.f("ck_settings_upkeep"), SETTINGS, "upkeep IN ('weekly', 'monthly', 'off')")
    op.add_column(FILES, _flag("pinned"))
    op.add_column(FILES, _flag("locked"))
    op.add_column(SKILLS, _flag("locked"))
    op.add_column(SKILLS, sa.Column("merged_into", sa.Text(), nullable=True))
    op.drop_constraint(op.f(SOMEWHERE), SKILLS)
    op.create_check_constraint(op.f(SOMEWHERE), SKILLS, "num_nonnulls(text, problem, shipped_text, merged_into) > 0")
    op.create_check_constraint(
        op.f("ck_skills_merged"),
        SKILLS,
        f"merged_into IS NULL OR (merged_into {NAME} AND merged_into <> name AND text IS NULL)",
    )
    op.create_table(
        LOOKS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.CheckConstraint("kind IN ('script', 'skill')", name=op.f(f"ck_{LOOKS}_kind")),
        sa.CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name=op.f(f"ck_{LOOKS}_digest")),
        user_fk(LOOKS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{LOOKS}")),
        sa.UniqueConstraint("user_id", "kind", "name", "digest", name=op.f(f"uq_{LOOKS}_user_id_kind_name_digest")),
    )
    run_sql_script(protect_user_rows(LOOKS))


def downgrade() -> None:
    op.drop_table(LOOKS)
    # A skill that became part of another has nowhere to be without the column
    op.execute("ALTER TABLE skills DISABLE TRIGGER USER")
    op.execute("DELETE FROM skills WHERE num_nonnulls(text, problem, shipped_text) = 0")
    op.execute("ALTER TABLE skills ENABLE TRIGGER USER")
    op.drop_constraint(op.f("ck_skills_merged"), SKILLS)
    op.drop_constraint(op.f(SOMEWHERE), SKILLS)
    op.drop_column(SKILLS, "merged_into")
    op.create_check_constraint(op.f(SOMEWHERE), SKILLS, "num_nonnulls(text, problem, shipped_text) > 0")
    op.drop_column(SKILLS, "locked")
    op.drop_column(FILES, "locked")
    op.drop_column(FILES, "pinned")
    op.drop_constraint(op.f("ck_settings_upkeep"), SETTINGS)
    op.drop_column(SETTINGS, "upkeep")
