"""
Which routine a script that broke was working for, and its repair told to the open apps

Revision ID: 0119
Revises: 0118
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import run_sql_script

revision: str = "0119"
down_revision: str | None = "0118"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "script_repairs"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("routine", sa.Text(), nullable=True))
    op.create_index(f"ix_{TABLE}_routine", TABLE, ["user_id", "routine"])
    run_sql_script(f"""
        -- No command writes them, so no change set tells the open apps, as for `cost_entries`
        CREATE FUNCTION jess_record_repair_event() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        BEGIN
            INSERT INTO events (user_id, tx, tables)
                VALUES (NEW.user_id, pg_current_xact_id()::text::bigint, ARRAY['{TABLE}']);
            PERFORM pg_notify('jess_events', NEW.user_id::text);
            RETURN NULL;
        END $$;
        REVOKE ALL ON FUNCTION jess_record_repair_event() FROM PUBLIC;
        CREATE TRIGGER record_event AFTER INSERT OR UPDATE OF state, tries ON {TABLE} FOR EACH ROW
            EXECUTE FUNCTION jess_record_repair_event();
    """)


def downgrade() -> None:
    run_sql_script(f"DROP TRIGGER record_event ON {TABLE}; DROP FUNCTION jess_record_repair_event();")
    op.drop_index(f"ix_{TABLE}_routine", TABLE)
    op.drop_column(TABLE, "routine")
