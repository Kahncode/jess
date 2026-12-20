"""
Items, with every facet, their links, waits, labels, update log and body revisions

The rules spanning rows are constraint triggers (`sql/0004_items.sql`), deferred to the end of each command. The app
account can't change an item's origin, nor update or delete a row of the update log, `item_events`, which commands
don't record: it is history, as Activity is.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20
"""

from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RULES = Path(__file__).parents[1] / "sql" / "0004_items.sql"
RECORDED = ("items", "item_links", "waiting_on", "labels", "item_labels", "body_revisions")
# Every column of items but its origin and creation
UPDATABLE = (
    "id, user_id, space_id, parent_id, title, body, body_revision_id, preset, state, status, priority, owner,"
    " done_kind, due, estimate_min, mode, place_id, splittable, fixed, time_box_start, time_box_end, review_rhythm,"
    " jess_paused, done_at, drop_id, status_before_drop"
)
ITEM_CHECKS = {
    "parent": "parent_id <> id",
    "title": "title = btrim(title) AND length(title) BETWEEN 1 AND 500",
    "body": "length(body) <= 100000",
    "preset": "preset IN ('task', 'project', 'goal', 'objective')",
    "state": "state IN ('candidate', 'active')",
    "status": "status IN ('not_started', 'planned', 'in_progress', 'waiting', 'done', 'paused', 'dropped')",
    "priority": "priority IN ('urgent', 'high', 'medium', 'low')",
    "owner": "owner IN ('you', 'jess', 'together')",
    "done_kind": "done_kind IN ('finite', 'ongoing')",
    "estimate_min": "estimate_min BETWEEN 1 AND 100000",
    "mode": "mode IN ('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')",
    "time_box": "(time_box_start IS NULL) = (time_box_end IS NULL) AND time_box_start <= time_box_end",
    "review_rhythm": "review_rhythm IN ('weekly', 'monthly', 'quarterly', 'yearly')",
    "origin_kind": "origin_kind IN ('you', 'jess_breakdown', 'extracted', 'import')",
    "extracted_is_tainted": "origin_kind <> 'extracted' OR tainted",
    "candidate": "state = 'active' OR priority IS NULL",
    "done_at": "status <> 'done' OR done_at IS NOT NULL",
    "dropped": "(status = 'dropped') = (drop_id IS NOT NULL) AND (drop_id IS NULL) = (status_before_drop IS NULL)"
    " AND status_before_drop <> 'dropped'",
}


def _text(name: str, *, nullable: bool = False, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.Text(), server_default=default, nullable=nullable)


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.text("false"), nullable=False)


