"""
Work a chat hands over to the background, and the runs at it

Revision ID: 0101
Revises: 0100
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0101"
down_revision: str | None = "0100"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE, CHECK, COLUMN = "handed_work", "ck_runs_works_for", "works_for_id"


def _forget_chat(of_chat: str) -> str:
    """A deleted chat's words go from its runs too."""
    return f"""
        CREATE OR REPLACE FUNCTION jess_forget_chat() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        BEGIN
            DELETE FROM run_events WHERE kind <> 'status' AND run_id IN (SELECT id FROM runs WHERE {of_chat});
            UPDATE runs SET state = NULL WHERE ({of_chat}) AND state IS NOT NULL;
            RETURN OLD;
        END $$;
    """


def upgrade() -> None:
    op.add_column("runs", sa.Column(COLUMN, sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_runs_works_for_id_chats"), "runs", "chats", [COLUMN], ["id"], ondelete="SET NULL")
    op.create_index("ix_runs_works_for_id", "runs", [COLUMN], postgresql_where="works_for_id IS NOT NULL")
    op.create_check_constraint(op.f(CHECK), "runs", "chat_id IS NULL OR works_for_id IS NULL")
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), server_default=sa.text("'working'"), nullable=False),
        sa.Column("doing", sa.Text(), nullable=True),
        sa.Column("makes", sa.Text(), nullable=False),
        sa.Column("made", sa.Text(), nullable=True),
        created_at_column(),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 200", name=op.f("ck_handed_work_title")),
        sa.CheckConstraint("state IN ('working', 'waiting', 'ended')", name=op.f("ck_handed_work_state")),
        sa.CheckConstraint("(state = 'ended') = (ended_at IS NOT NULL)", name=op.f("ck_handed_work_ended")),
        user_fk(TABLE),
        sa.ForeignKeyConstraint(
            ["chat_id"], ["chats.id"], name=op.f("fk_handed_work_chat_id_chats"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_handed_work_run_id_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_handed_work")),
        sa.UniqueConstraint("run_id", name=op.f("uq_handed_work_run_id")),
    )
    op.create_index("ix_handed_work_chat_id", TABLE, ["chat_id"])
    # Where it is shows as it happens, as what is said in the chat does
    changed = f"""
        CREATE TRIGGER work_changed AFTER INSERT OR UPDATE ON {TABLE}
            FOR EACH ROW EXECUTE FUNCTION jess_chat_changed();
    """
    run_sql_script(protect_user_rows(TABLE) + changed + _forget_chat("chat_id = OLD.id OR works_for_id = OLD.id"))


def downgrade() -> None:
    run_sql_script(_forget_chat("chat_id = OLD.id"))
    op.drop_table(TABLE)
    op.drop_constraint(op.f(CHECK), "runs", type_="check")
    op.drop_column("runs", COLUMN)
