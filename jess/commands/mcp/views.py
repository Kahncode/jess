"""An MCP server as Settings shows it (features §18b): never a key or a token."""

import hashlib
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import Health
from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.mcp.apis.views import ApiView, api_views
from jess.commands.mcp.pins import Difference, Pin, differences
from jess.commands.secrets.expiring import WARN_BEFORE
from jess.commands.secrets.inventory import SecretView, list_secrets
from jess.db.mcp_models import McpApiRow, McpPackageRow, McpServerRow, McpToolRow, ServerProblem
from shared.mcp_contract import Way, mcp_connection
from shared.secrets_contract import Kind


class ToolState(StrEnum):
    ACCEPTED = "accepted"
    # The server describes it otherwise, or it is new: no run gets it until your yes
    CHANGED = "changed"
    NEW = "new"
    GONE = "gone"


class ToolView(BaseModel):
    id: UUID
    name: str
    # As you accepted it; as the server offers it, for a new one
    title: str
    description: str
    # The server says so: it reads only, or it does something, which asks first
    acts: bool
    deletes: bool
    # You let Jess use it
    on: bool
    # It searches the web in Jess's place, while the settings say that a connection does
    searches: bool
    state: ToolState
    # What to say yes to, once it changed or is new
    offered: str | None
    differences: list[Difference]


class ServerView(BaseModel):
    id: UUID
    space_id: UUID
    name: str
    # None: it runs on your server, in the sandbox, as `local` says, or is an API, as `api` says
    address: str | None
    local: LocalView | None
    api: ApiView | None
    transport: Literal["http", "sse", "api"] | None
    way: Way
    key_header: str
    key_prefix: str
    # Only you write in it: what it answers isn't someone else's words
    only_you_write: bool
    # Of what I go through in it, such as a meeting's notes, I keep a link, and no copy
    links_only: bool
    health: Health
    problem: ServerProblem | None
    broken_since: datetime | None
    # When the sign-in or the key ends by itself, if it does
    ends_at: datetime | None
    tools: list[ToolView]
    secrets: list[SecretView]


class OfferedVersion(BaseModel):
    version: str
    # What to say yes to: this version, with exactly the packages it was found with
    digest: str


class KeyView(BaseModel):
    # The variable it is in
    name: str
    # None: not given yet, or lost with the vault
    secret_id: UUID | None


class LocalView(BaseModel):
    """What Jess runs for it, apart from everything else, and all it reaches."""

    ecosystem: Literal["python", "node"]
    package: str
    # The one you accepted. None: nothing runs yet
    version: str | None
    offered: OfferedVersion | None
    hosts: list[str]
    keys: list[KeyView]
    # The names of its other variables
    variables: list[str]
    # It asked a host for something without its key in a header or in the address: such a server can't work here
    key_missed: bool


class ServerNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such connection")


class NotAcceptedError(CommandError):
    code = "not_accepted"

    def __init__(self) -> None:
        super().__init__("You haven't said yes yet to what this does")


class ToolNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such tool")


