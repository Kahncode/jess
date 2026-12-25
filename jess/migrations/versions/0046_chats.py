"""
Chats: what was said, the items they are linked to, and the state of a run that waits for your answer

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_TABLES = ("chats", "messages", "chat_items")
_SCRIPT = "(kind = 'script' OR trigger IN ('wake', 'test_fire')) = (routine IS NOT NULL)"
# Each check that changes, by table and name: as it is from now on, and as it was
CHECKS = {
    ("runs", "trigger"): (
        "trigger IN ('wake', 'test_fire', 'chat', 'background', 'run', 'answer')",
        "trigger IN ('wake', 'test_fire', 'chat', 'background', 'run')",
    ),
    ("runs", "of_routine"): (f"trigger = 'answer' OR {_SCRIPT}", _SCRIPT),
    ("run_events", "kind"): (
        "kind IN ('status', 'tool_call', 'tokens', 'restart', 'question', 'read')",
        "kind IN ('status', 'tool_call', 'tokens')",
    ),
}
FUNCTIONS = f"""
    -- A deleted chat's words go from its runs' events too, which the app account can't delete. The runs stay
    CREATE FUNCTION jess_forget_chat() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        DELETE FROM run_events WHERE kind <> 'status' AND run_id IN (SELECT id FROM runs WHERE chat_id = OLD.id);
        UPDATE runs SET state = NULL WHERE chat_id = OLD.id AND state IS NOT NULL;
        RETURN OLD;
    END $$;
    REVOKE ALL ON FUNCTION jess_forget_chat() FROM PUBLIC;
    CREATE TRIGGER forget_chat BEFORE DELETE ON chats FOR EACH ROW EXECUTE FUNCTION jess_forget_chat();

    -- An event of the live stream, as a change set's (jess_record_event)
    CREATE FUNCTION jess_chat_changed() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE owner uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.user_id ELSE NEW.user_id END;
    BEGIN
        INSERT INTO events (user_id, tx, tables) VALUES (owner, pg_current_xact_id()::text::bigint, ARRAY['chats']);
        PERFORM pg_notify('jess_events', owner::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_chat_changed() FROM PUBLIC;
    CREATE TRIGGER chat_changed AFTER INSERT OR UPDATE OR DELETE ON chats
        FOR EACH ROW EXECUTE FUNCTION jess_chat_changed();

    -- Wakes the streams of the run
    CREATE FUNCTION jess_run_said() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    BEGIN
        PERFORM pg_notify('jess_run_events', NEW.run_id::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_run_said() FROM PUBLIC;
    CREATE TRIGGER run_said AFTER INSERT ON run_events FOR EACH ROW EXECUTE FUNCTION jess_run_said();

    GRANT EXECUTE ON FUNCTION jess_run_said() TO {APP_ROLE};
"""


def upgrade() -> None:
    _create_chats()
    _create_messages()
    _create_chat_items()
    op.add_column("runs", sa.Column("chat_id", sa.Uuid(), nullable=True))
    op.add_column("runs", sa.Column("resumes_run_id", sa.Uuid(), nullable=True))
    op.add_column("runs", sa.Column("state", sa.JSON(), nullable=True))
    op.create_foreign_key(op.f("fk_runs_chat_id_chats"), "runs", "chats", ["chat_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key(op.f("fk_runs_resumes_run_id_runs"), "runs", "runs", ["resumes_run_id"], ["id"])
    op.create_index("ix_runs_chat_id", "runs", ["chat_id"], postgresql_where="chat_id IS NOT NULL")
    # A run is resumed once
    op.create_index(
        "uq_runs_resumes_run_id", "runs", ["resumes_run_id"], unique=True, postgresql_where="resumes_run_id IS NOT NULL"
    )
    for (table, name), (now, _) in CHECKS.items():
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table)
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, now)
    op.create_check_constraint(op.f("ck_runs_answer"), "runs", "(trigger = 'answer') = (resumes_run_id IS NOT NULL)")
    run_sql_script("".join(protect_user_rows(table) for table in NEW_TABLES) + FUNCTIONS)


def _create_chats() -> None:
    op.create_table(
        "chats",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("guide", JSONB(), nullable=True),
        sa.Column("stable", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("tainted", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        created_at_column("updated_at"),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 200", name=op.f("ck_chats_title")),
        user_fk("chats"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chats")),
    )
    op.create_index("ix_chats_user_id_updated_at", "chats", ["user_id", "updated_at"])


def _create_messages() -> None:
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("ended", sa.Text(), nullable=True),
        sa.Column("reason", JSONB(), nullable=True),
        sa.Column("over_limit", JSONB(), nullable=True),
        sa.Column("steps", sa.JSON(), nullable=True),
        created_at_column(),
        sa.CheckConstraint("author IN ('you', 'jess')", name=op.f("ck_messages_author")),
        sa.CheckConstraint(
            "ended IN ('answer', 'stopped', 'failed', 'interrupted') AND (author = 'jess') = (ended IS NOT NULL)",
            name=op.f("ck_messages_ended"),
        ),
        sa.CheckConstraint(
            "author = 'jess' OR (steps IS NULL AND over_limit IS NULL AND reason IS NULL)",
            name=op.f("ck_messages_reply"),
        ),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], name=op.f("fk_messages_chat_id_chats"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_messages_run_id_runs")),
        user_fk("messages"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
    )
    op.create_index("ix_messages_chat_id_id", "messages", ["chat_id", "id"])
    op.create_index("ix_messages_run_id", "messages", ["run_id"])


def _create_chat_items() -> None:
    op.create_table(
        "chat_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        created_at_column(),
        sa.ForeignKeyConstraint(
            ["chat_id"], ["chats.id"], name=op.f("fk_chat_items_chat_id_chats"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["item_id"], ["items.id"], name=op.f("fk_chat_items_item_id_items"), ondelete="CASCADE"
        ),
        user_fk("chat_items"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_items")),
        sa.UniqueConstraint("chat_id", "item_id", name=op.f("uq_chat_items_chat_id_item_id")),
    )
    op.create_index("ix_chat_items_item_id", "chat_items", ["item_id"])


def downgrade() -> None:
    run_sql_script("""
        DROP TRIGGER run_said ON run_events;
        DROP FUNCTION jess_run_said();
    """)
    # What the runs before knew nothing of
    op.execute("DELETE FROM run_events WHERE kind IN ('restart', 'question', 'read')")
    op.execute("UPDATE runs SET trigger = 'background', routine = NULL WHERE trigger = 'answer'")
    op.drop_constraint(op.f("ck_runs_answer"), "runs")
    for (table, name), (_, before) in CHECKS.items():
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table)
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, before)
    op.drop_index("uq_runs_resumes_run_id", "runs")
    op.drop_index("ix_runs_chat_id", "runs")
    op.drop_constraint(op.f("fk_runs_resumes_run_id_runs"), "runs")
    op.drop_constraint(op.f("fk_runs_chat_id_chats"), "runs")
    for column in ("state", "resumes_run_id", "chat_id"):
        op.drop_column("runs", column)
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
    run_sql_script("DROP FUNCTION jess_chat_changed(); DROP FUNCTION jess_forget_chat();")
