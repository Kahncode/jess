"""
Importing from an app you connected: how far it is read, the ids of its pages, and what was cleaned up there

Revision ID: 0117
Revises: 0116
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0117"
down_revision: str | None = "0116"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IMPORTS, FILES, PIECES, APPS = "imports", "import_files", "import_pieces", "import_apps"
_NO_ROW = "row_number IS NOT NULL OR table_name IS NULL"
EVENTS = f"""
    CREATE TRIGGER record_change_event AFTER UPDATE ON {APPS} FOR EACH ROW
        WHEN ((OLD.paused, OLD.stuck, OLD.counts) IS DISTINCT FROM (NEW.paused, NEW.stuck, NEW.counts))
        EXECUTE FUNCTION jess_record_import_event();
"""


def _replace(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table)
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _apps() -> None:
    op.create_table(
        APPS,
        sa.Column("import_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("server_id", sa.Uuid(), nullable=True),
        sa.Column("bring", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("paused", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("stuck", sa.Text(), nullable=True),
        sa.Column("stuck_why", sa.Text(), nullable=True),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("counts", postgresql.JSONB(), nullable=True),
        sa.Column("unread", postgresql.JSONB(), nullable=True),
        created_at_column(),
        sa.CheckConstraint("length(bring) BETWEEN 1 AND 2000", name=op.f(f"ck_{APPS}_bring")),
        sa.CheckConstraint("tries >= 0", name=op.f(f"ck_{APPS}_tries")),
        sa.CheckConstraint("(stuck IS NULL) = (stuck_why IS NULL)", name=op.f(f"ck_{APPS}_stuck")),
        sa.ForeignKeyConstraint(["import_id"], [f"{IMPORTS}.id"], name=op.f(f"fk_{APPS}_import_id_imports")),
        sa.ForeignKeyConstraint(
            ["server_id"], ["mcp_servers.id"], name=op.f(f"fk_{APPS}_server_id_mcp_servers"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{APPS}_run_id_runs")),
        user_fk(APPS),
        sa.PrimaryKeyConstraint("import_id", name=op.f(f"pk_{APPS}")),
    )
    op.create_index(op.f(f"ix_{APPS}_server_id"), APPS, ["server_id"])


def upgrade() -> None:
    _replace(IMPORTS, "state", "state IN ('fetching', 'uploading', 'reading', 'ready', 'failed')")
    op.add_column(FILES, sa.Column("external_id", sa.Text(), nullable=True))
    _replace(PIECES, "row", _NO_ROW)
    op.add_column(PIECES, sa.Column("cleaned_at", sa.DateTime(timezone=True), nullable=True))
    _apps()
    run_sql_script(protect_user_rows(APPS) + EVENTS)


def downgrade() -> None:
    op.drop_table(APPS)
    op.drop_column(PIECES, "cleaned_at")
    op.execute(f"UPDATE {PIECES} SET external_id = NULL WHERE row_number IS NULL")
    _replace(PIECES, "row", "row_number IS NOT NULL OR (table_name IS NULL AND external_id IS NULL)")
    op.drop_column(FILES, "external_id")
    op.execute(
        f"UPDATE {IMPORTS} SET state = 'failed', failure = 'not_read', why = 'It was not read to its end'"
        " WHERE state = 'fetching'"
    )
    _replace(IMPORTS, "state", "state IN ('uploading', 'reading', 'ready', 'failed')")
