"""
The commands that write an MCP server (tech §5.2). Those of its tools are in `tools`.

None can be undone: `secrets` keeps where each goes and what was picked, and a removed one's secrets are gone.
"""

import uuid
from typing import Annotated, Any, Self
from uuid import UUID

from psycopg.errors import ForeignKeyViolation
from pydantic import StringConstraints
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.mcp.views import read_server_row
from jess.commands.secrets.refusals import AddressNotAllowedError
from jess.commands.spaces import CreateSpace, SpaceNotFoundError
from jess.db.effect_models import TrustRuleRow
from jess.db.mcp_models import McpApiRow, McpPackageRow, McpServerRow, McpToolRow, ServerProblem
from jess.db.models import Space
from jess.db.user import require_user
from shared.addresses import https_address
from shared.mcp_contract import LONGEST_ADDRESS, Address, HeaderName, HeaderPrefix, Way, WebWay, mcp_connection

ServerName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$")
]
_WHY = {
    ServerProblem.NOT_SIGNED_IN: "isn't signed in",
    ServerProblem.SIGN_IN_ENDED: "needs a new sign-in: the last one ended",
    ServerProblem.CLIENT_REFUSED: "stopped working: its client ID or secret is refused",
    ServerProblem.KEY_REFUSED: "stopped working: its key is refused",
    ServerProblem.NOT_ACCEPTED: "waits for your yes to what it runs",
}


type _Row = McpServerRow | McpToolRow | McpPackageRow | McpApiRow


class SignedInError(CommandError):
    code = "signed_in"

    def __init__(self) -> None:
        super().__init__("It works already: remove it to sign in another way")


async def change_row(session: AsyncSession, row: _Row, **values: Any) -> bool:  # noqa: ANN401
    """Write what differs. Whether anything did."""
    kind = type(row)
    key = type(row).server_id == row.server_id if isinstance(row, McpPackageRow | McpApiRow) else type(row).id == row.id
    changed = {name: value for name, value in values.items() if getattr(row, name) != value}
    if changed:
        await session.execute(update(kind).where(key).values(**changed))
    return bool(changed)


def _as_called(address: str) -> str:
    """As it will be called, in one spelling. AddressNotAllowedError: `secrets` would never call it."""
    try:
        called = str(https_address(address)[0])
    except ValueError:
        raise AddressNotAllowedError from None
    if len(called) > LONGEST_ADDRESS:
        raise AddressNotAllowedError
    return called


class AddServer(Command[UUID]):
    """A server to connect, in a space. No run gets a tool of it before it was listed."""

    command = "mcp.add"
    final = True
    only_yours = True
    name: ServerName
    address: Address
    space_id: UUID
    way: WebWay
    key_header: HeaderName = "Authorization"
    key_prefix: HeaderPrefix = "Bearer "
    # Of what Jess goes through in it, such as a meeting's notes, keep a link and no copy
    links_only: bool = False

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        server_id, user_id = uuid.uuid7(), await require_user(session)
        problem = None if self.way is Way.OPEN else ServerProblem.NOT_SIGNED_IN
        given = self.model_dump() | {"address": _as_called(self.address)}
        try:
            await session.execute(insert(McpServerRow).values(id=server_id, user_id=user_id, problem=problem, **given))
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotFoundError from error
            raise
        return Done(f"Added {self.name}, to connect", server_id, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        space_id = (await session.execute(select(Space.id).limit(1))).scalar_one_or_none()
        if space_id is None:
            space_id = (await execute(session, CreateSpace(name="Services"), actor=Actor.YOU)).value.id
        return cls(name="Notes", address="https://tools.example.com/mcp", space_id=space_id, way=Way.OPEN)


class ChangeServer(Command[None]):
    """Its name, its space, whether only you write in it, and whether what is in it is only linked. None: as it is."""

    command = "mcp.change"
    final = True
    only_yours = True
    server_id: UUID
    name: ServerName | None = None
    space_id: UUID | None = None
    only_you_write: bool | None = None
    links_only: bool | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await read_server_row(session, self.server_id, lock=True)
        # Before the write, which changes the row too
        space_before = row.space_id
        given = self.model_dump(exclude={"server_id"}, exclude_none=True)
        try:
            await change_row(session, row, **given)
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotFoundError from error
            raise
        if self.space_id not in (None, space_before):
            # What you allowed was for its tools in that space
            await forget_rules(session, row.id)
        return Done(f"Changed {self.name or row.name}", None, space_id=self.space_id or row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(server_id=await example_server(session), name="My notes", only_you_write=True)


class UseWay(Command[None]):
    """Sign in another way, as when the service refuses the one before. Only until it worked once."""

    command = "mcp.use_way"
    final = True
    only_yours = True
    server_id: UUID
    way: WebWay
    key_header: HeaderName = "Authorization"
    key_prefix: HeaderPrefix = "Bearer "

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await read_server_row(session, self.server_id, lock=True)
        if row.listed_at is not None or row.address is None:
            raise SignedInError
        problem = None if self.way is Way.OPEN else ServerProblem.NOT_SIGNED_IN
        await change_row(session, row, problem=problem, **self.model_dump(exclude={"server_id"}))
        return Done(f"Chose how to sign in to {row.name}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(server_id=await example_server(session), way=Way.KEY)


class RecordServerProblem(Command[None]):
    """It can't be used until something is done about it. Its tools leave every run."""

    command = "mcp.record_problem"
    final = True
    server_id: UUID
    problem: ServerProblem

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await read_server_row(session, self.server_id, lock=True)
        # One that never worked is a setup that isn't done yet, no incident
        since = row.broken_since or (await database_now(session) if row.listed_at is not None else None)
        await change_row(session, row, problem=self.problem.value, broken_since=since)
        return Done(f"{row.name} {_WHY[self.problem]}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mcp.tools import SaveTools  # noqa: PLC0415 - which uses this module

        saved = await SaveTools.example(session)
        await execute(session, saved, actor=Actor.JESS)
        return cls(server_id=saved.server_id, problem=ServerProblem.SIGN_IN_ENDED)


class RemoveServer(Command[None]):
    """It leaves Jess, with its tools and what you allowed of them. Its secrets went first (`managing`)."""

    command = "mcp.remove"
    final = True
    only_yours = True
    server_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await read_server_row(session, self.server_id, lock=True)
        await forget_rules(session, row.id)
        await session.execute(delete(McpToolRow).where(McpToolRow.server_id == row.id))
        for its in (McpPackageRow, McpApiRow):
            await session.execute(delete(its).where(its.server_id == row.id))
        await session.execute(delete(McpServerRow).where(McpServerRow.id == row.id))
        from jess.commands.mcp.searching import search_by_itself_again  # noqa: PLC0415 - which uses this module

        await search_by_itself_again(session)
        return Done(f"Removed {row.name}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(server_id=(await RecordServerProblem.example(session)).server_id)


async def forget_rules(session: AsyncSession, server_id: UUID, action: str | None = None) -> None:
    rules = delete(TrustRuleRow).where(TrustRuleRow.connection == mcp_connection(server_id))
    await session.execute(rules if action is None else rules.where(TrustRuleRow.action == action))


async def example_server(session: AsyncSession) -> UUID:
    return (await execute(session, await AddServer.example(session), actor=Actor.YOU)).value
