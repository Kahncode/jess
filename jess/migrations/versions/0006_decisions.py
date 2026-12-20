"""
Decision cards: template, payload, the matter they are about, decide-by, expiry, answer and state

Under row-level security and recorded by the command layer, so an answer is undone with what it did.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECKS = {
    "template": "template IN ('choose', 'approve', 'confirm', 'fill_in')",
    "state": "state IN ('open', 'answered', 'dismissed', 'expired')",
    "kind": "kind ~ '^[a-z][a-z0-9_.]{0,79}$'",
    "matter": "length(matter_key) BETWEEN 1 AND 200 AND length(material) <= 200",
    "action": "(template = 'approve') = (action IS NOT NULL)",
    "approval_expires": "template <> 'approve' OR expires_at IS NOT NULL",
    "answered": "(state = 'answered') <= (answer IS NOT NULL AND answered_at IS NOT NULL)",
    "open": "state <> 'open' OR (answer IS NULL AND answered_at IS NULL)",
    "version": "version >= 1",
}


def upgrade() -> None:
    op.create_table(
        "decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("template", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("action", JSONB(), nullable=True),
        sa.Column("matter_key", sa.Text(), nullable=False),
        sa.Column("material", sa.Text(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("decide_by", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("answer", JSONB(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_decisions_{name}")) for name, check in CHECKS.items()),
        item_fk("decisions"),
        user_fk("decisions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
    )
    op.create_index(op.f("ix_decisions_item_id"), "decisions", ["item_id"])
    op.create_index("ix_decisions_user_id_matter_key_created_at", "decisions", ["user_id", "matter_key", "created_at"])
    op.create_index(
        "uq_decisions_open_matter",
        "decisions",
        ["user_id", "matter_key"],
        unique=True,
        postgresql_where=sa.text("state = 'open'"),
    )
    run_sql_script(protect_user_rows("decisions") + record_changes("decisions"))


def downgrade() -> None:
    op.drop_table("decisions")
