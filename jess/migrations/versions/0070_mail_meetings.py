"""
Meetings agreed by email

Revision ID: 0070
Revises: 0069
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0070"
down_revision: str | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "mail_meetings"
_CHECKS = {
    "state": "state IN ('proposed', 'to_read', 'settled', 'asking', 'asked', 'there', 'left', 'unread')",
    "thread": "length(thread_id) BETWEEN 1 AND 255",
    "title": "length(title) <= 200 AND length(place) <= 200",
    "minutes": "minutes BETWEEN 5 AND 1440",
    "unclear": "unclear <@ ARRAY['day', 'time', 'length', 'place']",
    "times": "(starts_at IS NULL) = (ends_at IS NULL) AND ends_at > starts_at",
}


def _texts(*names: str) -> list[sa.Column]:
    return [sa.Column(name, postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False) for name in names]


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.Text(), server_default="", nullable=False),
        sa.Column("place", sa.Text(), server_default="", nullable=False),
        sa.Column("day", sa.Date(), nullable=True),
        sa.Column("at_time", sa.Time(), nullable=True),
        sa.Column("zone", sa.Text(), nullable=True),
        sa.Column("minutes", sa.Integer(), nullable=True),
        *_texts("unclear", "people", "names"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_id", sa.Uuid(), nullable=True),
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
    )
    run_sql_script(protect_user_rows(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
