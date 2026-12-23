"""
Pausing automations: one routine or condition, or a whole space; skipping or moving a routine's next time

`paused` with `paused_until`: paused until that moment, or until resumed when it is empty, on `routines`, `conditions`
and `spaces`. A routine also keeps the one time skipped (`skipped_at`) and the one moved (`moved_from`, `moved_to`),
and its space (`space_id`; none: every space). A trigger moves the routine's wake when its move changes, undo
included; the worker passes over the times a pause or a skip holds.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import run_sql_script

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PAUSED = ("routines", "conditions", "spaces")
MOVED = """
    -- The routine's next time moved, or its move undone: its wake, while not claimed, follows
    CREATE FUNCTION jess_routine_moved() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    BEGIN
        IF OLD.moved_to IS NOT NULL THEN
            UPDATE wakes SET due_at = OLD.moved_from
            WHERE routine_id = NEW.id AND run_id IS NULL AND due_at = OLD.moved_to;
        END IF;
        IF NEW.moved_to IS NOT NULL THEN
            -- At the time moved, or at a skipped time later than where it moved to
            UPDATE wakes SET due_at = NEW.moved_to
            WHERE routine_id = NEW.id AND run_id IS NULL AND (due_at = NEW.moved_from OR due_at > NEW.moved_to);
        END IF;
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_routine_moved() FROM PUBLIC;
    CREATE TRIGGER routine_moved AFTER UPDATE OF moved_from, moved_to ON routines
        FOR EACH ROW WHEN (OLD.moved_from IS DISTINCT FROM NEW.moved_from OR OLD.moved_to IS DISTINCT FROM NEW.moved_to)
        EXECUTE FUNCTION jess_routine_moved();
"""


def upgrade() -> None:
    for table in PAUSED:
        op.add_column(table, sa.Column("paused", sa.Boolean(), server_default=sa.false(), nullable=False))
        op.add_column(table, sa.Column("paused_until", sa.DateTime(timezone=True), nullable=True))
        op.create_check_constraint(op.f(f"ck_{table}_paused"), table, "paused OR paused_until IS NULL")
    op.add_column("routines", sa.Column("space_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_routines_space_id_spaces"), "routines", "spaces", ["space_id"], ["id"], ondelete="SET NULL"
    )
    for column in ("skipped_at", "moved_from", "moved_to"):
        op.add_column("routines", sa.Column(column, sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f("ck_routines_moved"), "routines", "(moved_from IS NULL) = (moved_to IS NULL)")
    run_sql_script(MOVED)


def downgrade() -> None:
    run_sql_script("DROP TRIGGER routine_moved ON routines; DROP FUNCTION jess_routine_moved();")
    op.drop_constraint(op.f("ck_routines_moved"), "routines", type_="check")
    for column in ("moved_to", "moved_from", "skipped_at"):
        op.drop_column("routines", column)
    op.drop_constraint(op.f("fk_routines_space_id_spaces"), "routines", type_="foreignkey")
    op.drop_column("routines", "space_id")
    for table in reversed(PAUSED):
        op.drop_constraint(op.f(f"ck_{table}_paused"), table, type_="check")
        op.drop_column(table, "paused_until")
        op.drop_column(table, "paused")
