"""
What you add until it is sorted, with its live events; the models that transcribe, and their role

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = "'chat', 'planning', 'drafting', 'research', 'vision', 'classifier', 'summaries'"
WITH_SPEECH = f"{ROLES}, 'speech_to_text'"
EVENTS = """
    -- Captures aren't written by commands, so no change set tells the open apps: this event does, as
    -- jess_record_event() does for those. Only for what the app shows, not for each piece transcribed
    CREATE FUNCTION jess_record_capture_event() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE
        of_user uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.user_id ELSE NEW.user_id END;
    BEGIN
        INSERT INTO events (user_id, tx, tables)
            VALUES (of_user, pg_current_xact_id()::text::bigint, ARRAY['captures']);
        PERFORM pg_notify('jess_events', of_user::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_record_capture_event() FROM PUBLIC;
    CREATE TRIGGER record_event AFTER INSERT OR DELETE ON captures
        FOR EACH ROW EXECUTE FUNCTION jess_record_capture_event();
    CREATE TRIGGER record_change_event AFTER UPDATE ON captures FOR EACH ROW
        WHEN ((OLD.state, OLD.text, OLD.failure, OLD.next_try_at)
            IS DISTINCT FROM (NEW.state, NEW.text, NEW.failure, NEW.next_try_at))
        EXECUTE FUNCTION jess_record_capture_event();
"""


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _outside_commands(table: str, statement: str) -> None:
    """Write to a table whose trigger refuses any write but a command's."""
    op.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
    op.execute(statement)
    op.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")


def _roles(roles: str) -> None:
    _replace_check("model_choices", "slot", f"slot IN ('main', 'cheap', {roles})")
    _replace_check("cost_entries", "role", f"role IN ({roles})")


def _speech_models() -> None:
    table = "speech_models"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("second_price", sa.Numeric(20, 12), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        _check(table, "names", "length(model) BETWEEN 1 AND 200 AND length(name) BETWEEN 1 AND 200"),
        _check(table, "price", "second_price >= 0"),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("user_id", "model", name=op.f(f"uq_{table}_user_id_model")),
    )


def _captures() -> None:
    table = "captures"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("outside", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("media_type", sa.Text(), nullable=True),
        sa.Column("read_first", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("priority", sa.Text(), nullable=True),
        sa.Column("label_ids", postgresql.ARRAY(sa.Uuid()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heard", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("working_until", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        _check(table, "source", "source IN ('typed', 'voice', 'pasted', 'picture', 'shared')"),
        _check(table, "outside", "outside OR source IN ('typed', 'voice')"),
        _check(table, "state", "state IN ('waiting', 'failed', 'to_read', 'to_sort')"),
        _check(table, "content", "text IS NOT NULL OR media_type IS NOT NULL"),
        _check(table, "kept", "state NOT IN ('waiting', 'failed') OR media_type IS NOT NULL"),
        _check(table, "why", "(state = 'failed') = (failure IS NOT NULL) AND (failure IS NULL) = (why IS NULL)"),
        _check(table, "priority", "priority IN ('urgent', 'high', 'medium', 'low')"),
        _check(table, "tries", "tries >= 0"),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f(f"fk_{table}_item_id_items"), ondelete="CASCADE"),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    )
    op.create_index("ix_captures_user_id_created_at", table, ["user_id", "created_at"])
    op.create_index(op.f("ix_captures_item_id"), table, ["item_id"])


def upgrade() -> None:
    _speech_models()
    _captures()
    run_sql_script(protect_user_rows("speech_models") + protect_user_rows("captures") + EVENTS)
    _roles(WITH_SPEECH)
    _replace_check("items", "candidate", "state = 'active' OR priority IS NULL OR origin_kind = 'you'")


def downgrade() -> None:
    _outside_commands("items", "UPDATE items SET priority = NULL WHERE state = 'candidate'")
    _replace_check("items", "candidate", "state = 'active' OR priority IS NULL")
    _outside_commands("model_choices", "DELETE FROM model_choices WHERE slot = 'speech_to_text'")
    op.execute("DELETE FROM cost_entries WHERE role = 'speech_to_text'")
    _roles(ROLES)
    op.drop_table("captures")
    op.execute("DROP FUNCTION jess_record_capture_event()")
    op.drop_table("speech_models")
