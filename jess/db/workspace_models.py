"""
Workspaces (tech §1.7): the files a task's runs work on, in a folder of `workspaces/` named by the row's id.

- `workspaces`: one for a task, or for a chat or a run about none. Bookkeeping: its files are no part of any undo.
- `workspace_rooms`: the disk you allowed beyond the usual, for one or for all of them.
- `code_hosts`: the services you let code reach (D167), beside those a key of yours is for.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class Workspace(Base):
    __tablename__ = "workspaces"
    __table_args__ = (
        UniqueConstraint("item_id"),
        UniqueConstraint("chat_id"),
        UniqueConstraint("run_id"),
        CheckConstraint("num_nonnulls(item_id, chat_id, run_id) = 1", name="owner"),
        CheckConstraint("size_bytes >= 0", name="size_bytes"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"))
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    # The first of the runs that go on from one another by your answers
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The runs that wrote in it: what they had read is read again by whoever reads its files (`run_sources`)
    writers: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default="{}")
    # Some of it may be someone else's words
    tainted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    size_bytes: Mapped[int] = mapped_column(BigInteger, server_default="0")
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = created_at_column()


class WorkspaceRoom(Base):
    __tablename__ = "workspace_rooms"
    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", postgresql_nulls_not_distinct=True),
        CheckConstraint("mb > 0", name="mb"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # None: all of them together. A plain id: the workspace goes without a command
    workspace_id: Mapped[UUID | None] = mapped_column(Uuid)
    mb: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_column()


class CodeHost(Base):
    __tablename__ = "code_hosts"
    __table_args__ = (UniqueConstraint("user_id", "host"), CheckConstraint("length(host) <= 260", name="host"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # With its port when it isn't 443
    host: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
