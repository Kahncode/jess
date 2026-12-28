"""
The MCP servers you connected (tech §5.2) and their tools, written by commands. Never a key or a token (tech §6.1).

- `mcp_servers`: one row per connection, in its space. Its secrets are the inventory's of the connection
  `shared.mcp_contract.mcp_connection` names.
- `mcp_tools`: each tool as you accepted it (`pin`), and as the server describes it now when that differs (`offered`).
  Runs get a tool only while the two agree.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

SERVER_CHECKS = {
    "name": "length(name) BETWEEN 1 AND 60",
    "address": "address LIKE 'https://%' AND length(address) <= 2048",
    "transport": "transport IN ('http', 'sse')",
    "way": "way IN ('open', 'registration', 'key', 'app')",
    "key": "key_header ~ '^[A-Za-z0-9-]{1,64}$' AND key_prefix ~ '^[A-Za-z ]{0,32}$'",
    "problem": "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'key_refused')",
    "broken_since": "broken_since IS NULL OR problem IS NOT NULL",
}
TOOL_CHECKS = {
    "name": "length(name) BETWEEN 1 AND 200",
    "action": "action ~ '^mcp\\.tool_[0-9a-f]{32}$'",
    # One never accepted is off, and what the server says of it now waits for your yes
    "accepted": (
        "(pin IS NULL) = (acts IS NULL) AND (pin IS NULL) = (deletes IS NULL)"
        " AND (pin IS NOT NULL OR (NOT is_on AND offered IS NOT NULL))"
    ),
    "deletes": "acts OR NOT deletes",
}


class ServerProblem(StrEnum):
    """Why a server can't be used. Stored: never rename one."""

    NOT_SIGNED_IN = "not_signed_in"
    SIGN_IN_ENDED = "sign_in_ended"
    CLIENT_REFUSED = "client_refused"
    KEY_REFUSED = "key_refused"


class McpServerRow(Base):
    __tablename__ = "mcp_servers"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in SERVER_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"), index=True)
    # As you call it
    name: Mapped[str] = mapped_column(Text)
    # Never changed: a key was given for this one
    address: Mapped[str] = mapped_column(Text)
    # What it speaks, once that was found out
    transport: Mapped[str | None] = mapped_column(Text)
    way: Mapped[str] = mapped_column(Text)
    # Where its key goes, when that is the way
    key_header: Mapped[str] = mapped_column(Text)
    key_prefix: Mapped[str] = mapped_column(Text)
    # You said that only you write in it: its answers don't taint a run
    only_you_write: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Why it can't be used; None: it works
    problem: Mapped[str | None] = mapped_column(Text)
    # Since when one that worked can't be used: what its card in the Inbox is about
    broken_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When its tools were first listed; None: not yet
    listed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class McpToolRow(Base):
    __tablename__ = "mcp_tools"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in TOOL_CHECKS.items()),
        UniqueConstraint("server_id", "name"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    server_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("mcp_servers.id"))
    name: Mapped[str] = mapped_column(Text)
    # What trust rules call it (`shared.tool_use.tool_action`)
    action: Mapped[str] = mapped_column(Text)
    # As you accepted it (`jess.commands.mcp.pins.Pin`); None: never yet
    pin: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Of the accepted one: it does something, and it may delete or change what is there
    acts: Mapped[bool | None] = mapped_column(Boolean)
    deletes: Mapped[bool | None] = mapped_column(Boolean)
    # As the server describes it now, when that isn't what you accepted
    offered: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # You let Jess use it
    is_on: Mapped[bool] = mapped_column(Boolean)
    # The server no longer has it
    gone: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()
