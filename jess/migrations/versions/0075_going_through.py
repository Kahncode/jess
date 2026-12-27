"""
Going through a thread or a document: its topics, and the one card of what was found

Revision ID: 0075
Revises: 0074
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCES, SEGMENTS, REVIEWS, THINGS = "sources", "source_segments", "source_reviews", "capture_things"
KINDS = "'document', 'photo', 'recording'"
OUTCOMES = "'added', 'matched', 'asked', 'proposed', 'skipped', 'nothing', 'unsorted'"
ANSWERS = "proposal_answers"
FROM, KINDS_ADDED = "'pasted', 'picture', 'shared', 'mail'", "'task', 'project', 'waiting', 'someday', 'note'"
WITHOUT_ITEM = "'proposed', 'skipped', 'nothing'"
EVENTS = """
    CREATE TRIGGER record_event AFTER INSERT ON source_reviews
        FOR EACH ROW EXECUTE FUNCTION jess_record_source_event();
    CREATE TRIGGER record_change_event AFTER UPDATE ON source_reviews FOR EACH ROW
        WHEN ((OLD.state, OLD.failure, OLD.next_try_at) IS DISTINCT FROM (NEW.state, NEW.failure, NEW.next_try_at))
        EXECUTE FUNCTION jess_record_source_event();
"""


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _segment_keys(ondelete: str | None) -> None:
    for column, table in (("project_id", "items"), ("person_id", "people")):
        name = op.f(f"fk_{SEGMENTS}_{column}_{table}")
        op.drop_constraint(name, SEGMENTS, type_="foreignkey")
        op.create_foreign_key(name, SEGMENTS, table, [column], ["id"], ondelete=ondelete)


def _reviews() -> None:
    checks = {
        "state": "state IN ('waiting', 'failed', 'done')",
        "why": "(state = 'failed') = (failure IS NOT NULL) AND (failure IS NULL) = (why IS NULL)",
        "tries": "tries >= 0",
    }
    op.create_table(
        REVIEWS,
        sa.Column("source_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("capture_id", sa.Uuid(), nullable=True),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("emails", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("labelled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("again_labelled", sa.Boolean(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(rule, name=op.f(f"ck_{REVIEWS}_{name}")) for name, rule in checks.items()),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name=op.f(f"fk_{REVIEWS}_source_id_sources"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["capture_id"], ["captures.id"], name=op.f(f"fk_{REVIEWS}_capture_id_captures"), ondelete="SET NULL"
        ),
        user_fk(REVIEWS),
        sa.PrimaryKeyConstraint("source_id", name=op.f(f"pk_{REVIEWS}")),
    )
    op.create_index(op.f(f"ix_{REVIEWS}_capture_id"), REVIEWS, ["capture_id"])
    run_sql_script(protect_user_rows(REVIEWS) + EVENTS)


def upgrade() -> None:
    _replace_check(SOURCES, "kind", f"kind IN ({KINDS}, 'thread')")
    op.drop_constraint(op.f(f"fk_{SOURCES}_connection_id_connections"), SOURCES, type_="foreignkey")
    op.add_column(SEGMENTS, sa.Column("part", sa.Text(), nullable=True))
    op.add_column(SEGMENTS, sa.Column("digest", sa.Text(), nullable=True))
    op.create_check_constraint(op.f(f"ck_{SEGMENTS}_linked"), SEGMENTS, "(part IS NULL) = (digest IS NULL)")
    _segment_keys("SET NULL")
    _reviews()
    _replace_check(THINGS, "outcome", f"outcome IN ({OUTCOMES}, 'remembered')")
    _replace_check(THINGS, "item", f"(outcome IN ({WITHOUT_ITEM}, 'remembered')) = (item_id IS NULL)")
    _replace_check(ANSWERS, "source", f"source IN ({FROM}, 'file')")
    _replace_check(ANSWERS, "kind", f"kind IN ({KINDS_ADDED}, 'fact', 'update')")


def _outside_commands(table: str, statement: str) -> None:
    """The table's trigger refuses a write outside a command."""
    op.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
    op.execute(statement)
    op.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")


def downgrade() -> None:
    _outside_commands(ANSWERS, f"DELETE FROM {ANSWERS} WHERE source = 'file' OR kind IN ('fact', 'update')")
    _replace_check(ANSWERS, "source", f"source IN ({FROM})")
    _replace_check(ANSWERS, "kind", f"kind IN ({KINDS_ADDED})")
    _outside_commands(THINGS, f"UPDATE {THINGS} SET outcome = 'nothing' WHERE outcome = 'remembered'")
    _replace_check(THINGS, "outcome", f"outcome IN ({OUTCOMES})")
    _replace_check(THINGS, "item", f"(outcome IN ({WITHOUT_ITEM})) = (item_id IS NULL)")
    op.drop_table(REVIEWS)
    _segment_keys(None)
    # What is linked to a thread goes with it
    _outside_commands("source_links", f"DELETE FROM {SOURCES} WHERE kind = 'thread'")
    op.drop_constraint(op.f(f"ck_{SEGMENTS}_linked"), SEGMENTS, type_="check")
    op.drop_column(SEGMENTS, "digest")
    op.drop_column(SEGMENTS, "part")
    op.create_foreign_key(
        op.f(f"fk_{SOURCES}_connection_id_connections"), SOURCES, "connections", ["connection_id"], ["id"]
    )
    _replace_check(SOURCES, "kind", f"kind IN ({KINDS})")
