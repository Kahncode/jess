"""
Jess's work on a task, told to the open apps

Revision ID: 0124
Revises: 0123
Create Date: 2027-01-01
"""

from collections.abc import Sequence

from jess.migrations.user_data import run_sql_script

revision: str = "0124"
down_revision: str | None = "0123"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "item_work"


def upgrade() -> None:
    run_sql_script(f"""
        -- The engine writes it, so no change set tells the open apps, as for `script_repairs`
        CREATE FUNCTION jess_record_work_event() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        BEGIN
            INSERT INTO events (user_id, tx, tables)
                VALUES (NEW.user_id, pg_current_xact_id()::text::bigint, ARRAY['{TABLE}']);
            PERFORM pg_notify('jess_events', NEW.user_id::text);
            RETURN NULL;
        END $$;
        REVOKE ALL ON FUNCTION jess_record_work_event() FROM PUBLIC;
        CREATE TRIGGER record_event AFTER INSERT OR UPDATE OF state, doing ON {TABLE} FOR EACH ROW
            EXECUTE FUNCTION jess_record_work_event();
    """)


def downgrade() -> None:
    run_sql_script(f"DROP TRIGGER record_event ON {TABLE}; DROP FUNCTION jess_record_work_event();")
