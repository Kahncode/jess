"""
The services scripts reach (D167): a script with any of Jess's tools waits, not in use, until you allowed each host it names.

Nothing is stored for it: whether it waits is worked out from what the script declares and what you allow now. So a yes,
or a key you save for the host, puts every script that needed it in use, and taking the host back stops them.
"""

from collections.abc import Collection
from datetime import datetime
from typing import Self

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.library.recorded import Library, LibraryCommand, settle
from jess.commands.workspaces.hosts import AllowHost, allowed_hosts, code_keys, not_allowed
from jess.db.time_models import Run
from jess.db.workspace_models import CodeHost
from jess.library.graph import users_of
from jess.library.needing import Needs, all_needs
from jess.library.tree import Tree, is_script, script_name, script_path
from shared.secrets_contract import Host


class KeyForHostError(CommandError):
    """Giving a key is a yes: while there is one, code may reach its hosts."""

    code = "key_for_host"

    def __init__(self, host: str, key: str) -> None:
        super().__init__(f"The key {key} is for {host}: delete it, and scripts no longer reach it")


class HostNotFoundError(NotFoundError):
    def __init__(self, host: str) -> None:
        super().__init__(f"Code isn't allowed to reach {host}")


def _needs_your_yes(needs: Needs) -> tuple[str, ...]:
    return needs.hosts if needs.tools else ()


async def waiting_for(session: AsyncSession, tree: Tree, name: str) -> list[str]:
    """The hosts this script waits for. Empty: it may run."""
    return await not_allowed(session, _needs_your_yes(all_needs(script_path(name), tree)))


async def waiting(session: AsyncSession, tree: Tree) -> dict[str, list[str]]:
    """By their names, the scripts that wait, each with the hosts you haven't allowed."""
    allowed = await allowed_hosts(session)
    wanted = {script_name(path): _needs_your_yes(all_needs(path, tree)) for path in tree if is_script(path)}
    return {name: missing for name, hosts in wanted.items() if (missing := sorted({*hosts} - allowed))}


async def hosts_waited_for(session: AsyncSession, library: Library, changed: Collection[str]) -> dict[str, list[str]]:
    """Of the scripts that changed, or stand on a module that did: those that wait."""
    touched = {script_name(path) for path in users_of(changed, library.in_use) if is_script(path)}
    return {name: hosts for name, hosts in (await waiting(session, library.in_use)).items() if name in touched}


async def ask_for_hosts(session: AsyncSession, tree: Tree, names: Collection[str] | None = None) -> list[DecisionView]:
    """
    A card for each host that these scripts wait for, or all of them do. None for one you said no to.

    `tree`: the library in use.
    """
    from jess.commands.proposals.workspaces import ScriptWants, propose_host  # noqa: PLC0415 - undo uses the library
    from jess.tools.in_scripts import reads  # noqa: PLC0415 - the tools do too

    cards: dict[str, DecisionView] = {}
    for name, hosts in (await waiting(session, tree)).items():
        if names is not None and name not in names:
            continue
        needs = all_needs(script_path(name), tree)
        ran = (await session.execute(select(Run.id).where(Run.script == name).limit(1))).first()
        key = next((key.name for key, _ in await code_keys(session) if key.name in needs.keys), None)
        wants = ScriptWants(script=name, is_new=ran is None, reads=reads(needs.tools), key=key)
        for host in hosts:
            if host not in cards and (card := await propose_host(session, host, wants)) is not None:
                cards[host] = card
    return list(cards.values())


class ServiceAllowed(BaseModel):
    """A service scripts may reach, and why."""

    host: str
    # When you allowed it. None: only a key you saved says so
    allowed_at: datetime | None
    # The key you saved for it, which allows it too: while there is one, it can't be taken back
    key: str | None
    # The scripts that would stop without it, in use now
    stops: list[str]


async def list_services(session: AsyncSession) -> list[ServiceAllowed]:
    """By host."""
    tree = (await settle(session)).in_use
    allowed = {row.host: row.created_at for row in (await session.execute(select(CodeHost))).scalars()}
    keys = {host: key.name for key, _ in await code_keys(session) for host in key.hosts}
    now = await waiting(session, tree)
    needs = {script_name(path): _needs_your_yes(all_needs(path, tree)) for path in tree if is_script(path)}
    return [
        ServiceAllowed(
            host=host,
            allowed_at=allowed.get(host),
            key=keys.get(host),
            stops=sorted(name for name, hosts in needs.items() if host in hosts and name not in now),
        )
        for host in sorted(allowed.keys() | keys.keys())
    ]


class TakeBackHost(LibraryCommand[list[str]]):
    """Code no longer reaches the host. Its value: the scripts that stop, as they need it."""

    command = "code.take_back_host"
    only_yours = True
    host: Host

    async def apply(self, session: AsyncSession) -> Done[list[str]]:
        if key := next((key.name for key, _ in await code_keys(session) if self.host in key.hosts), None):
            raise KeyForHostError(self.host, key)
        tree = (await settle(session)).in_use
        before = await waiting(session, tree)
        gone = delete(CodeHost).where(CodeHost.host == self.host).returning(CodeHost.id)
        if (await session.execute(gone)).first() is None:
            raise HostNotFoundError(self.host)
        stopped = sorted((await waiting(session, tree)).keys() - before.keys())
        which = f": {', '.join(stopped)} stopped" if stopped else ""
        return Done(f"Code no longer reaches {self.host}{which}", stopped)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await settle(session)
        allow: Command[None] = await AllowHost.example(session)
        await execute(session, allow, actor=Actor.YOU)
        return cls(host="api.example.com")


async def ask_for_changed(session: AsyncSession, files: Collection[str]) -> None:
    """A card for each host that what you put in use yourself waits for, by hand or from a draft."""
    library = await settle(session)
    if waits := await hosts_waited_for(session, library, files):
        await ask_for_hosts(session, library.in_use, waits)
