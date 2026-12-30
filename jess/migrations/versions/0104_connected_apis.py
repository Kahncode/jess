"""
APIs connected from their description: where it was read, what waits for your yes, and what you accepted

Revision ID: 0104
Revises: 0103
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

revision: str = "0104"
down_revision: str | None = "0103"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SERVERS, APIS = "mcp_servers", "mcp_apis"
BEFORE = {
    "address": "(address IS NULL) = (way = 'local') AND address LIKE 'https://%' AND length(address) <= 2048",
    "transport": "transport IS NULL OR (transport IN ('http', 'sse') AND way <> 'local')",
}
NOW = {
    "address": (
        "(address IS NULL) = (way = 'local' OR transport IS NOT DISTINCT FROM 'api')"
        " AND address LIKE 'https://%' AND length(address) <= 2048"
    ),
    "transport": (
        "transport IS NULL OR (transport IN ('http', 'sse') AND way <> 'local')"
        " OR (transport = 'api' AND way IN ('open', 'key'))"
    ),
}
API_CHECKS = {
    "address": "address LIKE 'http%' AND length(address) <= 2048",
    "hosts": "cardinality(hosts) <= 20",
}


def _servers_are(checks: dict[str, str]) -> None:
    for name, rule in checks.items():
        op.drop_constraint(op.f(f"ck_{SERVERS}_{name}"), SERVERS, type_="check")
        op.create_check_constraint(op.f(f"ck_{SERVERS}_{name}"), SERVERS, rule)


def upgrade() -> None:
    _servers_are(NOW)
    texts = postgresql.ARRAY(sa.Text())
    op.create_table(
        APIS,
        sa.Column("server_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("offered", postgresql.JSONB(), nullable=True),
        sa.Column("hosts", texts, nullable=False),
        sa.Column("key", postgresql.JSONB(), nullable=True),
        sa.Column("routes", texts, nullable=False),
        created_at_column(),
        *(sa.CheckConstraint(rule, name=op.f(f"ck_{APIS}_{name}")) for name, rule in API_CHECKS.items()),
        sa.ForeignKeyConstraint(["server_id"], [f"{SERVERS}.id"], name=op.f(f"fk_{APIS}_server_id_{SERVERS}")),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{APIS}_run_id_runs")),
        user_fk(APIS),
        sa.PrimaryKeyConstraint("server_id", name=op.f(f"pk_{APIS}")),
    )
    run_sql_script(protect_user_rows(APIS) + record_changes(APIS, "server_id"))


def downgrade() -> None:
    op.drop_table(APIS)
    for table in ("mcp_tools", SERVERS):
        its = "server_id IN (SELECT id FROM mcp_servers WHERE transport = 'api')"
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        op.execute(f"DELETE FROM {table} WHERE {its if table != SERVERS else "transport = 'api'"}")
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
    _servers_are(BEFORE)
