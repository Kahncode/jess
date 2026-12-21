"""
The onboarding's progress: when you first finished it, and what you did with each step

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

# Whether the instance has its user yet, asked before any is set: a fresh Jess opens the onboarding's first step
FRESH = f"""
    CREATE FUNCTION jess_instance_fresh() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
    RETURN NOT EXISTS (SELECT 1 FROM users);
    REVOKE ALL ON FUNCTION jess_instance_fresh() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION jess_instance_fresh() TO {APP_ROLE};
"""
KEY = r"key ~ '^(feature:)?[a-z][a-z0-9-]{0,39}$'"


def upgrade() -> None:
    op.create_table(
        "onboarding",
        user_id_column(),
        created_at_column("finished_at"),
        user_fk("onboarding"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_onboarding")),
    )
    op.create_table(
        "onboarding_marks",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.CheckConstraint(KEY, name=op.f("ck_onboarding_marks_key")),
        sa.CheckConstraint("state IN ('met', 'skipped')", name=op.f("ck_onboarding_marks_state")),
        user_fk("onboarding_marks"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_onboarding_marks")),
        sa.UniqueConstraint("user_id", "key", name=op.f("uq_onboarding_marks_user_id_key")),
    )
    run_sql_script(
        protect_user_rows("onboarding")
        + record_changes("onboarding", key="user_id")
        + protect_user_rows("onboarding_marks")
        + record_changes("onboarding_marks")
        + FRESH
    )


def downgrade() -> None:
    run_sql_script("DROP FUNCTION jess_instance_fresh();")
    op.drop_table("onboarding_marks")
    op.drop_table("onboarding")
