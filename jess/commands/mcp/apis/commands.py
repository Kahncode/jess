"""
The commands that write an API you connect (tech §5.8): it, what Jess found of it, and your yes.

None can be undone, as those of any server (`jess.commands.mcp.commands`). `secrets` learns of an API at your yes: before
it, there is nowhere a key could go.
"""

import uuid
from typing import Self
from uuid import UUID

from psycopg.errors import ForeignKeyViolation
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.mcp.apis.openapi import read_openapi
from jess.commands.mcp.apis.proposal import Proposal, check_with
from jess.commands.mcp.commands import ServerName, change_row
from jess.commands.mcp.tools import save_tool
from jess.commands.mcp.views import read_api_row, read_server_row
from jess.commands.spaces import CreateSpace, SpaceNotFoundError
from jess.db.mcp_models import McpApiRow, McpServerRow, ServerProblem
from jess.db.models import Space
from jess.db.user import require_user
from shared.api_contract import ApiKey
from shared.mcp_contract import Address, Way


class ApiAcceptedError(CommandError):
    code = "api_accepted"

    def __init__(self) -> None:
        super().__init__("It is connected already: remove it to connect it again, from another description")


class ApiChangedError(CommandError):
    code = "api_changed"

    def __init__(self) -> None:
        super().__init__("I read it again since you looked: look at it again")


class AddApi(Command[UUID]):
    """An API to connect, in a space. Nothing of yours goes there before you accepted what Jess found of it."""

    command = "mcp.add_api"
    final = True
    only_yours = True
    name: ServerName
    space_id: UUID
    # Of its description or its documentation. None: you added the file
    address: Address | None = None

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        server_id, user_id = uuid.uuid7(), await require_user(session)
        server = {"id": server_id, "user_id": user_id, "name": self.name, "space_id": self.space_id}
        # How a server gets its key: an API's description says it (`McpApiRow.key`)
        server |= {"way": Way.OPEN.value, "transport": "api", "key_header": "Authorization", "key_prefix": ""}
        try:
            await session.execute(insert(McpServerRow).values(**server, problem=ServerProblem.NOT_ACCEPTED.value))
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotFoundError from error
            raise
        api = {"server_id": server_id, "user_id": user_id, "address": self.address, "hosts": [], "routes": []}
        await session.execute(insert(McpApiRow).values(**api))
        return Done(f"Added {self.name}, to connect", server_id, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        space_id = (await session.execute(select(Space.id).limit(1))).scalar_one_or_none()
        if space_id is None:
            space_id = (await execute(session, CreateSpace(name="APIs"), actor=Actor.YOU)).value.id
        return cls(name="Ledger", space_id=space_id, address="https://docs.example.com/openapi.json")


class ReadApi(Command[None]):
    """A run began to read its description."""

    command = "mcp.read_api"
    final = True
    only_yours = True
    server_id: UUID
    run_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        server = await _not_accepted(session, self.server_id)
        await change_row(session, await read_api_row(session, self.server_id, lock=True), run_id=self.run_id)
        return Done(f"Began to read what {server.name} can do", None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.runs.leases import NewRun, RunKind, open_run  # noqa: PLC0415 - for this alone

        added = await execute(session, await AddApi.example(session), actor=Actor.YOU)
        return cls(server_id=added.value, run_id=await open_run(session, NewRun(RunKind.AGENT, "background")))


class OfferApi(Command[None]):
    """What Jess found of it, for your yes."""

    command = "mcp.offer_api"
    final = True
    server_id: UUID
    found: Proposal

    async def apply(self, session: AsyncSession) -> Done[None]:
        server = await _not_accepted(session, self.server_id)
        row = await read_api_row(session, self.server_id, lock=True)
        await change_row(session, row, offered=self.found.model_dump(mode="json"))
        said = f"Found what {server.name} can do, at {', '.join(self.found.hosts)}: it waits for your yes"
        return Done(said, None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await execute(session, await AddApi.example(session), actor=Actor.YOU)
        found = read_openapi(_EXAMPLE, None)
        assert found is not None  # noqa: S101 - it is one
        return cls(server_id=added.value, found=found)


class AcceptApi(Command[None]):
    """Your yes to its hosts, to where its key goes and to its operations: reads on, and actions too, which ask."""

    command = "mcp.accept_api"
    final = True
    only_yours = True
    server_id: UUID
    # The digest of what you saw
    offered: str
    # Where the key goes, when its description doesn't say it, or says it wrong. None: as it says
    key: ApiKey | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        server = await _not_accepted(session, self.server_id)
        row = await read_api_row(session, self.server_id, lock=True)
        found = Proposal.model_validate(row.offered) if row.offered else None
        if found is None or found.digest() != self.offered:
            raise ApiChangedError
        key = self.key or found.key
        check_with(found, key)
        kept = {"hosts": found.hosts, "routes": found.routes, "key": key.model_dump(mode="json") if key else None}
        await change_row(session, row, offered=None, **kept)
        for each in found.tools:
            await save_tool(session, server.id, each, None, first=True)
        way, problem = (Way.KEY, ServerProblem.NOT_SIGNED_IN.value) if key else (Way.OPEN, None)
        await change_row(session, server, way=way.value, problem=problem)
        said = f"Accepted what {server.name} can do, at {', '.join(found.hosts)}"
        return Done(said, None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        offered = await OfferApi.example(session)
        await execute(session, offered, actor=Actor.JESS)
        return cls(server_id=offered.server_id, offered=offered.found.digest())


async def _not_accepted(session: AsyncSession, server_id: UUID) -> McpServerRow:
    server = await read_server_row(session, server_id, lock=True)
    if server.problem != ServerProblem.NOT_ACCEPTED:
        raise ApiAcceptedError
    return server


_EXAMPLE = """{"openapi": "3.1.0", "servers": [{"url": "https://api.example.com/v1"}],
"components": {"securitySchemes": {"key": {"type": "http", "scheme": "bearer"}}},
"paths": {"/entries": {"get": {"operationId": "listEntries"}, "post": {"operationId": "addEntry"}}}}"""
