"""
What Jess sees in an account's Drive, and the files of it a run read

Revision ID: 0103
Revises: 0102
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0103"
down_revision: str | None = "0102"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BEFORE = (
    "'calendars_list', 'events_read', 'jess_calendar', 'own_events_write', 'contacts_read',"
    " 'mail_read', 'mail_labels', 'mail_drafts', 'mail_send', 'mail_organize'"
)
_DRIVE = "'drive_files', 'drive_meet', 'drive_read', 'drive_write'"
_CHOICE = "drive_sees IN ('made', 'meet', 'folders', 'all') AND (NOT drive_write OR drive_sees IN ('folders', 'all'))"
_FOLDERS = "cardinality(drive_folders) <= 50 AND array_position(drive_folders, NULL) IS NULL"
_KINDS = "'item', 'event', 'page', 'thread', 'source', 'server'"
_READ = (
    "(kind = 'item') = (item_id IS NOT NULL) AND (kind = 'event') = (event_id IS NOT NULL)"
    " AND (kind = 'event') = (calendar_id IS NOT NULL)"
    " AND (kind = 'page') = (page IS NOT NULL) AND (kind = 'thread') = (thread_id IS NOT NULL)"
    " AND (kind IN ({connected})) = (connection_id IS NOT NULL) AND (kind = 'source') = (source_id IS NOT NULL)"
    " AND (segment_id IS NULL OR kind = 'source'){file} AND kind IN ({kinds})"
)
_ONCE = ["run_id", "item_id", "calendar_id", "event_id", "page", "connection_id", "thread_id"]
_PASSAGE = ["source_id", "segment_id"]


def _replace(table: str, name: str, check: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, check)


def _read_once(*columns: str) -> None:
    op.drop_constraint(op.f("uq_run_sources_once"), "run_sources", type_="unique")
    op.create_unique_constraint(
        op.f("uq_run_sources_once"), "run_sources", [*_ONCE, *columns], postgresql_nulls_not_distinct=True
    )


def upgrade() -> None:
    _replace("connections", "granted", f"granted <@ ARRAY[{_BEFORE}, {_DRIVE}]")
    op.add_column("connections", sa.Column("drive_sees", sa.Text(), server_default="made", nullable=False))
    op.add_column("connections", sa.Column("drive_write", sa.Boolean(), server_default="false", nullable=False))
    folders = sa.Column("drive_folders", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False)
    op.add_column("connections", folders)
    op.create_check_constraint(op.f("ck_connections_drive"), "connections", _CHOICE)
    op.create_check_constraint(op.f("ck_connections_drive_folders"), "connections", _FOLDERS)
    op.add_column("run_sources", sa.Column("file_id", sa.Text(), nullable=True))
    file = " AND (kind = 'file') = (file_id IS NOT NULL)"
    connected = "'thread', 'server', 'file'"
    _replace("run_sources", "kind", _READ.format(connected=connected, file=file, kinds=f"{_KINDS}, 'file'"))
    _read_once(*_PASSAGE, "file_id")


def downgrade() -> None:
    op.execute("DELETE FROM run_sources WHERE kind = 'file'")
    _read_once(*_PASSAGE)
    _replace("run_sources", "kind", _READ.format(connected="'thread', 'server'", file="", kinds=_KINDS))
    op.drop_column("run_sources", "file_id")
    for name in ("drive_folders", "drive"):
        op.drop_constraint(op.f(f"ck_connections_{name}"), "connections", type_="check")
    for name in ("drive_folders", "drive_write", "drive_sees"):
        op.drop_column("connections", name)
    # What was granted for Drive means nothing to the release before
    op.execute("ALTER TABLE connections DISABLE TRIGGER record_change")
    kept = f"ARRAY(SELECT each FROM unnest(granted) each WHERE each NOT IN ({_DRIVE}))"
    op.execute(f"UPDATE connections SET granted = {kept}")
    op.execute("ALTER TABLE connections ENABLE TRIGGER record_change")
    _replace("connections", "granted", f"granted <@ ARRAY[{_BEFORE}]")
