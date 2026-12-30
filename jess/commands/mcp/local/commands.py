"""
The commands that write what runs for a local server (tech §5.2): its package, the version you accepted, its hosts.

None can be undone, as those of any server (`jess.commands.mcp.commands`).
"""

import uuid
from typing import Annotated, Literal, Self
from uuid import UUID

from psycopg.errors import ForeignKeyViolation
from pydantic import Field
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.mcp.commands import ServerName, change_row
from jess.commands.mcp.views import read_package_row, read_server_row, release_digest
from jess.commands.spaces import CreateSpace, SpaceNotFoundError
from jess.db.mcp_models import McpPackageRow, McpServerRow, ServerProblem
from jess.db.models import Space
from jess.db.user import require_user
from shared.domains import is_public
from shared.mcp_contract import MOST_HOSTS, MOST_KEYS, Variable, Way
from shared.secrets_contract import Host

Hosts = Annotated[tuple[Host, ...], Field(max_length=MOST_HOSTS)]


class HostRefusedError(CommandError):
    status = 422
    code = "host_refused"

    def __init__(self, host: str) -> None:
        super().__init__(f"{host} isn't the name of a site on the web")


class TooManyHostsError(CommandError):
    code = "too_many_hosts"

    def __init__(self) -> None:
        super().__init__(f"It reaches {MOST_HOSTS} sites already, the most there may be")


class VersionChangedError(CommandError):
    code = "version_changed"

    def __init__(self) -> None:
        super().__init__("I found another version since you looked: look at it again")


class AddLocalServer(Command[UUID]):
    """A server that will run in the sandbox. Nothing runs before you accepted a version of its package."""

    command = "mcp.add_local"
    final = True
    only_yours = True
    name: ServerName
    space_id: UUID
    ecosystem: Literal["python", "node"]
    package: str
    asked: str
    program: str | None = None
    arguments: tuple[str, ...] = ()
    variables: Annotated[dict[Variable, str], Field(max_length=50)] = Field(default_factory=dict)
    # The names of those that hold a key, never one
    keys: Annotated[tuple[Variable, ...], Field(max_length=MOST_KEYS)] = ()
    hosts: Hosts = ()

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        server_id, user_id = uuid.uuid7(), await require_user(session)
        server = {"id": server_id, "name": self.name, "space_id": self.space_id, "way": Way.LOCAL.value}
        # How one on the web gets its key: unused here
        server |= {"key_header": "Authorization", "key_prefix": "", "problem": ServerProblem.NOT_ACCEPTED.value}
        try:
            await session.execute(insert(McpServerRow).values(user_id=user_id, **server))
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotFoundError from error
            raise
        given = self.model_dump(exclude={"name", "space_id", "package", "hosts"})
        lists = {name: list(given.pop(name)) for name in ("arguments", "keys")}
        hosts = _on_the_web(self.hosts)
        package = {"server_id": server_id, "user_id": user_id, "name": self.package, "hosts": hosts}
        await session.execute(insert(McpPackageRow).values(package | given | lists))
        return Done(f"Added {self.name}, to connect", server_id, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        space_id = (await session.execute(select(Space.id).limit(1))).scalar_one_or_none()
        if space_id is None:
            space_id = (await execute(session, CreateSpace(name="Local"), actor=Actor.YOU)).value.id
        return cls(name="Ledger", space_id=space_id, ecosystem="python", package="ledger-tools", asked="ledger-tools")


class OfferVersion(Command[bool]):
    """A version of its package that may be used, found when you asked. Whether it waits for your yes."""

    command = "mcp.offer_version"
    final = True
    server_id: UUID
    version: str
    lock: str

    async def apply(self, session: AsyncSession) -> Done[bool]:
        server = await read_server_row(session, self.server_id, lock=True)
        row = await read_package_row(session, self.server_id, lock=True)
        # The same version with other packages under it is something else to run
        new = (row.version, row.lock) != (self.version, self.lock)
        offered = (self.version, self.lock) if new else (None, None)
        await change_row(session, row, offered_version=offered[0], offered_lock=offered[1])
        said = f"Found {row.name} {self.version}, for {server.name}"
        return Done(said if new else f"{server.name} has the newest version I may use", new, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await execute(session, await AddLocalServer.example(session), actor=Actor.YOU)
        return cls(server_id=added.value, version="1.4.2", lock="version = 1")


class AcceptVersion(Command[None]):
    """Your yes to run this version, with exactly the packages it was found with."""

    command = "mcp.accept_version"
    final = True
    only_yours = True
    server_id: UUID
    # The digest of what you saw
    offered: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        server = await read_server_row(session, self.server_id, lock=True)
        row = await read_package_row(session, self.server_id, lock=True)
        version, lock = row.offered_version, row.offered_lock
        if version is None or lock is None or release_digest(version, lock) != self.offered:
            raise VersionChangedError
        accepted = {"version": version, "lock": lock, "offered_version": None, "offered_lock": None}
        await change_row(session, row, key_missed=False, **accepted)
        if server.problem == ServerProblem.NOT_ACCEPTED:
            await change_row(session, server, problem=ServerProblem.NOT_SIGNED_IN.value if row.keys else None)
        return Done(f"Accepted {row.name} {version}, for {server.name}", None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        offered = await OfferVersion.example(session)
        await execute(session, offered, actor=Actor.JESS)
        return cls(server_id=offered.server_id, offered=release_digest(offered.version, offered.lock))


class SetHosts(Command[None]):
    """All that it may reach, and its keys with it."""

    command = "mcp.set_hosts"
    final = True
    only_yours = True
    server_id: UUID
    hosts: Hosts

    async def apply(self, session: AsyncSession) -> Done[None]:
        server = await read_server_row(session, self.server_id, lock=True)
        row = await read_package_row(session, self.server_id, lock=True)
        await change_row(session, row, hosts=_on_the_web(self.hosts), key_missed=False)
        said = f"{server.name} reaches {', '.join(self.hosts) or 'nothing'}"
        return Done(said, None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await execute(session, await AddLocalServer.example(session), actor=Actor.YOU)
        return cls(server_id=added.value, hosts=("api.example.com",))


class AllowServerHost(Command[None]):
    """One more, which it asked for and was refused."""

    command = "mcp.allow_host"
    final = True
    only_yours = True
    server_id: UUID
    host: Host

    async def apply(self, session: AsyncSession) -> Done[None]:
        server = await read_server_row(session, self.server_id, lock=True)
        row = await read_package_row(session, self.server_id, lock=True)
        hosts = _on_the_web((*row.hosts, self.host))
        if len(hosts) > MOST_HOSTS:
            raise TooManyHostsError
        await change_row(session, row, hosts=hosts)
        return Done(f"{server.name} may reach {self.host}", None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(server_id=(await SetHosts.example(session)).server_id, host="files.example.com")


class NoteKeyMissed(Command[None]):
    """It asked a site for something without its key where a placeholder is swapped."""

    command = "mcp.note_key_missed"
    final = True
    server_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        server = await read_server_row(session, self.server_id, lock=True)
        row = await read_package_row(session, self.server_id, lock=True)
        await change_row(session, row, key_missed=True)
        said = f"{server.name} asked for something without its key in a header or in the address, so I refused it"
        return Done(said, None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(server_id=(await SetHosts.example(session)).server_id)


def _on_the_web(hosts: tuple[str, ...]) -> list[str]:
    for host in hosts:
        if not is_public(host):
            raise HostRefusedError(host)
    return sorted(set(hosts))