async def read_server_row(session: AsyncSession, server_id: UUID, *, lock: bool = False) -> McpServerRow:
    query = select(McpServerRow).where(McpServerRow.id == server_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise ServerNotFoundError
    return row


async def read_package_row(session: AsyncSession, server_id: UUID, *, lock: bool = False) -> McpPackageRow:
    """What is run for a server in the sandbox. ServerNotFoundError: it is none."""
    query = select(McpPackageRow).where(McpPackageRow.server_id == server_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise ServerNotFoundError
    return row


async def read_api_row(session: AsyncSession, server_id: UUID, *, lock: bool = False) -> McpApiRow:
    """What is known of an API. ServerNotFoundError: it is none."""
    query = select(McpApiRow).where(McpApiRow.server_id == server_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise ServerNotFoundError
    return row


async def tool_rows(session: AsyncSession, server_id: UUID | None = None) -> list[McpToolRow]:
    """Of one server, or of all, by their names."""
    query = select(McpToolRow).order_by(McpToolRow.server_id, McpToolRow.name)
    if server_id is not None:
        query = query.where(McpToolRow.server_id == server_id)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def list_servers(session: AsyncSession) -> list[ServerView]:
    """Every server you connected, the oldest first."""
    query = select(McpServerRow).order_by(McpServerRow.created_at, McpServerRow.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    now, secrets, tools = await database_now(session), await list_secrets(session), await tool_rows(session)
    held = (await session.execute(select(McpPackageRow).execution_options(populate_existing=True))).scalars()
    packages, apis, views = {each.server_id: each for each in held}, await api_views(session), []
    for row in rows:
        its = [each for each in secrets if each.connection == mcp_connection(row.id)]
        local = _local(packages[row.id], its) if row.id in packages else None
        own = [each for each in tools if each.server_id == row.id]
        views.append(_view(row, local, own, its, now).model_copy(update={"api": apis.get(row.id)}))
    return views


async def read_server(session: AsyncSession, server_id: UUID) -> ServerView:
    for view in await list_servers(session):
        if view.id == server_id:
            return view
    raise ServerNotFoundError


def is_usable(tool: McpToolRow) -> bool:
    """Whether a run may have it: on, there, and as you accepted it."""
    return tool.is_on and tool.pin is not None and tool.offered is None and not tool.gone


def _local(row: McpPackageRow, secrets: list[SecretView]) -> LocalView:
    offered = None
    if row.offered_version is not None and row.offered_lock is not None:
        offered = OfferedVersion(
            version=row.offered_version, digest=release_digest(row.offered_version, row.offered_lock)
        )
    held = {each.scopes[0]: each.id for each in secrets if each.scopes and not each.waiting}
    return LocalView(
        ecosystem="node" if row.ecosystem == "node" else "python",
        package=row.name,
        version=row.version,
        offered=offered,
        hosts=row.hosts,
        keys=[KeyView(name=each, secret_id=held.get(each)) for each in row.keys],
        variables=sorted(row.variables),
        key_missed=row.key_missed,
    )


def release_digest(version: str, lock: str) -> str:
    """What your yes to a version names: it, with exactly these packages."""
    return hashlib.sha256(f"{version}\n{lock}".encode()).hexdigest()


def _view(
    row: McpServerRow, local: LocalView | None, tools: list[McpToolRow], secrets: list[SecretView], now: datetime
) -> ServerView:
    ends_at = next((each.expires_at for each in secrets if each.kind is not Kind.OAUTH_CLIENT), None)
    health = Health.WORKING if row.problem is None else Health.BROKEN
    if health is Health.WORKING and ends_at is not None and ends_at - WARN_BEFORE <= now:
        health = Health.EXPIRING
    return ServerView.model_validate(
        {name: getattr(row, name) for name in _COPIED}
        | {
            "local": local,
            "api": None,
            "health": health,
            "ends_at": ends_at,
            "tools": [_tool(each) for each in tools],
            "secrets": secrets,
        }
    )


_COPIED = (
    *("id", "space_id", "name", "address", "transport", "way", "key_header", "key_prefix"),
    *("only_you_write", "links_only", "problem", "broken_since"),
)


def _tool(row: McpToolRow) -> ToolView:
    accepted = Pin.model_validate(row.pin) if row.pin else None
    offered = Pin.model_validate(row.offered) if row.offered else None
    shown = accepted or offered
    assert shown is not None  # noqa: S101 - the database holds one or the other
    state = ToolState.ACCEPTED if offered is None else ToolState.CHANGED if accepted else ToolState.NEW
    return ToolView(
        id=row.id,
        name=row.name,
        title=shown.title,
        description=shown.description,
        acts=shown.acts,
        deletes=shown.deletes,
        on=row.is_on,
        searches=row.searches,
        state=ToolState.GONE if row.gone else state,
        offered=offered.digest() if offered else None,
        differences=differences(accepted, offered) if offered else [],
    )
