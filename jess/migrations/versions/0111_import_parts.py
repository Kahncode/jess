"""
Going through an import: its parts, what each thing in them would become, and the questions about it

Revision ID: 0111
Revises: 0110
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0111"
down_revision: str | None = "0110"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IMPORTS, PIECES, WORK = "imports", "import_pieces", "handed_work"
PARTS, THINGS, QUESTIONS = "import_parts", "import_things", "import_questions"
WAS_DECIDED = "decision, decided_at, became_kind, became_ref, became_version"


def _recorded(columns: str) -> str:
    return f"""
        DROP TRIGGER record_decision ON {PIECES};
        CREATE TRIGGER record_decision AFTER UPDATE OF {columns} ON {PIECES}
            FOR EACH ROW EXECUTE FUNCTION jess_record_change('id');
    """


def _told(*columns: str) -> str:
    """The live event of an import, when one of these changes."""
    old, new = (", ".join(f"{row}.{each}" for each in columns) for row in ("OLD", "NEW"))
    return f"""
        DROP TRIGGER record_change_event ON {IMPORTS};
        CREATE TRIGGER record_change_event AFTER UPDATE ON {IMPORTS} FOR EACH ROW
            WHEN (({old}) IS DISTINCT FROM ({new})) EXECUTE FUNCTION jess_record_import_event();
    """


EVENTS = f"""
    -- Jess moves a part along, and what you answered is recorded: Undo takes that back
    CREATE TRIGGER record_answer AFTER UPDATE OF answer, answered_at ON {PARTS}
        FOR EACH ROW EXECUTE FUNCTION jess_record_change('id');
    CREATE TRIGGER record_event AFTER INSERT ON {PARTS}
        FOR EACH ROW EXECUTE FUNCTION jess_record_import_event();
    CREATE TRIGGER record_change_event AFTER UPDATE ON {PARTS} FOR EACH ROW
        WHEN ((OLD.state, OLD.answer, OLD.failure) IS DISTINCT FROM (NEW.state, NEW.answer, NEW.failure))
        EXECUTE FUNCTION jess_record_import_event();
