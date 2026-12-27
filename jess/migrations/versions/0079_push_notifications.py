"""
The devices that take notifications, and what waits to reach one

Revision ID: 0079
Revises: 0078
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0079"
down_revision: str | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEVICES, MESSAGES = "push_subscriptions", "push_messages"


def upgrade() -> None:
    op.create_table(
        DEVICES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.Text(), nullable=False),
        sa.Column("auth", sa.Text(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        created_at_column(),
        user_fk(DEVICES),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"], name=op.f(f"fk_{DEVICES}_session_id_sessions"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{DEVICES}")),
        sa.UniqueConstraint("session_id", name=op.f(f"uq_{DEVICES}_session_id")),
        sa.UniqueConstraint("user_id", "endpoint", name=op.f(f"uq_{DEVICES}_user_id_endpoint")),
    )
    op.create_table(
        MESSAGES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tries", sa.Integer(), server_default=sa.text("0"), nullable=False),
        created_at_column(),
        sa.CheckConstraint("tries >= 0", name=op.f(f"ck_{MESSAGES}_tries")),
        user_fk(MESSAGES),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            [f"{DEVICES}.id"],
            name=op.f(f"fk_{MESSAGES}_subscription_id_{DEVICES}"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{MESSAGES}")),
    )
    op.create_index(op.f(f"ix_{MESSAGES}_subscription_id"), MESSAGES, ["subscription_id"])
    run_sql_script(protect_user_rows(DEVICES) + protect_user_rows(MESSAGES))


def downgrade() -> None:
    op.drop_table(MESSAGES)
    op.drop_table(DEVICES)
