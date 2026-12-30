"""
MCP servers that run in the sandbox: the package of each as you accepted it, its environment and its hosts

Revision ID: 0102
Revises: 0101
Create Date: 2026-12-30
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

revision: str = "0102"
down_revision: str | None = "0101"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SERVERS, PACKAGES = "mcp_servers", "mcp_packages"
BEFORE = {
    "address": "address LIKE 'https://%' AND length(address) <= 2048",
    "transport": "transport IN ('http', 'sse')",
    "way": "way IN ('open', 'registration', 'key', 'app')",
    "problem": "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'key_refused')",
}
NOW = {
    "address": "(address IS NULL) = (way = 'local') AND address LIKE 'https://%' AND length(address) <= 2048",
    "transport": "transport IS NULL OR (transport IN ('http', 'sse') AND way <> 'local')",
    "way": "way IN ('open', 'registration', 'key', 'app', 'local')",
    "problem": "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'key_refused', 'not_accepted')",
}
PACKAGE_CHECKS = {
    "ecosystem": "ecosystem IN ('python', 'node')",
    "name": "length(name) BETWEEN 1 AND 214 AND length(asked) BETWEEN 1 AND 300",
    "accepted": "(version IS NULL) = (lock IS NULL)",
    "offered": "(offered_version IS NULL) = (offered_lock IS NULL)",
    "lists": "cardinality(arguments) <= 50 AND cardinality(keys) <= 5 AND cardinality(hosts) <= 20",
}


def _servers_are(checks: dict[str, str]) -> None:
    for name, rule in checks.items():
        op.drop_constraint(op.f(f"ck_{SERVERS}_{name}"), SERVERS, type_="check")
        op.create_check_constraint(op.f(f"ck_{SERVERS}_{name}"), SERVERS, rule)


def upgrade() -> None:
    op.alter_column(SERVERS, "address", nullable=True)
    _servers_are(NOW)
    texts = postgresql.ARRAY(sa.Text())
    op.create_table(
        PACKAGES,
        sa.Column("server_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("ecosystem", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("asked", sa.Text(), nullable=False),
        sa.Column("program", sa.Text(), nullable=True),
        sa.Column("arguments", texts, nullable=False),
        sa.Column("variables", postgresql.JSONB(), nullable=False),
        sa.Column("keys", texts, nullable=False),
        sa.Column("hosts", texts, nullable=False),
        sa.Column("version", sa.Text(), nullable=True),
        sa.Column("lock", sa.Text(), nullable=True),
        sa.Column("offered_version", sa.Text(), nullable=True),
        sa.Column("offered_lock", sa.Text(), nullable=True),
        sa.Column("key_missed", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        *(sa.CheckConstraint(rule, name=op.f(f"ck_{PACKAGES}_{name}")) for name, rule in PACKAGE_CHECKS.items()),
        sa.ForeignKeyConstraint(["server_id"], [f"{SERVERS}.id"], name=op.f(f"fk_{PACKAGES}_server_id_{SERVERS}")),
        user_fk(PACKAGES),
        sa.PrimaryKeyConstraint("server_id", name=op.f(f"pk_{PACKAGES}")),
    )
    run_sql_script(protect_user_rows(PACKAGES) + record_changes(PACKAGES, "server_id"))


def downgrade() -> None:
    op.drop_table(PACKAGES)
    for table in ("mcp_tools", SERVERS):
        its = "server_id IN (SELECT id FROM mcp_servers WHERE way = 'local')" if table != SERVERS else "way = 'local'"
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        op.execute(f"DELETE FROM {table} WHERE {its}")
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
    _servers_are(BEFORE)
    op.alter_column(SERVERS, "address", nullable=False)
