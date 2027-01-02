"""
What Jess found to connect when you asked for it, and the tools of a connection that search the web

Revision ID: 0126
Revises: 0125
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0126"
down_revision: str | None = "0125"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOUND, TOOLS, SEARCH = "found_connections", "mcp_tools", "ck_settings_web_search"
CHECKS = {
    "asked": "length(asked) BETWEEN 1 AND 2000",
    "state": "state IN ('looking', 'found', 'nothing', 'connected')",
    "found": "found IS NOT NULL OR state IN ('looking', 'nothing')",
    "why": "(state = 'nothing') = (why IS NOT NULL)",
    "connected": "state <> 'connected' OR server_id IS NOT NULL",
}

# No command writes it, so the live stream hears of it here
EVENTS = f"""
    CREATE FUNCTION jess_record_found_event() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        INSERT INTO events (user_id, tx, tables)
            VALUES (NEW.user_id, pg_current_xact_id()::text::bigint, ARRAY['{FOUND}']);
        PERFORM pg_notify('jess_events', NEW.user_id::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_record_found_event() FROM PUBLIC;
    CREATE TRIGGER record_event AFTER INSERT OR UPDATE ON {FOUND}
        FOR EACH ROW EXECUTE FUNCTION jess_record_found_event();
"""


def upgrade() -> None:
    op.create_table(
        FOUND,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("asked", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("found", postgresql.JSONB(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("server_id", sa.Uuid(), nullable=True),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(rule, name=op.f(f"ck_{FOUND}_{name}")) for name, rule in CHECKS.items()),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{FOUND}_run_id_runs")),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], name=op.f(f"fk_{FOUND}_chat_id_chats"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["space_id"], ["spaces.id"], name=op.f(f"fk_{FOUND}_space_id_spaces"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["server_id"], ["mcp_servers.id"], name=op.f(f"fk_{FOUND}_server_id_mcp_servers"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["decision_id"], ["decisions.id"], name=op.f(f"fk_{FOUND}_decision_id_decisions")),
        user_fk(FOUND),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{FOUND}")),
    )
    op.create_index(op.f(f"ix_{FOUND}_chat_id"), FOUND, ["chat_id"])
    run_sql_script(protect_user_rows(FOUND) + EVENTS)
    op.add_column(TOOLS, sa.Column("searches", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_check_constraint(op.f(f"ck_{TOOLS}_searches"), TOOLS, "NOT searches OR NOT acts")
    op.drop_constraint(op.f(SEARCH), "settings", type_="check")
    op.create_check_constraint(op.f(SEARCH), "settings", "web_search IN ('jess', 'provider', 'connection')")


def downgrade() -> None:
    op.execute("ALTER TABLE settings DISABLE TRIGGER USER")
    op.execute("UPDATE settings SET web_search = 'jess' WHERE web_search = 'connection'")
    op.execute("ALTER TABLE settings ENABLE TRIGGER USER")
    op.drop_constraint(op.f(SEARCH), "settings", type_="check")
    op.create_check_constraint(op.f(SEARCH), "settings", "web_search IN ('jess', 'provider')")
    op.drop_constraint(op.f(f"ck_{TOOLS}_searches"), TOOLS, type_="check")
    op.drop_column(TOOLS, "searches")
    op.drop_table(FOUND)
    op.execute("DROP FUNCTION jess_record_found_event()")