def _create_items() -> None:
    op.create_table(
        "items",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        _text("title"),
        _text("body", default=""),
        sa.Column("body_revision_id", sa.Uuid(), nullable=True),
        _text("preset"),
        _text("state", default="active"),
        _text("status", default="not_started"),
        _text("priority", nullable=True),
        _text("owner", default="you"),
        _text("done_kind"),
        sa.Column("due", sa.Date(), nullable=True),
        sa.Column("estimate_min", sa.Integer(), nullable=True),
        _text("mode", nullable=True),
        sa.Column("place_id", sa.Uuid(), nullable=True),
        _flag("splittable"),
        _flag("fixed"),
        sa.Column("time_box_start", sa.Date(), nullable=True),
        sa.Column("time_box_end", sa.Date(), nullable=True),
        _text("review_rhythm", nullable=True),
        _flag("jess_paused"),
        _text("origin_kind"),
        sa.Column("origin_ref", sa.Uuid(), nullable=True),
        _flag("tainted"),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("drop_id", sa.Uuid(), nullable=True),
        _text("status_before_drop", nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_items_{name}")) for name, check in ITEM_CHECKS.items()),
        sa.ForeignKeyConstraint(
            ["parent_id", "space_id"],
            ["items.id", "items.space_id"],
            name=op.f("fk_items_parent_id_items"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f("fk_items_space_id_spaces")),
        user_fk("items"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_items")),
        sa.UniqueConstraint("id", "space_id", name=op.f("uq_items_id_space_id")),
    )
    op.create_index("ix_items_drop_id", "items", ["drop_id"])
    op.create_index(op.f("ix_items_parent_id"), "items", ["parent_id"])
    op.create_index("ix_items_user_id_space_id", "items", ["user_id", "space_id"])


def _create_links_and_waits() -> None:
    op.create_table(
        "item_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        _text("kind"),
        sa.Column("from_item_id", sa.Uuid(), nullable=False),
        sa.Column("to_item_id", sa.Uuid(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("kind IN ('blocks', 'serves')", name=op.f("ck_item_links_kind")),
        sa.CheckConstraint("from_item_id <> to_item_id", name=op.f("ck_item_links_not_itself")),
        item_fk("item_links", "from_item_id"),
        item_fk("item_links", "to_item_id"),
        user_fk("item_links"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_links")),
        sa.UniqueConstraint(
            "kind", "from_item_id", "to_item_id", name=op.f("uq_item_links_kind_from_item_id_to_item_id")
        ),
    )
    op.create_index(op.f("ix_item_links_to_item_id"), "item_links", ["to_item_id"])
    op.create_table(
        "waiting_on",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        _text("who"),
        _text("what"),
        sa.Column("chase_on", sa.Date(), nullable=False),
        created_at_column("opened_at"),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("what = btrim(what) AND length(what) BETWEEN 1 AND 500", name=op.f("ck_waiting_on_what")),
        sa.CheckConstraint("who = btrim(who) AND length(who) BETWEEN 1 AND 200", name=op.f("ck_waiting_on_who")),
        item_fk("waiting_on"),
        user_fk("waiting_on"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_waiting_on")),
    )
    op.create_index(op.f("ix_waiting_on_item_id"), "waiting_on", ["item_id"])
    op.create_index(
        "uq_waiting_on_open_item_id",
        "waiting_on",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )


def _create_labels() -> None:
    op.create_table(
        "labels",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        _text("name"),
        _text("state", default="in_use"),
        created_at_column(),
        sa.CheckConstraint("state IN ('in_use', 'suggested', 'declined')", name=op.f("ck_labels_state")),
        sa.CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 40", name=op.f("ck_labels_name")),
        user_fk("labels"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_labels")),
    )
    op.create_index(
        "uq_labels_user_id_lower_name", "labels", ["user_id", sa.literal_column("lower(name)")], unique=True
    )
    op.create_table(
        "item_labels",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("label_id", sa.Uuid(), nullable=False),
        item_fk("item_labels"),
        sa.ForeignKeyConstraint(["label_id"], ["labels.id"], name=op.f("fk_item_labels_label_id_labels")),
        user_fk("item_labels"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_labels")),
        sa.UniqueConstraint("item_id", "label_id", name=op.f("uq_item_labels_item_id_label_id")),
    )
    op.create_index(op.f("ix_item_labels_label_id"), "item_labels", ["label_id"])


def _create_history() -> None:
    op.create_table(
        "item_events",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        _text("kind"),
        _text("actor"),
        sa.Column("change_set_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        _text("from_status", nullable=True),
        _text("to_status", nullable=True),
        _text("text", nullable=True),
        created_at_column(),
        sa.CheckConstraint(
            "CASE WHEN kind = 'status' THEN to_status IS NOT NULL AND text IS NULL ELSE from_status IS NULL"
            " AND to_status IS NULL AND length(text) BETWEEN 1 AND 10000 END",
            name=op.f("ck_item_events_values"),
        ),
        sa.CheckConstraint("actor IN ('you', 'jess', 'system')", name=op.f("ck_item_events_actor")),
        sa.CheckConstraint("kind IN ('status', 'note', 'comment')", name=op.f("ck_item_events_kind")),
        user_fk("item_events"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_item_events")),
    )
    op.create_index("ix_item_events_item_id_id", "item_events", ["item_id", "id"])
    op.create_table(
        "body_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        _text("body"),
        created_at_column(),
        sa.CheckConstraint("length(body) <= 100000", name=op.f("ck_body_revisions_body")),
        item_fk("body_revisions"),
        user_fk("body_revisions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_body_revisions")),
    )
    op.create_index(op.f("ix_body_revisions_item_id"), "body_revisions", ["item_id"])
    op.create_foreign_key(
        op.f("fk_items_body_revision_id_body_revisions"),
        "items",
        "body_revisions",
        ["body_revision_id"],
        ["id"],
        initially="DEFERRED",
        deferrable=True,
    )


def upgrade() -> None:
    _create_items()
    _create_links_and_waits()
    _create_labels()
    _create_history()
    run_sql_script(RULES.read_text(encoding="utf-8"))
    tables = (*RECORDED, "item_events")
    script = "".join(protect_user_rows(table) for table in tables)
    script += "".join(record_changes(table) for table in RECORDED)
    # An item's origin never changes, and the update log is append-only
    script += f"REVOKE UPDATE ON items FROM {APP_ROLE}; GRANT UPDATE ({UPDATABLE}) ON items TO {APP_ROLE};"
    script += f"REVOKE UPDATE, DELETE ON item_events FROM {APP_ROLE};"
    run_sql_script(script)


def downgrade() -> None:
    op.drop_constraint(op.f("fk_items_body_revision_id_body_revisions"), "items", type_="foreignkey")
    for table in ("body_revisions", "item_events", "item_labels", "labels", "waiting_on", "item_links", "items"):
        op.drop_table(table)
    run_sql_script("""
        DROP FUNCTION jess_log_status();
        DROP FUNCTION jess_check_blocks();
        DROP FUNCTION jess_check_wait_row();
        DROP FUNCTION jess_check_item();
        DROP FUNCTION jess_check_wait(uuid);
        DROP FUNCTION jess_lock_item_tree();
    """)
