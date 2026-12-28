"""
Imports: what you brought from elsewhere, each thing in it, and what became of it

Revision ID: 0091
Revises: 0090
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0091"
down_revision: str | None = "0090"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IMPORTS, FILES, PIECES = "imports", "import_files", "import_pieces"
DECIDED = "decision, decided_at, became_kind, became_ref, became_version"
EVENTS = f"""
    -- Bookkeeping, but for what was decided of a piece and what it became: Undo takes that back
    CREATE TRIGGER record_decision AFTER UPDATE OF {DECIDED} ON {PIECES}
        FOR EACH ROW EXECUTE FUNCTION jess_record_change('id');
    CREATE FUNCTION jess_record_import_event() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        INSERT INTO events (user_id, tx, tables)
            VALUES (NEW.user_id, pg_current_xact_id()::text::bigint, ARRAY['imports']);
        PERFORM pg_notify('jess_events', NEW.user_id::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_record_import_event() FROM PUBLIC;
    CREATE TRIGGER record_event AFTER INSERT ON {IMPORTS}
        FOR EACH ROW EXECUTE FUNCTION jess_record_import_event();
    CREATE TRIGGER record_change_event AFTER UPDATE ON {IMPORTS} FOR EACH ROW
        WHEN ((OLD.state, OLD.deleted_at) IS DISTINCT FROM (NEW.state, NEW.deleted_at))
        EXECUTE FUNCTION jess_record_import_event();
"""


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _text(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _false(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False)


def _import_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["import_id"], ["imports.id"], name=op.f(f"fk_{table}_import_id_imports"))


def _imports() -> None:
    table = IMPORTS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        _text("source", nullable=False),
        sa.Column("state", sa.Text(), server_default="uploading", nullable=False),
        _text("failure"),
        _text("why"),
        sa.Column("lease", sa.Uuid(), nullable=True),
        _time("lease_until"),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _time("read_at"),
        _false("delete_asked"),
        _time("deleted_at"),
        created_at_column(),
        _check(table, "source", "length(source) BETWEEN 1 AND 200"),
        _check(table, "state", "state IN ('uploading', 'reading', 'ready', 'failed')"),
        _check(table, "why", "(state = 'failed') = (failure IS NOT NULL) AND (failure IS NULL) = (why IS NULL)"),
        _check(table, "read_at", "(state = 'ready') = (read_at IS NOT NULL)"),
        _check(table, "tries", "tries >= 0"),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], name=op.f(f"fk_{table}_chat_id_chats"), ondelete="SET NULL"),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    )
    op.create_index(op.f(f"ix_{table}_chat_id"), table, ["chat_id"])


def _files() -> None:
    table = FILES
    op.create_table(
        table,
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        user_id_column(),
        _text("name", nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        _check(table, "counts", "number > 0 AND size_bytes >= 0"),
        _check(table, "name", "length(name) BETWEEN 1 AND 1000"),
        _import_fk(table),
        user_fk(table),
        sa.PrimaryKeyConstraint("import_id", "number", name=op.f(f"pk_{table}")),
    )


def _pieces() -> None:
    table = PIECES
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("file", sa.Integer(), nullable=False),
        _text("path", nullable=False),
        _text("table_name"),
        sa.Column("row_number", sa.Integer(), nullable=True),
        _text("external_id"),
        _text("media_type", nullable=False),
        sa.Column("readable", sa.Boolean(), nullable=False),
        _text("sha256"),
        sa.Column("secrets", postgresql.JSONB(), server_default="[]", nullable=False),
        _false("left_out"),
        _text("compared"),
        sa.Column("earlier_id", sa.Uuid(), nullable=True),
        _text("part"),
        _text("decision"),
        _time("decided_at"),
        _text("became_kind"),
        _text("became_ref"),
        _text("became_version"),
        _check(table, "numbers", "file > 0 AND row_number > 0"),
        _check(table, "row", "row_number IS NOT NULL OR (table_name IS NULL AND external_id IS NULL)"),
        _check(table, "sha256", "sha256 ~ '^[0-9a-f]{64}$'"),
        _check(table, "compared", "compared IN ('same', 'changed', 'new', 'refused')"),
        _check(table, "earlier", "(compared = 'new') = (earlier_id IS NULL)"),
        _check(table, "left_out", "left_out = (sha256 IS NULL) AND left_out = (compared IS NULL)"),
        _check(table, "decision", "decision IS NULL OR (decision IN ('kept', 'refused') AND NOT left_out)"),
        _check(table, "decided_at", "(decision IS NULL) = (decided_at IS NULL)"),
        _check(table, "became", "num_nulls(became_kind, became_ref, became_version) IN (0, 3)"),
        _import_fk(table),
        sa.ForeignKeyConstraint(
            ["earlier_id"], ["import_pieces.id"], name=op.f(f"fk_{table}_earlier_id_import_pieces")
        ),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    )
    op.create_index("ix_import_pieces_import_id_id", table, ["import_id", "id"])
    op.create_index(op.f(f"ix_{table}_earlier_id"), table, ["earlier_id"])


def upgrade() -> None:
    _imports()
    _files()
    _pieces()
    run_sql_script("".join(protect_user_rows(each) for each in (IMPORTS, FILES, PIECES)) + EVENTS)


def downgrade() -> None:
    for table in (PIECES, FILES, IMPORTS):
        op.drop_table(table)
    op.execute("DROP FUNCTION jess_record_import_event()")
