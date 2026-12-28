"""
Workspaces: a task's files and those kept with it, the room you allow, the services code may reach, what ran printed

Revision ID: 0092
Revises: 0091
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0092"
down_revision: str | None = "0091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SPACES, ROOMS, HOSTS, KEPT = "workspaces", "workspace_rooms", "code_hosts", "kept_files"


def _owner(column: str, table: str, ondelete: str | None = None, of: str = SPACES) -> sa.ForeignKeyConstraint:
    name = op.f(f"fk_{of}_{column}_{table}")
    return sa.ForeignKeyConstraint([column], [f"{table}.id"], name=name, ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        SPACES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *(sa.Column(name, sa.Uuid(), nullable=True) for name in ("item_id", "chat_id", "run_id")),
        sa.Column("writers", postgresql.ARRAY(sa.Uuid()), server_default="{}", nullable=False),
        sa.Column("tainted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), server_default="0", nullable=False),
        created_at_column("used_at"),
        created_at_column(),
        sa.CheckConstraint("num_nonnulls(item_id, chat_id, run_id) = 1", name=op.f(f"ck_{SPACES}_owner")),
        sa.CheckConstraint("size_bytes >= 0", name=op.f(f"ck_{SPACES}_size_bytes")),
        _owner("item_id", "items", "CASCADE"),
        _owner("chat_id", "chats", "CASCADE"),
        _owner("run_id", "runs"),
        user_fk(SPACES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{SPACES}")),
        *(sa.UniqueConstraint(name, name=op.f(f"uq_{SPACES}_{name}")) for name in ("item_id", "chat_id", "run_id")),
    )
    op.create_table(
        ROOMS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("mb", sa.Integer(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("mb > 0", name=op.f(f"ck_{ROOMS}_mb")),
        user_fk(ROOMS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{ROOMS}")),
        sa.UniqueConstraint(
            "user_id",
            "workspace_id",
            name=op.f(f"uq_{ROOMS}_user_id_workspace_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        HOSTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("host", sa.Text(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("length(host) <= 260", name=op.f(f"ck_{HOSTS}_host")),
        user_fk(HOSTS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{HOSTS}")),
        sa.UniqueConstraint("user_id", "host", name=op.f(f"uq_{HOSTS}_user_id_host")),
    )
    op.create_table(
        KEPT,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        created_at_column(),
        _owner("source_id", "sources", "CASCADE", KEPT),
        _owner("item_id", "items", "CASCADE", KEPT),
        user_fk(KEPT),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{KEPT}")),
        sa.UniqueConstraint("source_id", "item_id", name=op.f(f"uq_{KEPT}_source_id_item_id")),
    )
    op.create_index(op.f(f"ix_{KEPT}_item_id"), KEPT, ["item_id"])
    run_sql_script("".join(protect_user_rows(each) for each in (SPACES, ROOMS, HOSTS, KEPT)))
    run_sql_script(record_changes(ROOMS) + record_changes(HOSTS))
    op.add_column("tool_calls", sa.Column("output", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("tool_calls", "output")
    for table in (KEPT, HOSTS, ROOMS, SPACES):
        op.drop_table(table)
