"""
Sources: the files you add, their text in segments, and what each led to

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0074"
down_revision: str | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCES, SEGMENTS, LINKS, READ = "sources", "source_segments", "source_links", "run_sources"
LANGUAGES = ("simple", "english", "french", "german", "spanish", "italian", "portuguese", "dutch")
SEARCHED = " || ".join(f"to_tsvector('{each}'::regconfig, label || ' ' || text)" for each in LANGUAGES)
EVENTS = """
    -- Sources aren't written by commands, so no change set tells the open apps: this event does
    CREATE FUNCTION jess_record_source_event() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE
        of_user uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.user_id ELSE NEW.user_id END;
    BEGIN
        INSERT INTO events (user_id, tx, tables)
            VALUES (of_user, pg_current_xact_id()::text::bigint, ARRAY['sources']);
        PERFORM pg_notify('jess_events', of_user::text);
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_record_source_event() FROM PUBLIC;
    CREATE TRIGGER record_event AFTER INSERT OR DELETE ON sources
        FOR EACH ROW EXECUTE FUNCTION jess_record_source_event();
    CREATE TRIGGER record_change_event AFTER UPDATE ON sources FOR EACH ROW
        WHEN ((OLD.state, OLD.failure, OLD.next_try_at) IS DISTINCT FROM (NEW.state, NEW.failure, NEW.next_try_at))
        EXECUTE FUNCTION jess_record_source_event();
