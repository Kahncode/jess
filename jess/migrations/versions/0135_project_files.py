"""
The files of projects, and where each project or space keeps them

Revision ID: 0135
Revises: 0134
Create Date: 2027-01-02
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

revision: str = "0135"
down_revision: str | None = "0134"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILES, PLACES = "project_files", "file_places"
FILE_CHECKS = {
    "place": "place IN ('jess')",
    "named": "length(path) BETWEEN 1 AND 500 AND length(version) BETWEEN 1 AND 200",
    "size_bytes": "size_bytes >= 0",
    "made_by": "made_by IN ('you', 'jess')",
}
PLACE_CHECKS = {"of_one": "(space_id IS NULL) <> (project_id IS NULL)", "place": "place IN ('jess')"}


def _checks(table: str, checks: dict[str, str]) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{key}")) for key, check in checks.items()]


def upgrade() -> None:
    op.create_table(
        FILES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("place", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("made_by", sa.Text(), nullable=False),
        sa.Column("untrusted", sa.Boolean(), nullable=False),
        created_at_column(),
        created_at_column("changed_at"),
        *_checks(FILES, FILE_CHECKS),
        user_fk(FILES),
        item_fk(FILES, "project_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_files")),
        sa.UniqueConstraint("project_id", "place", "path", name=op.f("uq_project_files_project_id_place_path")),
    )
    op.create_table(
        PLACES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("place", sa.Text(), nullable=False),
        created_at_column(),
        *_checks(PLACES, PLACE_CHECKS),
        user_fk(PLACES),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f("fk_file_places_space_id_spaces")),
        item_fk(PLACES, "project_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_file_places")),
        sa.UniqueConstraint("space_id", name=op.f("uq_file_places_space_id")),
        sa.UniqueConstraint("project_id", name=op.f("uq_file_places_project_id")),
    )
    for table in (FILES, PLACES):
        run_sql_script(protect_user_rows(table) + record_changes(table))


def downgrade() -> None:
    for table in (PLACES, FILES):
        op.drop_table(table)
