"""
The event log of the app's live stream, and the device's time zone in the settings

Each change set writes an event, in its own transaction, whoever wrote it: the API or the worker. The event names the
tables the change set wrote, and wakes the streams listening on `jess_events`; so does a sign-in session ending, so its
stream ends. The app account only reads events. They are kept a day.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTIONS = f"""
    -- The event of a change set: the tables it wrote, its own included, in its transaction (tx), so the stream reads events in the order
    -- (tx, id) once every transaction before them has ended (jess.events). Runs as the owner: the app account can't
    -- write events itself. Events older than a day go
    CREATE FUNCTION jess_record_event() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        INSERT INTO events (user_id, tx, tables) VALUES (
            NEW.user_id,
            pg_current_xact_id()::text::bigint,
            ARRAY['change_sets'] || ARRAY(
                SELECT DISTINCT table_name FROM changes WHERE change_set_id = NEW.id ORDER BY table_name
            )
        );
        DELETE FROM events WHERE user_id = NEW.user_id AND created_at < now() - interval '1 day';
        PERFORM pg_notify('jess_events', NEW.user_id::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_record_event() FROM PUBLIC;
    CREATE TRIGGER record_event AFTER INSERT ON change_sets FOR EACH ROW EXECUTE FUNCTION jess_record_event();

    -- A session ending (signed out, its passkey removed) wakes the streams, so the one it opened ends
    CREATE FUNCTION jess_session_ended() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        PERFORM pg_notify('jess_events', OLD.user_id::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_session_ended() FROM PUBLIC;
    CREATE TRIGGER session_ended AFTER DELETE ON sessions FOR EACH ROW EXECUTE FUNCTION jess_session_ended();

    REVOKE INSERT, UPDATE, DELETE ON events FROM {APP_ROLE};
"""


def upgrade() -> None:
    op.create_table(
        "events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        user_id_column(),
        sa.Column("tx", sa.BigInteger(), nullable=False),
        created_at_column(),
        sa.Column("tables", postgresql.ARRAY(sa.Text()), nullable=False),
        user_fk("events"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
    )
    op.create_index(op.f("ix_events_tx_id"), "events", ["tx", "id"])
    op.create_index(op.f("ix_events_created_at"), "events", ["created_at"])
    op.add_column("settings", sa.Column("time_zone", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_settings_time_zone"), "settings", "length(time_zone) BETWEEN 1 AND 64")
    run_sql_script(protect_user_rows("events") + FUNCTIONS)


def downgrade() -> None:
    run_sql_script("""
        DROP TRIGGER session_ended ON sessions;
        DROP FUNCTION jess_session_ended();
        DROP TRIGGER record_event ON change_sets;
        DROP FUNCTION jess_record_event();
    """)
    op.drop_column("settings", "time_zone")
    op.drop_table("events")
