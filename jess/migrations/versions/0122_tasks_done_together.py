"""
Tasks you do together with Jess: its part, the chat, the wake at their start, and the notification named after them

Revision ID: 0122
Revises: 0121
Create Date: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0122"
down_revision: str | None = "0121"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE, WAKES, SENT = "together_tasks", "wakes", "notifications"
_CHECKS = {
    "prepared": "(says IS NULL) = (line IS NULL) AND (says IS NULL) = (makes IS NULL) AND (says IS NULL) = (made IS NULL)",
    "failed": "says IS NULL OR failed IS NULL",
}
_KINDS = "'decision', 'failure', 'asked', 'check_in'"
_REASONS = (
    "'before_check_in', 'failed', 'asked', 'check_in', '{}', 'gathering', 'time_off', 'quiet_hours', "
    "'next_check_in', 'kind_off', 'less_of_this', 'daily_limit', 'told_at_check_in', 'no_device', 'settled'"
)
_WAKE_KINDS = "'routine', 'occurrence', 'reminder', 'condition'"

# Kept by the database from the rows they come from, as a reminder's: every command, replan, undo and write of Google's
# moves them. Only a start that changed is a new wake, so one that came doesn't come again as its block grows
_FOLLOW = """
    CREATE FUNCTION jess_together_wake() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    BEGIN
        IF NEW.starts_at IS NULL THEN
            DELETE FROM wakes WHERE block_id = NEW.id;
        ELSIF EXISTS (SELECT 1 FROM items WHERE id = NEW.item_id AND owner = 'together') THEN
            INSERT INTO wakes (id, user_id, kind, block_id, due_at)
            VALUES (uuidv7(), NEW.user_id, 'together', NEW.id, NEW.starts_at)
            ON CONFLICT (block_id) DO UPDATE SET due_at = excluded.due_at;
        END IF;
        RETURN NULL;
    END $$;
    CREATE TRIGGER together_wake_added AFTER INSERT ON blocks
        FOR EACH ROW EXECUTE FUNCTION jess_together_wake();
    CREATE TRIGGER together_wake_moved AFTER UPDATE OF starts_at ON blocks
        FOR EACH ROW WHEN (OLD.starts_at IS DISTINCT FROM NEW.starts_at) EXECUTE FUNCTION jess_together_wake();

    CREATE FUNCTION jess_together_owner() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    BEGIN
        DELETE FROM wakes WHERE block_id IN (SELECT id FROM blocks WHERE item_id = NEW.id);
        IF NEW.owner = 'together' THEN
            INSERT INTO wakes (id, user_id, kind, block_id, due_at)
            SELECT uuidv7(), user_id, 'together', id, starts_at FROM blocks
            WHERE item_id = NEW.id AND starts_at IS NOT NULL;
        END IF;
        RETURN NULL;
    END $$;
    CREATE TRIGGER together_wake_owner AFTER UPDATE OF owner ON items
        FOR EACH ROW WHEN (OLD.owner IS DISTINCT FROM NEW.owner AND 'together' IN (OLD.owner, NEW.owner))
        EXECUTE FUNCTION jess_together_owner();

    INSERT INTO wakes (id, user_id, kind, block_id, due_at)
    SELECT uuidv7(), b.user_id, 'together', b.id, b.starts_at FROM blocks b JOIN items i ON i.id = b.item_id
    WHERE i.owner = 'together' AND b.starts_at > now();
"""
_UNFOLLOW = """
    DROP TRIGGER together_wake_owner ON items;
    DROP TRIGGER together_wake_moved ON blocks;
    DROP TRIGGER together_wake_added ON blocks;
    DROP FUNCTION jess_together_owner();
    DROP FUNCTION jess_together_wake();
    DELETE FROM wakes WHERE kind = 'together';
"""


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _name_kind(name: str) -> None:
    _replace_check(SENT, "kind", f"kind IN ({_KINDS}, '{name}')")
    _replace_check(SENT, "reason", f"reason IN ({_REASONS.format(name)})")


def _create_table() -> None:
    texts = [sa.Column(name, sa.Text(), nullable=True) for name in ("makes", "made", "says", "line", "failed")]
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=True),
        sa.Column("digest", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        *texts,
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        sa.Column("told_run_id", sa.Uuid(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{TABLE}_{name}")) for name, check in _CHECKS.items()),
        user_fk(TABLE),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f(f"fk_{TABLE}_item_id_items"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{TABLE}_run_id_runs")),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], name=op.f(f"fk_{TABLE}_chat_id_chats"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint(
            "item_id",
            "occurrence_id",
            name=op.f(f"uq_{TABLE}_item_id_occurrence_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(op.f(f"ix_{TABLE}_chat_id"), TABLE, ["chat_id"])


def upgrade() -> None:
    op.alter_column("settings", "notify_sessions", new_column_name="notify_together")
    _name_kind("together")
    _create_table()
    op.add_column("item_work", sa.Column("together", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column(WAKES, sa.Column("block_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_wakes_block_id_blocks"), WAKES, "blocks", ["block_id"], ["id"], ondelete="CASCADE")
    op.create_index("uq_wakes_block_id", WAKES, ["block_id"], unique=True)
    _replace_check(WAKES, "kind", f"kind IN ({_WAKE_KINDS}, 'together')")
    op.create_check_constraint(op.f("ck_wakes_together"), WAKES, "(kind = 'together') = (block_id IS NOT NULL)")
    run_sql_script(protect_user_rows(TABLE) + _FOLLOW)


def downgrade() -> None:
    run_sql_script(_UNFOLLOW)
    op.drop_constraint(op.f("ck_wakes_together"), WAKES, type_="check")
    _replace_check(WAKES, "kind", f"kind IN ({_WAKE_KINDS})")
    op.drop_index("uq_wakes_block_id", table_name=WAKES)
    op.drop_constraint(op.f("fk_wakes_block_id_blocks"), WAKES, type_="foreignkey")
    op.drop_column(WAKES, "block_id")
    op.drop_column("item_work", "together")
    op.drop_table(TABLE)
    op.execute(f"DELETE FROM {SENT} WHERE kind = 'together'")
    _name_kind("session")
    op.alter_column("settings", "notify_together", new_column_name="notify_sessions")
