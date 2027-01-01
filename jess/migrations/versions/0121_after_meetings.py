"""
The notes of a meeting, gone through after it: looking for them, their source, and what of a service is only linked

Revision ID: 0121
Revises: 0120
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0121"
down_revision: str | None = "0120"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEARCHES, FOUND, WAITS, ROUTINES = "notes_searches", "found_notes", "notes_waits", "made_routines"
_KINDS = "'document', 'photo', 'recording', 'thread'"
_ADDED = "'typed', 'voice', 'pasted', 'picture', 'shared', 'mail', 'file'"
_OUTSIDE = "'pasted', 'picture', 'shared', 'mail', 'file'"
_CONTENT = "text IS NOT NULL OR media_type IS NOT NULL OR source IN ('mail', 'file'{more})"
_EVENT = (
    "event IN ('new_mail', 'file_added', 'meeting_ended', 'condition')"
    " AND (event IS NOT NULL OR num_nonnulls(event_who, event_project_id) = 0)"
)
_CONDITION = " AND (event = 'condition') = (event_condition IS NOT NULL)"
_CALENDAR = " AND (event_calendar_id IS NULL OR event IS NOT DISTINCT FROM 'meeting_ended')"


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _checks(more: str) -> None:
    _replace_check("sources", "kind", f"kind IN ({_KINDS}{more})")
    _replace_check("captures", "source", f"source IN ({_ADDED}{more})")
    _replace_check("captures", "content", _CONTENT.format(more=more))
    _replace_check("proposal_answers", "source", f"source IN ({_OUTSIDE}{more})")


def _time(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _searches() -> None:
    table = SEARCHES
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        _text("key"),
        _text("title"),
        _time("starts_at", nullable=False),
        _time("ends_at", nullable=False),
        sa.Column("servers", postgresql.ARRAY(sa.Uuid()), nullable=False),
        _text("state"),
        _time("next_look_at"),
        _time("first_found_at"),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        _time("told_at"),
        created_at_column(),
        sa.CheckConstraint("state IN ('looking', 'found', 'none')", name=op.f(f"ck_{table}_state")),
        sa.CheckConstraint("(state = 'looking') = (next_look_at IS NOT NULL)", name=op.f(f"ck_{table}_next")),
        sa.CheckConstraint("starts_at <= ends_at", name=op.f(f"ck_{table}_times")),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name=op.f(f"fk_{table}_source_id_sources"), ondelete="SET NULL"
        ),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("user_id", "key", name=op.f(f"uq_{table}_user_id_key")),
    )
    op.create_index(op.f(f"ix_{table}_source_id"), table, ["source_id"])


def _found() -> None:
    table = FOUND
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("search_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        _text("external_id"),
        _text("name"),
        _text("link", nullable=True),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("characters", sa.Integer(), nullable=False),
        _text("text", nullable=True),
        sa.CheckConstraint("characters > 0", name=op.f(f"ck_{table}_characters")),
        sa.ForeignKeyConstraint(
            ["search_id"], [f"{SEARCHES}.id"], name=op.f(f"fk_{table}_search_id_{SEARCHES}"), ondelete="CASCADE"
        ),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("search_id", "connection_id", name=op.f(f"uq_{table}_search_id_connection_id")),
    )


def _waits() -> None:
    table = WAITS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("search_id", sa.Uuid(), nullable=False),
        sa.Column("server_id", sa.Uuid(), nullable=False),
        _time("until", nullable=False),
        sa.ForeignKeyConstraint(
            ["search_id"], [f"{SEARCHES}.id"], name=op.f(f"fk_{table}_search_id_{SEARCHES}"), ondelete="CASCADE"
        ),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("search_id", "server_id", name=op.f(f"uq_{table}_search_id_server_id")),
    )


def upgrade() -> None:
    _checks(", 'meeting'")
    op.add_column("sources", _text("link", nullable=True))
    op.add_column("mcp_servers", sa.Column("links_only", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column(ROUTINES, sa.Column("event_calendar_id", sa.Uuid(), nullable=True))
    _replace_check(ROUTINES, "event", _EVENT + _CALENDAR + _CONDITION)
    _searches()
    _found()
    _waits()
    run_sql_script("".join(protect_user_rows(each) for each in (SEARCHES, FOUND, WAITS)))


def _outside_commands(table: str, statement: str) -> None:
    """The table's trigger refuses a write outside a command."""
    op.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
    op.execute(statement)
    op.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")


def downgrade() -> None:
    op.drop_table(WAITS)
    op.drop_table(FOUND)
    op.drop_table(SEARCHES)
    _replace_check(ROUTINES, "event", _EVENT + _CONDITION)
    op.drop_column(ROUTINES, "event_calendar_id")
    op.drop_column("mcp_servers", "links_only")
    _outside_commands("proposal_answers", "DELETE FROM proposal_answers WHERE source = 'meeting'")
    _outside_commands("source_links", "DELETE FROM sources WHERE kind = 'meeting'")
    op.execute("DELETE FROM captures WHERE source = 'meeting'")
    op.drop_column("sources", "link")
    _checks("")
