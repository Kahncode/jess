"""
Finding how a service connects (tech §5.2, D179), when you ask to connect it: from its own pages, that day.

A researcher follows the skill `connect`, yours if you changed it, and writes down what the pages say. Code keeps only
what is on them (`jess.commands.mcp.finding.found`), asks each server how it lets Jess in, with nothing of yours, and
looks up how old its domain is. Nothing is connected: that is your yes (`connect_found`).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.describing_apis import add_api
from jess.agents.prompts import prompt
from jess.agents.researcher import on_the_web
from jess.agents.sub_runs import SubTask, in_sub_run
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mcp.apis.commands import AddApi
from jess.commands.mcp.commands import AddServer, ChangeServer
from jess.commands.mcp.finding.found import DraftedConnections, Found, FoundPackage, Kept, kept_of, of_address
from jess.commands.mcp.finding.rows import (
    FoundState,
    NotFoundYetError,
    add_found,
    change_found,
    close_card,
    propose_found,
    read_found_row,
)
from jess.commands.mcp.local.commands import AddLocalServer
from jess.commands.mcp.local.connecting import connect_read
from jess.commands.mcp.local.taken import Found as FoundToRun
from jess.commands.mcp.local.taken import FoundOnTheWeb, Refused
from jess.commands.mcp.managing import add, change
from jess.commands.mcp.new_domains import ages_of
from jess.commands.mcp.views import ServerView
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.on_the_web import OnTheWeb
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import ServerRefusedError
from jess.commands.skills.recorded import settle
from jess.db.mcp_models import FoundRow
from jess.skills.written import shipped
from jess.tools.grants import grants_for
from jess.web.addresses import checked
from shared.addresses import https_address
from shared.mcp_contract import Way, WebWay

_SKILL = "connect"
_NO_ANSWER = "It doesn't answer as a server I can connect to"
NOTHING = "I found no way to connect it"


def _now() -> datetime:
    return datetime.now(UTC)


async def look_for(session: AsyncSession, asked: str) -> UUID:
    """You asked in Settings: a run of its own looks."""
    run_id = await queue_run(session, find_connection, NewRun(RunKind.AGENT, "background"))
    return await add_found(session, asked, run_id=run_id)


@agent_job(name="connections.find")
async def find_connection(held: HeldRun) -> Outcome:
    async with held.record.transaction() as session:
        row = (await session.execute(select(FoundRow).where(FoundRow.run_id == held.id))).scalar_one_or_none()
    if row is None:
        return Outcome(result=RunResult.SILENT, output="Nobody waits for it")
    try:
        kept = await found_for(held, row.asked)
    except CommandError as error:
        await _nothing(held, row.id, str(error))
        return Outcome(result=RunResult.FAILED, output=str(error))
    except Exception:
        # Whatever stopped it, the page that waits is told
        await _nothing(held, row.id, "Something went wrong while I looked. Try again")
        raise
    if not kept.options:
        await _nothing(held, row.id, (kept.refused or [NOTHING])[0])
        return Outcome(result=RunResult.SILENT, output=NOTHING)
    async with held.record.transaction() as session:
        found = kept.options[0].model_dump(mode="json")
        await change_found(session, row.id, state=FoundState.FOUND.value, found=found)
    return Outcome(result=RunResult.SILENT, output="Found how it connects")


async def _nothing(held: HeldRun, found_id: UUID, why: str) -> None:
    async with held.record.transaction() as session:
        await change_found(session, found_id, state=FoundState.NOTHING.value, why=why[:1_000] or NOTHING)


async def found_for(held: HeldRun, asked: str, clock: Callable[[], datetime] = _now) -> Kept:
    """The ways to connect what was asked for, the best first, or why there is none. Nothing is kept of it here."""
    web = await on_the_web(held, asked)
    kept = await _at_the_address(held, asked, web) or await _looked_up(held, asked, web, clock)
    options, refused = list[Found](), list(kept.refused)
    for each in kept.options:
        try:
            ready = each if each.kind != "server" or each.ways else await _with_ways(held, each)
        except CommandError:
            refused.append(_NO_ANSWER)
            continue
        new, unchecked = await ages_of(held.client, ready.hosts(), clock().date())
        options.append(ready.model_copy(update={"new_domains": new, "unchecked_domains": unchecked}))
    return Kept(options=options, refused=refused)


async def _at_the_address(held: HeldRun, asked: str, web: OnTheWeb) -> Kept | None:
    """What you gave is the address of a server: nothing is left to look up. None: it isn't one."""
    said = asked.strip()
    said = said if "://" in said else f"https://{said}"
    if said not in web.given:
        return None
    try:
        address = str(https_address(checked(said).address)[0])
        ways = await _ways(held, address)
    except CommandError, ValueError:
        return None
    return Kept(options=[of_address(address, ways)], refused=[])


