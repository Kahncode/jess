"""
The MCP servers you connected (tech §5.2) and their tools, written by commands. Never a key or a token (tech §6.1).

- `mcp_servers`: one row per connection, in its space. Its secrets are the inventory's of the connection
  `shared.mcp_contract.mcp_connection` names.
- `mcp_packages`: what is run for one that runs in the sandbox: its package at the version you accepted, its environment,
  and the hosts it may reach.
- `mcp_apis`: for an API connected from its description (tech §5.8): where that was read, what waits for your yes, and
  what you accepted. Its operations are its tools.
- `mcp_tools`: each tool as you accepted it (`pin`), and as the server describes it now when that differs (`offered`).
  Runs get a tool only while the two agree.
- `found_connections`: what you asked to connect, and what Jess found of it, before there is a
  server. No command writes it: nothing changed yet.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid, false
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

SERVER_CHECKS = {
    "name": "length(name) BETWEEN 1 AND 60",
    "address": "(address IS NULL) = (way = 'local' OR transport IS NOT DISTINCT FROM 'api') AND address LIKE 'https://%' AND length(address) <= 2048",
    "transport": (
        "transport IS NULL OR (transport IN ('http', 'sse') AND way <> 'local')"
        " OR (transport = 'api' AND way IN ('open', 'key'))"
    ),
    "way": "way IN ('open', 'registration', 'key', 'app', 'local')",
    "key": "key_header ~ '^[A-Za-z0-9-]{1,64}$' AND key_prefix ~ '^[A-Za-z ]{0,32}$'",
    "problem": "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'key_refused', 'not_accepted')",
    "broken_since": "broken_since IS NULL OR problem IS NOT NULL",
}
PACKAGE_CHECKS = {
    "ecosystem": "ecosystem IN ('python', 'node')",
    "name": "length(name) BETWEEN 1 AND 214 AND length(asked) BETWEEN 1 AND 300",
    "accepted": "(version IS NULL) = (lock IS NULL)",
    "offered": "(offered_version IS NULL) = (offered_lock IS NULL)",
    "lists": "cardinality(arguments) <= 50 AND cardinality(keys) <= 5 AND cardinality(hosts) <= 20",
}
API_CHECKS = {
    "address": "address LIKE 'http%' AND length(address) <= 2048",
    "hosts": "cardinality(hosts) <= 20",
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
    "searches": "NOT searches OR NOT acts",
}
FOUND_CHECKS = {
    "asked": "length(asked) BETWEEN 1 AND 2000",
    "state": "state IN ('looking', 'found', 'nothing', 'connected')",
    "found": "found IS NOT NULL OR state IN ('looking', 'nothing')",
    "why": "(state = 'nothing') = (why IS NOT NULL)",
    "connected": "state <> 'connected' OR server_id IS NOT NULL",
}


class ServerProblem(StrEnum):
    """Why a server can't be used. Stored: never rename one."""

    NOT_SIGNED_IN = "not_signed_in"
    SIGN_IN_ENDED = "sign_in_ended"
    CLIENT_REFUSED = "client_refused"
    KEY_REFUSED = "key_refused"
    # It runs in the sandbox, and you haven't said yes to what it runs
    NOT_ACCEPTED = "not_accepted"


class McpServerRow(Base):
    __tablename__ = "mcp_servers"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in SERVER_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"), index=True)
    # As you call it
    name: Mapped[str] = mapped_column(Text)
    # Never changed: a key was given for this one. None: it runs in the sandbox (`McpPackageRow`),
    # or is an API (`McpApiRow`)
    address: Mapped[str | None] = mapped_column(Text)
    # What it speaks on the web, once that was found out. `api`: it is one, and speaks no MCP
    transport: Mapped[str | None] = mapped_column(Text)
    way: Mapped[str] = mapped_column(Text)
    # Where its key goes, when that is the way
    key_header: Mapped[str] = mapped_column(Text)
    key_prefix: Mapped[str] = mapped_column(Text)
    # You said that only you write in it: its answers don't taint a run
    only_you_write: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Of what Jess goes through in it, such as a meeting's notes: only a link is kept, not a copy (tech §5.2)
    links_only: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Why it can't be used; None: it works
    problem: Mapped[str | None] = mapped_column(Text)
    # Since when one that worked can't be used: what its card in the Inbox is about
    broken_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When its tools were first listed; None: not yet
    listed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class McpPackageRow(Base):
    """What Jess runs in the sandbox for a server of yours. No key: the names of those it needs."""

    __tablename__ = "mcp_packages"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in PACKAGE_CHECKS.items())

    server_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("mcp_servers.id"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    ecosystem: Mapped[str] = mapped_column(Text)
    # As its index names it, and as your configuration asks for it, with a version if it named one
    name: Mapped[str] = mapped_column(Text)
    asked: Mapped[str] = mapped_column(Text)
    # The one of its programs to start; None: the one it is named after
    program: Mapped[str | None] = mapped_column(Text)
    arguments: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # Its variables and their values, never a key's; and the names of those that hold a key
    variables: Mapped[dict[str, str]] = mapped_column(JSONB)
    keys: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # All it may reach
    hosts: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # What you accepted, with all it needs, by their hashes; None: nothing yet, so nothing runs
    version: Mapped[str | None] = mapped_column(Text)
    lock: Mapped[str | None] = mapped_column(Text)
    # What was found since, or first, and waits for your yes
    offered_version: Mapped[str | None] = mapped_column(Text)
    offered_lock: Mapped[str | None] = mapped_column(Text)
    # It asked an accepted host for something without its key where a placeholder can be swapped
    key_missed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class McpApiRow(Base):
    """What an API's description says (`jess.commands.mcp.apis.proposal.Proposal`), before your yes and after it."""

    __tablename__ = "mcp_apis"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in API_CHECKS.items())

    server_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("mcp_servers.id"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Of its description or of its documentation, as you gave it. None: you added the file
    address: Mapped[str | None] = mapped_column(Text)
    # The run that reads it, or did last
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # What waits for your yes. None: nothing was found yet, or you said it
    offered: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # What you accepted: all it reaches, how it takes its key, and every operation it has. None and empty before
    hosts: Mapped[list[str]] = mapped_column(ARRAY(Text))
    key: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    routes: Mapped[list[str]] = mapped_column(ARRAY(Text))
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
    # The researcher searches the web with it, while the settings say that a connection does
    searches: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # The server no longer has it
    gone: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class FoundRow(Base):
    """What Jess found to connect, for your yes (`jess.commands.mcp.finding`). Nothing of it is connected yet."""

    __tablename__ = "found_connections"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in FOUND_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # As you, or the run that needs it, said it. Never a key
    asked: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    # Why there is nothing
    why: Mapped[str | None] = mapped_column(Text)
    # `jess.commands.mcp.finding.found.Found`, as code checked it
    found: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The run that looks, or did
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The chat it was found for, which shows its card
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="SET NULL"), index=True)
    # That of what it was found for. None: nothing in particular
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id", ondelete="SET NULL"))
    # Once you said yes; or from the start, for one of a configuration you pasted
    server_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("mcp_servers.id", ondelete="CASCADE"))
    # The card that shows it, or did
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id"))
    created_at: Mapped[datetime] = created_at_column()
