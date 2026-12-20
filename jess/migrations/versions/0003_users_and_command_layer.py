"""
The user, spaces and settings, sign-in sessions, idempotency keys, and the command layer's change sets

Every table with a `user_id` is under row-level security: the app account reads and writes only the rows of the user
its transaction is set to (`jess_user_id()`), none while it is set to none. Spaces, settings and shortcuts are written
through the command layer only: its trigger refuses a write outside a command and records each value before and after.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20
"""

from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import APP_ROLE, protect_user_rows, record_changes

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTIONS = Path(__file__).parents[1] / "sql" / "0003_functions.sql"
USER_TABLES = ("spaces", "settings", "shortcuts", "sessions", "idempotency_keys", "change_sets", "changes")
RECORDED = {"spaces": "id", "settings": "user_id", "shortcuts": "id"}


def _run_sql_script(sql: str) -> None:
    """Run SQL with several statements as is, on the driver: no bind parameters, no `%` formatting."""
    op.get_bind().connection.driver_connection.execute(sql.encode())  # pyright: ignore[reportOptionalMemberAccess]


def _user_id() -> sa.Column:
    return sa.Column("user_id", sa.Uuid(), nullable=False)


def _user_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f(f"fk_{table}_user_id_users"))


def _created_at(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)


def _create_user_tables() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("only_one", sa.Boolean(), server_default=sa.true(), nullable=False),
        _created_at(),
        sa.CheckConstraint("only_one", name=op.f("ck_users_only_one")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("only_one", name=op.f("uq_users_only_one")),
    )
    op.create_table(
        "spaces",
        sa.Column("id", sa.Uuid(), nullable=False),
        _user_id(),
        sa.Column("name", sa.Text(), nullable=False),
        _created_at(),
        sa.CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 60", name=op.f("ck_spaces_name")),
        _user_fk("spaces"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spaces")),
    )
    op.create_index("uq_spaces_user_id_lower_name", "spaces", ["user_id", sa.text("lower(name)")], unique=True)


def _create_settings_tables() -> None:
    op.create_table(
        "settings",
        _user_id(),
        sa.Column("home_place", sa.Text(), nullable=True),
        sa.Column("home_time_zone", sa.Text(), nullable=True),
        sa.Column("locale", sa.Text(), nullable=True),
        sa.Column("region_override", sa.Text(), nullable=True),
        sa.Column("theme_enabled", sa.Boolean(), nullable=False),
        sa.Column("update_mode", sa.Text(), nullable=False),
        sa.CheckConstraint("length(home_place) BETWEEN 1 AND 500", name=op.f("ck_settings_home_place")),
        sa.CheckConstraint("length(home_time_zone) BETWEEN 1 AND 64", name=op.f("ck_settings_home_time_zone")),
        sa.CheckConstraint("length(locale) BETWEEN 2 AND 35", name=op.f("ck_settings_locale")),
        sa.CheckConstraint("region_override ~ '^[A-Z]{2}$'", name=op.f("ck_settings_region_override")),
        sa.CheckConstraint("update_mode IN ('auto', 'ask')", name=op.f("ck_settings_update_mode")),
        _user_fk("settings"),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_settings")),
    )
    op.create_table(
        "shortcuts",
        sa.Column("id", sa.Uuid(), nullable=False),
        _user_id(),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.CheckConstraint("action ~ '^[a-z][a-z0-9_.-]{0,63}$'", name=op.f("ck_shortcuts_action")),
        sa.CheckConstraint("length(key) BETWEEN 1 AND 32", name=op.f("ck_shortcuts_key")),
        _user_fk("shortcuts"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shortcuts")),
        sa.UniqueConstraint("user_id", "action", name=op.f("uq_shortcuts_user_id_action")),
        sa.UniqueConstraint("user_id", "key", name=op.f("uq_shortcuts_user_id_key")),
    )


def _create_access_tables() -> None:
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        _user_id(),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        _created_at(),
        _created_at("last_used_at"),
        _user_fk("sessions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
    )
    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        _user_id(),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.LargeBinary(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=True),
        sa.Column("body", sa.LargeBinary(), nullable=False),
        _created_at(),
        sa.CheckConstraint("length(key) BETWEEN 1 AND 255", name=op.f("ck_idempotency_keys_key")),
        _user_fk("idempotency_keys"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotency_keys")),
        sa.UniqueConstraint("user_id", "key", name=op.f("uq_idempotency_keys_user_id_key")),
    )
    op.create_index("ix_idempotency_keys_created_at", "idempotency_keys", ["created_at"])


def _create_history_tables() -> None:
    op.create_table(
        "change_sets",
        sa.Column("id", sa.Uuid(), nullable=False),
        _user_id(),
        _created_at(),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("command", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("undoes", sa.Uuid(), nullable=True),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.CheckConstraint("actor IN ('you', 'jess', 'system')", name=op.f("ck_change_sets_actor")),
        sa.CheckConstraint("length(summary) BETWEEN 1 AND 500", name=op.f("ck_change_sets_summary")),
        sa.ForeignKeyConstraint(["undoes"], ["change_sets.id"], name=op.f("fk_change_sets_undoes_change_sets")),
        _user_fk("change_sets"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_sets")),
        sa.UniqueConstraint("undoes", name=op.f("uq_change_sets_undoes")),
    )
    op.create_index("ix_change_sets_user_id_id", "change_sets", ["user_id", "id"])
    op.create_table(
        "changes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        _user_id(),
        sa.Column("table_name", sa.Text(), nullable=False),
        sa.Column("row_id", sa.Uuid(), nullable=False),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint("before IS NOT NULL OR after IS NOT NULL", name=op.f("ck_changes_values")),
        sa.ForeignKeyConstraint(
            ["change_set_id"],
            ["change_sets.id"],
            name=op.f("fk_changes_change_set_id_change_sets"),
            initially="DEFERRED",
            deferrable=True,
        ),
        _user_fk("changes"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_changes")),
        sa.UniqueConstraint(
            "change_set_id", "table_name", "row_id", name=op.f("uq_changes_change_set_id_table_name_row_id")
        ),
    )


def upgrade() -> None:
    _create_user_tables()
    _create_settings_tables()
    _create_access_tables()
    _create_history_tables()
    _run_sql_script(FUNCTIONS.read_text(encoding="utf-8"))
    script = protect_user_rows("users", column="id") + "".join(protect_user_rows(table) for table in USER_TABLES)
    script += "".join(record_changes(table, key) for table, key in RECORDED.items())
    # The user is never changed nor removed, and history is append-only: undo adds a change set. Only the trigger,
    # which runs as the owner, writes changes
    script += f"REVOKE UPDATE, DELETE ON users, change_sets FROM {APP_ROLE};"
    script += f"REVOKE INSERT, UPDATE, DELETE ON changes FROM {APP_ROLE};"
    _run_sql_script(script)


def downgrade() -> None:
    for table in ("changes", "change_sets", "idempotency_keys", "sessions", "shortcuts", "settings", "spaces", "users"):
        op.drop_table(table)
    _run_sql_script("""
        DROP FUNCTION jess_signed_in_user(bytea, interval);
        DROP FUNCTION jess_record_change();
        DROP FUNCTION jess_user_id();
    """)