async def _with_ways(held: HeldRun, found: Found) -> Found:
    assert found.address is not None  # noqa: S101 - a server has one
    return found.model_copy(update={"ways": await _ways(held, found.address)})


async def _ways(held: HeldRun, address: str) -> tuple[Way, ...]:
    """How it says it lets Jess in. It is asked with no key and no sign-in."""
    try:
        return (await held.client.look_at_server(address)).ways
    except ServerRefusedError as error:
        if error.ways:
            return tuple(Way(each) for each in error.ways)
        raise


async def _looked_up(held: HeldRun, asked: str, web: OnTheWeb, clock: Callable[[], datetime]) -> Kept:
    async with held.record.transaction() as session:
        yours = (await settle(session)).in_use(_SKILL).text
    how = yours or shipped()[_SKILL].text

    def prepare(researcher: HeldRun) -> None:
        researcher.web = web

    task = SubTask(
        Role.RESEARCH,
        f"{prompt('find-connection', 'Jess')}\n\n# How to look\n\n{how}",
        f"Today is {clock():%Y-%m-%d}.\n\nWhat to connect:\n{asked}",
        DraftedConnections,
        grants_for(RunKind.AGENT, "researcher"),
        _held_to_its_pages,
        prepare,
        clock=clock,
    )
    kept = await in_sub_run(held, task)
    if not kept.options and web.refused and not web.searched and not web.read:
        kept.refused.insert(0, "I couldn't search the web. Give me its address, or try again later")
    return kept


def _held_to_its_pages(researcher: HeldRun, draft: DraftedConnections) -> Kept:
    web = researcher.web
    assert web is not None  # noqa: S101 - it was given one
    pages = {at: each.text for at, each in web.read.items() if each.address not in researcher.kept_out}
    return kept_of(draft, pages)


async def connect_found(  # noqa: PLR0913 - what you say with your yes
    session: AsyncSession,
    client: SecretsClient,
    found_id: UUID,
    *,
    space_id: UUID,
    only_you_write: bool,
    way: WebWay | None,
) -> UUID:
    """Your yes: it is a connection from now on, to sign in to or to finish. Its id."""
    row = await read_found_row(session, found_id, lock=True)
    if row.found is None or row.state != FoundState.FOUND:
        raise NotFoundYetError
    server_id = row.server_id or await _added(session, client, Found.model_validate(row.found), space_id, way)
    place = ChangeServer(server_id=server_id, space_id=space_id, only_you_write=only_you_write)
    await change(session, client, server_id, place)
    await change_found(session, found_id, state=FoundState.CONNECTED.value, server_id=server_id)
    await close_card(session, row, "You said yes to it")
    return server_id


async def _added(
    session: AsyncSession, client: SecretsClient, found: Found, space_id: UUID, way: WebWay | None
) -> UUID:
    if found.package is not None:
        its = found.package.model_dump(exclude={"name"})
        run = AddLocalServer(name=found.name, space_id=space_id, package=found.package.name, **its)
        return (await execute(session, run, actor=Actor.YOU)).value
    assert found.address is not None  # noqa: S101 - what isn't a package has one
    if found.kind == "api":
        return await add_api(session, client, AddApi(name=found.name, space_id=space_id, address=found.address), None)
    chosen: WebWay = way or next(each for each in found.ways if each is not Way.LOCAL)
    return (
        await add(session, client, AddServer(name=found.name, address=found.address, space_id=space_id, way=chosen))
    ).value


async def connect_pasted(
    session: AsyncSession,
    client: SecretsClient,
    chat_id: UUID,
    space_id: UUID,
    servers: list[FoundToRun | FoundOnTheWeb | Refused],
) -> None:
    """Those of a configuration pasted in a chat: their keys go to the vault, and each has its card there."""
    for each in (await connect_read(session, client, space_id, servers)).servers:
        found = _of_server(each).model_dump(mode="json")
        values = {"state": FoundState.FOUND.value, "found": found, "space_id": space_id, "server_id": each.id}
        found_id = await add_found(session, each.name, **values)
        await propose_found(session, found_id, again=True, chat_id=chat_id)


def _of_server(server: ServerView) -> Found:
    if (local := server.local) is None:
        assert server.address is not None  # noqa: S101 - no configuration names an API
        return of_address(server.address, (server.way,)).model_copy(update={"name": server.name})
    package = FoundPackage(
        ecosystem=local.ecosystem,
        name=local.package,
        asked=local.package,
        keys=tuple(each.name for each in local.keys),
        hosts=tuple(local.hosts),
    )
    return Found(kind="package", name=server.name, package=package)
