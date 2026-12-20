"""
Updates that ask first: the versions the updater offered, the results it reported, and the instance's user for it

`update_offers` is written by commands, so undoing a yes clears it. `update_results` is history, written once per
result and never changed: the app account only adds and reads rows. `jess_instance_user()` gives the admin API, which
no sign-in session opens, the one user it acts for.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

VERSION = r"^\d+\.\d+\.\d+$"
ANY_VERSION = "^[0-9A-Za-z.+-]{1,64}$"
IMAGE = r"^[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}$"

FUNCTIONS = f"""
    -- The instance's one user, or null before it exists. Only the admin API calls it, behind the updater's token
    CREATE FUNCTION jess_instance_user() RETURNS uuid
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
    RETURN (SELECT id FROM users);
    REVOKE ALL ON FUNCTION jess_instance_user() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION jess_instance_user() TO {APP_ROLE};

    REVOKE UPDATE, DELETE ON update_results FROM {APP_ROLE};
"""


def upgrade() -> None:
    op.create_table(
        "update_offers",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("image", sa.Text(), nullable=False),
        sa.Column("running_version", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        created_at_column(),
        sa.CheckConstraint(
            f"version ~ '{VERSION}' AND running_version ~ '{ANY_VERSION}'", name=op.f("ck_update_offers_versions")
        ),
        sa.CheckConstraint(f"image ~ '{IMAGE}'", name=op.f("ck_update_offers_image")),
        sa.CheckConstraint("length(notes) <= 20000", name=op.f("ck_update_offers_notes")),
        sa.CheckConstraint("answer IN ('install', 'skip')", name=op.f("ck_update_offers_answer")),
        user_fk("update_offers"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_update_offers")),
        sa.UniqueConstraint("user_id", "version", "image", name=op.f("uq_update_offers_user_id_version_image")),
    )
    op.create_table(
        "update_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("from_version", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("happened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        created_at_column(),
        sa.CheckConstraint(
            "outcome IN ('updated', 'rolled_back', 'rollback_failed', 'stopped', 'failed')",
            name=op.f("ck_update_results_outcome"),
        ),
        sa.CheckConstraint(
            f"version ~ '{VERSION}' AND from_version ~ '{ANY_VERSION}'", name=op.f("ck_update_results_versions")
        ),
        sa.CheckConstraint("length(notes) <= 20000 AND length(reason) <= 2000", name=op.f("ck_update_results_text")),
        user_fk("update_results"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_update_results")),
    )
    op.create_index("ix_update_results_user_id_happened_at", "update_results", ["user_id", "happened_at"])
    run_sql_script(
        protect_user_rows("update_offers")
        + record_changes("update_offers")
        + protect_user_rows("update_results")
        + FUNCTIONS
    )


def downgrade() -> None:
    run_sql_script("DROP FUNCTION jess_instance_user();")
    op.drop_table("update_results")
    op.drop_table("update_offers")
