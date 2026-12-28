"""
The MCP servers you connect, and their tools as you accepted them

Revision ID: 0091
Revises: 0090
Create Date: 2026-12-28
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

revision: str = "0091"
down_revision: str | None = "0090"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SERVERS, TOOLS, READ = "mcp_servers", "mcp_tools", "run_sources"
SERVER_CHECKS = {
    "name": "length(name) BETWEEN 1 AND 60",
    "address": "address LIKE 'https://%' AND length(address) <= 2048",
    "transport": "transport IN ('http', 'sse')",
    "way": "way IN ('open', 'registration', 'key', 'app')",
    "key": "key_header ~ '^[A-Za-z0-9-]{1,64}$' AND key_prefix ~ '^[A-Za-z ]{0,32}$'",
    "problem": "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'key_refused')",
    "broken_since": "broken_since IS NULL OR problem IS NOT NULL",
}
TOOL_CHECKS = {
    "name": "length(name) BETWEEN 1 AND 200",
    "action": "action ~ '^mcp\\.tool_[0-9a-f]{32}$'",
    "accepted": (
        "(pin IS NULL) = (acts IS NULL) AND (pin IS NULL) = (deletes IS NULL)"
        " AND (pin IS NOT NULL OR (NOT is_on AND offered IS NOT NULL))"
    ),
    "deletes": "acts OR NOT deletes",
}
READ_BEFORE = (
    "(kind = 'item') = (item_id IS NOT NULL) AND (kind = 'event') = (event_id IS NOT NULL)"
    " AND (kind = 'event') = (calendar_id IS NOT NULL)"
    " AND (kind = 'page') = (page IS NOT NULL) AND (kind = 'thread') = (thread_id IS NOT NULL)"
    " AND (kind = 'thread') = (connection_id IS NOT NULL) AND (kind = 'source') = (source_id IS NOT NULL)"
    " AND (segment_id IS NULL OR kind = 'source') AND kind IN ('item', 'event', 'page', 'thread', 'source')"
)
READ_NOW = READ_BEFORE.replace(
    "(kind = 'thread') = (connection_id IS NOT NULL)",
    "(kind IN ('thread', 'server')) = (connection_id IS NOT NULL)",
).replace("'thread', 'source')", "'thread', 'source', 'server')")


def _checks(table: str, checks: dict[str, str]) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}")) for name, rule in checks.items()]


def _what_runs_read(rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{READ}_kind"), READ, type_="check")
    op.create_check_constraint(op.f(f"ck_{READ}_kind"), READ, rule)


def upgrade() -> None:
    op.create_table(
        SERVERS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("transport", sa.Text(), nullable=True),
        sa.Column("way", sa.Text(), nullable=False),
        sa.Column("key_header", sa.Text(), nullable=False),
        sa.Column("key_prefix", sa.Text(), nullable=False),
        sa.Column("only_you_write", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("broken_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("listed_at", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        *_checks(SERVERS, SERVER_CHECKS),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f(f"fk_{SERVERS}_space_id_spaces")),
        user_fk(SERVERS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{SERVERS}")),
    )
    op.create_index(op.f(f"ix_{SERVERS}_space_id"), SERVERS, ["space_id"])
    op.create_table(
        TOOLS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("server_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("pin", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("acts", sa.Boolean(), nullable=True),
        sa.Column("deletes", sa.Boolean(), nullable=True),
        sa.Column("offered", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("is_on", sa.Boolean(), nullable=False),
        sa.Column("gone", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        *_checks(TOOLS, TOOL_CHECKS),
        sa.ForeignKeyConstraint(["server_id"], [f"{SERVERS}.id"], name=op.f(f"fk_{TOOLS}_server_id_{SERVERS}")),
        user_fk(TOOLS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TOOLS}")),
        sa.UniqueConstraint("server_id", "name", name=op.f(f"uq_{TOOLS}_server_id_name")),
    )
    run_sql_script("".join(protect_user_rows(each) + record_changes(each) for each in (SERVERS, TOOLS)))
    _what_runs_read(READ_NOW)


def downgrade() -> None:
    op.execute(f"DELETE FROM {READ} WHERE kind = 'server'")
    _what_runs_read(READ_BEFORE)
    op.drop_table(TOOLS)
    op.drop_table(SERVERS)
