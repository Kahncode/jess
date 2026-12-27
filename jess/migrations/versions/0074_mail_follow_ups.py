"""
Following up on emails: the threads that wait for an answer, and the condition on one

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0074"
down_revision: str | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "mail_follows"
_CHECKS = {
    "thread": "length(thread_id) BETWEEN 1 AND 255",
    "address": "length(address) BETWEEN 1 AND 320",
    "label": "label IN ('manage', 'follow') AND (label IS NULL) = (labelled_at IS NULL)",
    "whom": "thread_id IS NOT NULL OR (address IS NOT NULL AND wait_id IS NOT NULL)",
}
_KINDS = "'items.status', 'time.passed', 'events.ended', 'events.changed'"
_EVENTS = (
    "WHEN kind IN ('events.ended', 'events.changed')"
    " THEN account_id IS NOT NULL AND calendar_id IS NOT NULL AND event_id IS NOT NULL"
)
_NONE = "account_id IS NULL AND calendar_id IS NULL AND event_id IS NULL"
_BEFORE = {"kind": f"kind IN ({_KINDS})", "event": f"CASE {_EVENTS} ELSE {_NONE} END"}
_AFTER = {
    "kind": f"kind IN ({_KINDS}, 'mail.replied')",
    "event": (
        f"CASE {_EVENTS} AND thread_id IS NULL"
        " WHEN kind = 'mail.replied'"
        " THEN account_id IS NOT NULL AND thread_id IS NOT NULL AND calendar_id IS NULL AND event_id IS NULL"
        f" ELSE {_NONE} AND thread_id IS NULL END"
    ),
}


def _columns() -> tuple[tuple[str, sa.Column], ...]:
    return (
        ("conditions", sa.Column("thread_id", sa.Text())),
        ("emails", sa.Column("asks", sa.Boolean())),
        ("sorted_emails", sa.Column("back_on", sa.Date())),
        ("capture_things", sa.Column("answers", sa.Boolean(), server_default="false", nullable=False)),
        ("mail_drafts", sa.Column("chase", sa.Boolean(), server_default="false", nullable=False)),
        ("mailboxes", sa.Column("asking_run_id", sa.Uuid())),
    )


def _replace_checks(checks: dict[str, str]) -> None:
    for name, check in checks.items():
        op.drop_constraint(op.f(f"ck_conditions_{name}"), "conditions", type_="check")
        op.create_check_constraint(op.f(f"ck_conditions_{name}"), "conditions", check)


def _moment(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    for table, column in _columns():
        op.add_column(table, column)
    _replace_checks(_AFTER)
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Text(), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("label", sa.Text(), nullable=True),
        _moment("labelled_at"),
        sa.Column("wait_id", sa.Uuid(), nullable=True),
        _moment("settled_for"),
        _moment("snoozed_until"),
        _moment("chased_at"),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("draft_id", sa.Uuid(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{TABLE}_{name}")) for name, check in _CHECKS.items()),
        user_fk(TABLE),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f(f"fk_{TABLE}_connection_id_connections"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("connection_id", "thread_id", name=op.f(f"uq_{TABLE}_connection_id_thread_id")),
        sa.UniqueConstraint("wait_id", name=op.f(f"uq_{TABLE}_wait_id")),
    )
    op.create_index(op.f(f"ix_{TABLE}_run_id"), TABLE, ["run_id"])
    run_sql_script(protect_user_rows(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
    _replace_checks(_BEFORE)
    for table, column in reversed(_columns()):
        op.drop_column(table, column.name)
