"""
The live stream tells what a model call cost, so that the meter of an open app follows

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-25
"""

from collections.abc import Sequence

from jess.migrations.user_data import run_sql_script

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    run_sql_script("""
        -- The ledger isn't written by commands, so no change set tells the open apps: this event does, as
        -- jess_record_event() does for those. Once a call, when what it cost is known, not when it is reserved
        CREATE FUNCTION jess_record_cost_event() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        BEGIN
            INSERT INTO events (user_id, tx, tables)
                VALUES (NEW.user_id, pg_current_xact_id()::text::bigint, ARRAY['cost_entries']);
            PERFORM pg_notify('jess_events', NEW.user_id::text);
            RETURN NULL;
        END $$;
        REVOKE ALL ON FUNCTION jess_record_cost_event() FROM PUBLIC;
        CREATE TRIGGER record_event AFTER UPDATE ON cost_entries FOR EACH ROW
            WHEN (OLD.settled_at IS NULL AND NEW.settled_at IS NOT NULL)
            EXECUTE FUNCTION jess_record_cost_event();
    """)


def downgrade() -> None:
    run_sql_script("DROP TRIGGER record_event ON cost_entries; DROP FUNCTION jess_record_cost_event();")
