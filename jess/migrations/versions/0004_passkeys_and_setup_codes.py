"""
Passkeys, setup codes and passkey challenges; each sign-in session belongs to the passkey that opened it

A passkey keeps only its public half. Removing one removes its sessions with it, and the last one can't be removed
(`jess_keep_one_passkey`). The setup code is one row, its hash only, which the app account reaches only through two
functions; challenges are used once.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20
"""

from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import APP_ROLE, protect_user_rows

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTIONS = Path(__file__).parents[1] / "sql" / "0004_functions.sql"


def _run_sql_script(sql: str) -> None:
    """Run SQL with several statements as is, on the driver: no bind parameters, no `%` formatting."""
    op.get_bind().connection.driver_connection.execute(sql.encode())  # pyright: ignore[reportOptionalMemberAccess]


def _created_at(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)


def _create_passkeys() -> None:
    op.create_table(
        "passkeys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("credential_id", sa.LargeBinary(), nullable=False),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False),
        sa.Column("transports", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("aaguid", sa.Uuid(), nullable=False),
        sa.Column("multi_device", sa.Boolean(), nullable=False),
        sa.Column("backed_up", sa.Boolean(), nullable=False),
        _created_at(),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("length(credential_id) BETWEEN 16 AND 1023", name=op.f("ck_passkeys_credential_id")),
        sa.CheckConstraint("sign_count >= 0", name=op.f("ck_passkeys_sign_count")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_passkeys_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_passkeys")),
        sa.UniqueConstraint("credential_id", name=op.f("uq_passkeys_credential_id")),
    )
    op.add_column("sessions", sa.Column("passkey_id", sa.Uuid(), nullable=False))
    op.add_column("sessions", sa.Column("user_agent", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_sessions_passkey_id_passkeys"), "sessions", "passkeys", ["passkey_id"], ["id"], ondelete="CASCADE"
    )
    op.create_check_constraint(op.f("ck_sessions_user_agent"), "sessions", "length(user_agent) <= 500")
    op.create_index("ix_sessions_passkey_id", "sessions", ["passkey_id"])


def _create_system_tables() -> None:
    op.create_table(
        "setup_codes",
        sa.Column("id", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("wrong_tries", sa.Integer(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("id", name=op.f("ck_setup_codes_single_row")),
        sa.CheckConstraint("wrong_tries >= 0", name=op.f("ck_setup_codes_wrong_tries")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_setup_codes")),
    )
    op.create_table(
        "passkey_challenges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("challenge", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("purpose IN ('sign_in', 'setup', 'add')", name=op.f("ck_passkey_challenges_purpose")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_passkey_challenges")),
    )
    op.create_index("ix_passkey_challenges_expires_at", "passkey_challenges", ["expires_at"])


def upgrade() -> None:
    _create_passkeys()
    _create_system_tables()
    _run_sql_script(FUNCTIONS.read_text(encoding="utf-8"))
    _run_sql_script(
        protect_user_rows("passkeys")
        # The setup code only through its two functions; a challenge is added, then taken once
        + f"REVOKE ALL ON setup_codes FROM {APP_ROLE};"
        + f"REVOKE UPDATE ON passkey_challenges FROM {APP_ROLE};"
    )


def downgrade() -> None:
    # The functions first: jess_passkey_user's body depends on passkeys
    _run_sql_script("""
        DROP FUNCTION jess_passkey_user(bytea);
        DROP FUNCTION jess_redeem_setup_code(bytea, integer);
        DROP FUNCTION jess_new_setup_code(bytea, interval);
    """)
    op.drop_index("ix_sessions_passkey_id", table_name="sessions")
    op.drop_constraint(op.f("ck_sessions_user_agent"), "sessions", type_="check")
    op.drop_constraint(op.f("fk_sessions_passkey_id_passkeys"), "sessions", type_="foreignkey")
    op.drop_column("sessions", "user_agent")
    op.drop_column("sessions", "passkey_id")
    for table in ("passkey_challenges", "setup_codes", "passkeys"):
        op.drop_table(table)
    # Its trigger went with passkeys
    _run_sql_script("DROP FUNCTION jess_keep_one_passkey();")