"""
CAPTURE_SOURCES = "'typed', 'voice', 'pasted', 'picture', 'shared', 'mail'"
CONTENT = "text IS NOT NULL OR media_type IS NOT NULL OR source"
READ_ONCE = sa.schema.conv("uq_run_sources_once")
OLD_KEY = ["run_id", "item_id", "calendar_id", "event_id", "page", "connection_id", "thread_id"]
READ_KIND = (
    "(kind = 'item') = (item_id IS NOT NULL) AND (kind = 'event') = (event_id IS NOT NULL)"
    " AND (kind = 'event') = (calendar_id IS NOT NULL) AND (kind = 'page') = (page IS NOT NULL)"
    " AND (kind = 'thread') = (thread_id IS NOT NULL) AND (kind = 'thread') = (connection_id IS NOT NULL)"
)


def _check(table: str, name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=op.f(f"ck_{table}_{name}"))


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _sources() -> None:
    table = SOURCES
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), server_default="document", nullable=False),
        sa.Column("storage", sa.Text(), server_default="snapshot", nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=True),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("sha256", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("failure", sa.Text(), nullable=True),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_try_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heard", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        created_at_column(),
        _check(table, "kind", "kind IN ('document', 'photo', 'recording')"),
        _check(table, "storage", "storage IN ('snapshot', 'reference')"),
        _check(
            table,
            "kept",
            "CASE storage WHEN 'snapshot' THEN sha256 IS NOT NULL"
            " ELSE connection_id IS NOT NULL AND external_id IS NOT NULL END",
        ),
        _check(table, "sha256", "sha256 ~ '^[0-9a-f]{64}$'"),
        _check(table, "counts", "size_bytes >= 0 AND tries >= 0"),
        _check(table, "state", "state IN ('waiting', 'failed', 'to_check', 'ready', 'unreadable')"),
        _check(
            table,
            "why",
            "(failure IS NULL) = (why IS NULL) AND (state NOT IN ('failed', 'unreadable') OR failure IS NOT NULL)"
            " AND (state NOT IN ('waiting', 'ready') OR failure IS NULL)",
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["connections.id"], name=op.f(f"fk_{table}_connection_id_connections")
        ),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("user_id", "sha256", name=op.f(f"uq_{table}_user_id_sha256")),
        sa.UniqueConstraint("connection_id", "external_id", name=op.f(f"uq_{table}_connection_id_external_id")),
    )


def _segments() -> None:
    table = SEGMENTS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("start", sa.Integer(), nullable=False),
        sa.Column("end", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("classification", sa.Text(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("person_id", sa.Uuid(), nullable=True),
        sa.Column("search", postgresql.TSVECTOR(), sa.Computed(SEARCHED, persisted=True), nullable=False),
        _check(table, "span", '"start" >= 0 AND "end" > "start"'),
        _check(
            table,
            "classification",
            "classification IN ('nothing', 'fact', 'your_task', 'jess_task', 'you_promised', 'they_promised', 'offer',"
            " 'reference')",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name=op.f(f"fk_{table}_source_id_sources"), ondelete="CASCADE"
        ),
        item_fk(table, "project_id"),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], name=op.f(f"fk_{table}_person_id_people")),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("source_id", "position", name=op.f(f"uq_{table}_source_id_position")),
    )
    op.create_index("ix_source_segments_search", table, ["search"], postgresql_using="gin")
    for column in ("project_id", "person_id"):
        op.create_index(op.f(f"ix_{table}_{column}"), table, [column])


def _links() -> None:
    table = LINKS
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("segment_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("page", sa.Text(), nullable=True),
        sa.Column("relation", sa.Text(), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        created_at_column(),
        _check(table, "target", "num_nonnulls(item_id, page) = 1"),
        _check(table, "relation", "relation IN ('created', 'updated', 'evidence')"),
        sa.ForeignKeyConstraint(
            ["segment_id"],
            ["source_segments.id"],
            name=op.f(f"fk_{table}_segment_id_source_segments"),
            ondelete="CASCADE",
        ),
        item_fk(table),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint(
            "segment_id",
            "item_id",
            "page",
            "relation",
            name=op.f(f"uq_{table}_segment_id_item_id_page_relation"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(op.f(f"ix_{table}_item_id"), table, ["item_id"])


def _read_key(key: list[str]) -> None:
    op.drop_constraint(READ_ONCE, READ, type_="unique")
    op.create_unique_constraint(READ_ONCE, READ, key, postgresql_nulls_not_distinct=True)


def upgrade() -> None:
    _sources()
    _segments()
    _links()
    run_sql_script("".join(protect_user_rows(each) for each in (SOURCES, SEGMENTS, LINKS)) + record_changes(LINKS))
    run_sql_script(EVENTS)
    op.add_column("captures", sa.Column("source_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_captures_source_id_sources"), "captures", SOURCES, ["source_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index(op.f("ix_captures_source_id"), "captures", ["source_id"])
    _replace_check("captures", "source", f"source IN ({CAPTURE_SOURCES}, 'file')")
    _replace_check("captures", "content", f"{CONTENT} IN ('mail', 'file')")
    # What a run read of them
    op.add_column(READ, sa.Column("source_id", sa.Uuid(), nullable=True))
    op.add_column(READ, sa.Column("segment_id", sa.Uuid(), nullable=True))
    _replace_check(
        READ,
        "kind",
        f"{READ_KIND} AND (kind = 'source') = (source_id IS NOT NULL) AND (segment_id IS NULL OR kind = 'source')"
        " AND kind IN ('item', 'event', 'page', 'thread', 'source')",
    )
    _read_key([*OLD_KEY, "source_id", "segment_id"])


def downgrade() -> None:
    op.execute("DELETE FROM run_sources WHERE kind = 'source'")
    _read_key(OLD_KEY)
    _replace_check(READ, "kind", f"{READ_KIND} AND kind IN ('item', 'event', 'page', 'thread')")
    op.drop_column(READ, "segment_id")
    op.drop_column(READ, "source_id")
    op.execute("DELETE FROM captures WHERE source = 'file'")
    _replace_check("captures", "content", f"{CONTENT} = 'mail'")
    _replace_check("captures", "source", f"source IN ({CAPTURE_SOURCES})")
    op.drop_column("captures", "source_id")
    for table in (LINKS, SEGMENTS, SOURCES):
        op.drop_table(table)
    op.execute("DROP FUNCTION jess_record_source_event()")
