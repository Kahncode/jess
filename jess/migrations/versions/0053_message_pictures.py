"""
Pictures in a chat, kept with the message they came with

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "message_pictures"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("media_type LIKE 'image/%'", name=op.f(f"ck_{TABLE}_media_type")),
        sa.ForeignKeyConstraint(
            ["message_id"], ["messages.id"], name=op.f(f"fk_{TABLE}_message_id_messages"), ondelete="CASCADE"
        ),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
    )
    op.create_index(f"ix_{TABLE}_message_id", TABLE, ["message_id"])
    run_sql_script(protect_user_rows(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
