"""
The files of projects in Drive: their folders, and who made each version

Revision ID: 0141
Revises: 0140
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0141"
down_revision: str | None = "0140"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOLDERS, VERSIONS = "drive_folders", "drive_versions"
CHECKS = {
    FOLDERS: {
        "named": "length(account_id) BETWEEN 1 AND 255 AND length(folder_id) BETWEEN 1 AND 200",
    },
    VERSIONS: {
        "named": "length(file_id) BETWEEN 1 AND 200 AND length(version) BETWEEN 1 AND 200",
        "made_by": "made_by IN ('you', 'jess')",
    },
}


def _checks(table: str) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{key}")) for key, check in CHECKS[table].items()]


def _places(check: str) -> None:
    for table in ("project_files", "file_places"):
        op.drop_constraint(op.f(f"ck_{table}_place"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_place"), table, check)


def upgrade() -> None:
    op.create_table(
        FOLDERS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("folder_id", sa.Text(), nullable=False),
        sa.Column("yours", sa.Boolean(), nullable=False),
        created_at_column(),
        *_checks(FOLDERS),
        user_fk(FOLDERS),
        item_fk(FOLDERS, "project_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_drive_folders")),
        sa.UniqueConstraint("project_id", name=op.f("uq_drive_folders_project_id")),
    )
    op.create_table(
        VERSIONS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("file_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("md5", sa.Text(), nullable=False),
        sa.Column("made_by", sa.Text(), nullable=False),
        sa.Column("untrusted", sa.Boolean(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        created_at_column(),
        *_checks(VERSIONS),
        user_fk(VERSIONS),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_drive_versions")),
        sa.UniqueConstraint("user_id", "file_id", "version", name=op.f("uq_drive_versions_user_id_file_id_version")),
    )
    for table in (FOLDERS, VERSIONS):
        run_sql_script(protect_user_rows(table))
    _places("place IN ('jess', 'drive')")


def downgrade() -> None:
    # Their files stay in Drive: what the older version keeps in Jess alone is all it can show
    for table in ("project_files", "file_places"):
        op.execute(sa.text(f"DELETE FROM {table} WHERE place = 'drive'"))
    _places("place IN ('jess')")
    for table in (VERSIONS, FOLDERS):
        op.drop_table(table)
