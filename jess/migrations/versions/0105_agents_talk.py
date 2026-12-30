"""
Another agent talks to Jess: a right of its key, its chats, the runs it asks for and what they cost

Revision ID: 0105
Revises: 0104
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import run_sql_script

revision: str = "0105"
down_revision: str | None = "0104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TARGET = "num_nonnulls(space_id, project_id, routine) <= 1"
TARGET_WITH_AGENTS = "num_nonnulls(space_id, project_id, routine, agent_key_id) <= 1"
LIMIT_OF = ["user_id", "space_id", "project_id", "routine"]
AUTHORS = "author IN ('you', 'jess')"
AUTHORS_WITH_AGENTS = "author IN ('you', 'agent', 'jess')"

# What says itself which space it is in: hidden with no space, as nothing says that the key may see it
IN_A_SPACE = {"spaces": "id", "connections": "space_id", "mcp_servers": "space_id", "sources": "space_id"} | {
    "captures": "space_id"
}
# What is in the space of its account
OF_AN_ACCOUNT = ("calendars", "mailboxes", "emails", "mail_drafts")
LIMITED = (*IN_A_SPACE, *OF_AN_ACCOUNT, "calendar_events")

# Read once a query, by whoever asks: the policies of `connections` and `calendars` narrow them
FUNCTIONS = """
    CREATE FUNCTION jess_agent_connections() RETURNS uuid[] LANGUAGE sql STABLE AS $$
        SELECT coalesce(array_agg(id), '{}') FROM connections
    $$;
    CREATE FUNCTION jess_agent_calendars() RETURNS uuid[] LANGUAGE sql STABLE AS $$
        SELECT coalesce(array_agg(id), '{}') FROM calendars
    $$;
"""


def _limited(table: str, column: str, among: str) -> str:
    return f"""
        CREATE POLICY agent_spaces ON {table} AS RESTRICTIVE TO jess_app USING (
            (SELECT jess_agent_spaces()) IS NULL OR {column} = ANY ((SELECT {among}())::uuid[])
        );
    """


def _policies() -> str:
    own = [_limited(table, column, "jess_agent_spaces") for table, column in IN_A_SPACE.items()]
    accounts = [_limited(table, "connection_id", "jess_agent_connections") for table in OF_AN_ACCOUNT]
    return "".join([FUNCTIONS, *own, *accounts, _limited("calendar_events", "calendar_id", "jess_agent_calendars")])


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _limit_of(columns: list[str]) -> None:
    op.create_unique_constraint(
        op.f(f"uq_allowances_{'_'.join(columns)}"), "allowances", columns, postgresql_nulls_not_distinct=True
    )


def upgrade() -> None:
    op.add_column("agent_keys", sa.Column("can_talk", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_check_constraint(op.f("ck_agent_keys_talk"), "agent_keys", "can_read OR NOT can_talk")
    for table in ("chats", "runs", "allowances", "cost_entries"):
        op.add_column(table, sa.Column("agent_key_id", sa.Uuid(), nullable=True))
        # A call's tags are plain ids
        if table != "cost_entries":
            name = op.f(f"fk_{table}_agent_key_id_agent_keys")
            op.create_foreign_key(name, table, "agent_keys", ["agent_key_id"], ["id"])
    op.create_index(op.f("ix_chats_agent_key_id"), "chats", ["agent_key_id"])
    _replace_check("messages", "author", AUTHORS_WITH_AGENTS)
    _replace_check("allowances", "target", TARGET_WITH_AGENTS)
    op.drop_constraint(op.f(f"uq_allowances_{'_'.join(LIMIT_OF)}"), "allowances", type_="unique")
    _limit_of([*LIMIT_OF, "agent_key_id"])
    run_sql_script(_policies())


def downgrade() -> None:
    dropped = "".join(f"DROP POLICY agent_spaces ON {table};" for table in LIMITED)
    # Their words were never yours: their chats go, and the limits on what they cost
    run_sql_script(f"""
        {dropped}
        DROP FUNCTION jess_agent_calendars();
        DROP FUNCTION jess_agent_connections();
        DELETE FROM chats WHERE agent_key_id IS NOT NULL;
        ALTER TABLE allowances DISABLE TRIGGER USER;
        DELETE FROM allowances WHERE agent_key_id IS NOT NULL;
        ALTER TABLE allowances ENABLE TRIGGER USER;
    """)
    op.drop_constraint(op.f(f"uq_allowances_{'_'.join([*LIMIT_OF, 'agent_key_id'])}"), "allowances", type_="unique")
    _limit_of(LIMIT_OF)
    _replace_check("allowances", "target", TARGET)
    _replace_check("messages", "author", AUTHORS)
    op.drop_index(op.f("ix_chats_agent_key_id"), "chats")
    for table in ("cost_entries", "allowances", "runs", "chats"):
        op.drop_column(table, "agent_key_id")
    op.drop_constraint(op.f("ck_agent_keys_talk"), "agent_keys", type_="check")
    op.drop_column("agent_keys", "can_talk")
