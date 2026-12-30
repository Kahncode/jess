"""
Reading what an API can do (tech §5.8), from the address you gave: its OpenAPI file, or its documentation.

A run of its own fetches the page in the sandbox, with no key and nothing of yours. A file is read by code. For anything
else, a researcher (`jess.agents.researcher`) follows the documentation and drafts the same thing, and code keeps only
what the pages it read say (`jess.commands.mcp.apis.drafting`). Either way it ends with a proposal, which waits for you.
"""

import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.prompts import prompt
from jess.agents.sub_runs import SubTask, in_sub_run
from jess.commands.layer import Actor, CommandError, Executed, execute
from jess.commands.mcp.apis.commands import AddApi, OfferApi, ReadApi
from jess.commands.mcp.apis.drafting import DraftedApi, checked_draft
from jess.commands.mcp.apis.openapi import read_openapi
from jess.commands.mcp.apis.proposal import NotAnApiError, Proposal
from jess.commands.mcp.views import ServerNotFoundError, read_api_row
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.on_the_web import OnTheWeb, PageRead
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.secrets.client import SecretsClient
from jess.db.mcp_models import McpApiRow
from jess.tools.grants import grants_for
from jess.web.addresses import addresses_in, checked
from jess.web.reading import MOST_TEXT, PageUnreadError, read_page
from shared.domains import registrable

# In characters: the largest descriptions there are weigh a few megabytes
_LONGEST_FILE = 6_000_000
# As for an address you never wrote to (D151)
_NEW = timedelta(days=30)


async def add_api(session: AsyncSession, client: SecretsClient, added: AddApi, description: str | None) -> UUID:
    """Its file, read at once, or its address, for a run to read. NotAnApiError: the file isn't one Jess can use."""
    if (added.address is None) == (description is None):
        why = "Give me the address of its description or of its documentation, or its OpenAPI file"
        raise NotAnApiError(why)
    if added.address is not None:
        added = added.model_copy(update={"address": checked(added.address).address})
    server_id = (await execute(session, added, actor=Actor.YOU)).value
    if description is None:
        await start_reading(session, server_id)
        return server_id
    if (found := await asyncio.to_thread(read_openapi, description, None)) is None:
        why = "This isn't an OpenAPI file, version 3 or later"
        raise NotAnApiError(why)
    await _offer(session, server_id, await _with_new_domains(client, found, datetime.now(UTC).date()))
    return server_id


async def start_reading(session: AsyncSession, server_id: UUID) -> None:
    """Also again, until you accepted what it found."""
    if (await read_api_row(session, server_id)).address is None:
        raise ServerNotFoundError
    run_id = await queue_run(session, describe_api, NewRun(RunKind.AGENT, "background"))
    await execute(session, ReadApi(server_id=server_id, run_id=run_id), actor=Actor.YOU)


@agent_job(name="connections.describe_api")
async def describe_api(held: HeldRun) -> Outcome:
    async with held.record.transaction() as session:
        api = (await session.execute(select(McpApiRow).where(McpApiRow.run_id == held.id))).scalar_one_or_none()
    if api is None or api.address is None:
        return Outcome(result=RunResult.SILENT, output="It was removed, or is read by another run")
    try:
        found = await _with_new_domains(held.client, await _found(held, api.address), datetime.now(UTC).date())
        async with held.record.transaction() as session:
            await _offer(session, api.server_id, found)
    except CommandError as error:
        why = error.why if isinstance(error, PageUnreadError) else str(error)
        return Outcome(result=RunResult.FAILED, output=why)
    return Outcome(result=RunResult.SILENT, output=f"Found {len(found.tools)} operations")


async def _offer(session: AsyncSession, server_id: UUID, found: Proposal) -> Executed[None]:
    return await execute(session, OfferApi(server_id=server_id, found=found), actor=Actor.JESS)


async def _found(held: HeldRun, address: str) -> Proposal:
    page = await read_page(held, address, most_text=_LONGEST_FILE)
    if len(page.text) >= _LONGEST_FILE:
        why = "Its description is too large for me to read"
        raise NotAnApiError(why)
    if (found := await asyncio.to_thread(read_openapi, page.text, page.address)) is not None:
        return found
    return await _drafted(held, address, PageRead(page.address, page.title, page.text[:MOST_TEXT]))


async def _drafted(held: HeldRun, address: str, page: PageRead) -> Proposal:
    def prepare(researcher: HeldRun) -> None:
        given = {address, page.address, *addresses_in(page.text)}
        researcher.web = OnTheWeb(given=given, read={address: page, page.address: page})

    task = SubTask(
        Role.RESEARCH,
        prompt("describe-api", "Jess"),
        f"The documentation of the API to describe: {page.address}",
        DraftedApi,
        grants_for(RunKind.AGENT, "researcher"),
        _held_to_its_pages,
        prepare,
    )
    return await in_sub_run(held, task)


def _held_to_its_pages(researcher: HeldRun, draft: DraftedApi) -> Proposal:
    web = researcher.web
    assert web is not None  # noqa: S101 - it was given one
    pages = {each.address: each.text for each in web.read.values() if each.address not in researcher.kept_out}
    return checked_draft(draft, pages)


async def _with_new_domains(client: SecretsClient, found: Proposal, today: date) -> Proposal:
    """One registered in the last days may imitate a service: its card says so. What can't be checked isn't said fine."""
    domains = sorted({each for host in found.hosts if (each := registrable(host.partition(":")[0]))})
    new, unknown = list[str](), list[str]()
    for domain in domains:
        try:
            since = (await client.domain(domain)).registered_on
        except CommandError, ValidationError:
            since = None
        if since is None:
            unknown.append(domain)
        elif today - since <= _NEW:
            new.append(domain)
    return found.model_copy(update={"new_domains": new, "unchecked_domains": unknown})