"""


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _fk(table: str, column: str, of: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{of}.id"], name=op.f(f"fk_{table}_{column}_{of}"))


def _text(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _count(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), server_default=sa.text("0"), nullable=False)


def _parts() -> None:
    table = PARTS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        _text("kind", nullable=False),
        _text("title", nullable=False),
        sa.Column("columns", postgresql.JSONB(), nullable=True),
        sa.Column("state", sa.Text(), server_default="waiting", nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        _text("failure"),
        _text("why"),
        _count("tries"),
        _time("next_try_at"),
        _text("answer"),
        _time("answered_at"),
        created_at_column(),
        _check(table, "kind", "kind IN ('tasks', 'rules', 'notes', 'jobs', 'scripts', 'skills')"),
        _check(table, "title", "length(title) BETWEEN 1 AND 200"),
        _check(table, "state", "state IN ('waiting', 'preparing', 'prepared', 'asked')"),
        _check(table, "answer", "answer IS NULL OR (answer IN ('kept', 'skipped') AND state = 'asked')"),
        _check(table, "answered_at", "(answer IS NULL) = (answered_at IS NULL)"),
        _check(table, "failure", "(failure IS NULL) = (why IS NULL) AND tries >= 0"),
        _check(table, "run", "(state = 'preparing') = (run_id IS NOT NULL)"),
        _fk(table, "import_id", IMPORTS),
        _fk(table, "run_id", "runs"),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    )
    op.create_index("ix_import_parts_import_id_position", table, ["import_id", "position"])


def _of_a_part(table: str, *columns: sa.Column | sa.CheckConstraint) -> None:
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("part_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        *columns,
        _fk(table, "part_id", PARTS),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    )
    op.create_index(f"ix_{table}_part_id_position", table, ["part_id", "position"])


def _going() -> None:
    op.add_column(IMPORTS, _text("going"))
    op.add_column(IMPORTS, _text("page"))
    op.add_column(IMPORTS, sa.Column("go_run_id", sa.Uuid(), nullable=True))
    op.add_column(IMPORTS, _text("stuck"))
    op.add_column(IMPORTS, _text("stuck_why"))
    op.add_column(IMPORTS, _count("go_tries"))
    op.add_column(IMPORTS, _time("next_try_at"))
    op.create_foreign_key(op.f("fk_imports_go_run_id_runs"), IMPORTS, "runs", ["go_run_id"], ["id"])
    going = "going IS NULL OR (going IN ('grouping', 'parts', 'paused', 'stopped', 'done') AND state = 'ready')"
    op.create_check_constraint(op.f("ck_imports_going"), IMPORTS, going)
    op.create_check_constraint(
        op.f("ck_imports_stuck"), IMPORTS, "(stuck IS NULL) = (stuck_why IS NULL) AND go_tries >= 0"
    )


def _pieces() -> None:
    op.drop_column(PIECES, "part")
    op.add_column(PIECES, sa.Column("part_id", sa.Uuid(), nullable=True))
    op.add_column(PIECES, _text("reason"))
    op.create_foreign_key(op.f("fk_import_pieces_part_id_import_parts"), PIECES, PARTS, ["part_id"], ["id"])
    op.create_index(op.f("ix_import_pieces_part_id"), PIECES, ["part_id"])
    _decision("'kept', 'refused', 'left_out'")
    op.create_check_constraint(
        op.f("ck_import_pieces_reason"),
        PIECES,
        "(decision IS NOT DISTINCT FROM 'left_out') = (reason IS NOT NULL)",
    )


def _decision(values: str) -> None:
    name = op.f("ck_import_pieces_decision")
    op.drop_constraint(name, PIECES)
    op.create_check_constraint(name, PIECES, f"decision IS NULL OR (decision IN ({values}) AND NOT left_out)")


def upgrade() -> None:
    _going()
    _parts()
    _of_a_part(
        THINGS,
        sa.Column("piece_ids", postgresql.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("becomes", postgresql.JSONB(), nullable=True),
        _text("why", nullable=False),
        _text("outcome", nullable=False),
        _check(THINGS, "outcome", "outcome IN ('proposed', 'skipped', 'left_out')"),
        _check(THINGS, "becomes", "becomes IS NOT NULL OR outcome = 'left_out'"),
        _check(THINGS, "pieces", "cardinality(piece_ids) > 0"),
    )
    _of_a_part(
        QUESTIONS,
        _text("title", nullable=False),
        sa.Column("options", postgresql.JSONB(), nullable=False),
        sa.Column("answer", sa.Integer(), nullable=True),
        _check(QUESTIONS, "answer", "answer >= 0"),
    )
    _pieces()
    op.add_column(WORK, sa.Column("import_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_handed_work_import_id_imports"), WORK, IMPORTS, ["import_id"], ["id"])
    protected = "".join(protect_user_rows(each) for each in (PARTS, THINGS, QUESTIONS))
    recorded = _recorded(f"{WAS_DECIDED}, reason") + record_changes(THINGS) + record_changes(QUESTIONS)
    run_sql_script(protected + recorded + EVENTS + _told("state", "deleted_at", "going", "stuck"))


def downgrade() -> None:
    run_sql_script(_recorded(WAS_DECIDED) + _told("state", "deleted_at"))
    op.drop_column(WORK, "import_id")
    op.drop_constraint(op.f("ck_import_pieces_reason"), PIECES)
    op.execute(f"UPDATE {PIECES} SET decision = NULL, decided_at = NULL WHERE decision = 'left_out'")
    _decision("'kept', 'refused'")
    for column in ("reason", "part_id"):
        op.drop_column(PIECES, column)
    op.add_column(PIECES, _text("part"))
    for table in (QUESTIONS, THINGS, PARTS):
        op.drop_table(table)
    for name in ("going", "stuck"):
        op.drop_constraint(op.f(f"ck_imports_{name}"), IMPORTS)
    for column in ("next_try_at", "go_tries", "stuck_why", "stuck", "go_run_id", "page", "going"):
        op.drop_column(IMPORTS, column)
