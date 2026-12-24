"""
The secret inventory: what each secret of the vault is, never its value, and each use of one in a run

Both follow what the `secrets` container says happened, so no undo touches them and the command layer doesn't record
them: each change, and each use in a run, has its entry in Activity. `secret_uses` is history: the app account only adds and reads.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import APP_ROLE, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "('oauth_token', 'api_key', 'website_login', 'card', 'bot_token', 'bucket_key')"


def upgrade() -> None:
    op.create_table(
        "secrets",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("connection", sa.Text(), nullable=False),
        sa.Column("standalone", sa.Boolean(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("allowed_hosts", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("get_again", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"kind IN {KINDS}", name=op.f("ck_secrets_kind")),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 80 AND length(purpose) <= 200 AND length(get_again) <= 500",
            name=op.f("ck_secrets_text"),
        ),
        user_fk("secrets"),
        sa.ForeignKeyConstraint(
            ["space_id"], ["spaces.id"], name=op.f("fk_secrets_space_id_spaces"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_secrets")),
    )
    op.create_table(
        "secret_uses",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("secret_id", sa.Uuid(), nullable=False),
        sa.Column("connection", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("host", sa.Text(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        user_fk("secret_uses"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_secret_uses")),
    )
    op.create_index("ix_secret_uses_secret_id_used_at", "secret_uses", ["secret_id", "used_at"])
    run_sql_script(
        protect_user_rows("secrets")
        + protect_user_rows("secret_uses")
        + f"REVOKE UPDATE, DELETE ON secret_uses FROM {APP_ROLE};"
    )


def downgrade() -> None:
    op.drop_table("secret_uses")
    op.drop_table("secrets")
