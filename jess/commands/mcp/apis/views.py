"""An API as Settings shows it, before your yes to it and after (features §18b): where it goes, how it takes its key."""

from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mcp.apis.proposal import Proposal
from jess.db.mcp_models import McpApiRow
from jess.db.time_models import Run
from shared.api_contract import ApiKey
from shared.domains import registrable


class ApiHost(BaseModel):
    host: str
    # The part of its name someone registered
    domain: str | None
    # It is of the same owner as the page it was read on. None: you added the file, so there is no page
    same_site: bool | None
    # Registered in the last 30 days. None: it couldn't be checked, which is never good news
    is_new: bool | None


class OfferedOperation(BaseModel):
    name: str
    title: str
    description: str
    # As it is sent: GET https://api.example.com/v1/notes/{id}
    route: str
    # It isn't plainly a read, so it asks first
    acts: bool


class OfferedApi(BaseModel):
    """What to say yes to, whole."""

    hosts: list[ApiHost]
    key: ApiKey | None
    operations: list[OfferedOperation]
    left_out: int
    # A model drafted it, from these pages. None: it is the API's own description
    pages: list[str] | None
    digest: str


class ApiView(BaseModel):
    # Where its description or its documentation was read. None: you added the file
    address: str | None
    state: Literal["reading", "failed", "offered", "accepted"]
    # Why it failed, in words
    problem: str | None
    offered: OfferedApi | None
    # Accepted: all it reaches, and how it takes its key
    hosts: list[str]
    key: ApiKey | None


async def api_views(session: AsyncSession) -> dict[UUID, ApiView]:
    query = select(McpApiRow, Run).outerjoin(Run, Run.id == McpApiRow.run_id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).all()
    return {row.server_id: _view(row, run) for row, run in rows}


def _view(row: McpApiRow, run: Run | None) -> ApiView:
    offered = _offered(row) if row.offered else None
    state, problem = "accepted" if row.hosts else "offered", None
    if not row.hosts and offered is None:
        reading = run is not None and run.status == "running"
        state = "reading" if reading else "failed"
        problem = None if reading else (run.output if run and run.output else "I was stopped before I had read it")
    return ApiView.model_validate(
        {
            "address": row.address,
            "state": state,
            "problem": problem,
            "offered": offered,
            "hosts": row.hosts,
            "key": row.key,
        }
    )


def _offered(row: McpApiRow) -> OfferedApi:
    found = Proposal.model_validate(row.offered)
    home = _domain_of(row.address)
    return OfferedApi(
        hosts=[_host(each, home, found) for each in found.hosts],
        key=found.key,
        operations=[
            OfferedOperation(
                name=each.name,
                title=each.pin.title,
                description=each.pin.description,
                route=each.pin.request.route if each.pin.request else "",
                acts=each.pin.acts,
            )
            for each in found.tools
        ],
        left_out=found.left_out,
        pages=found.pages,
        digest=found.digest(),
    )


def _host(host: str, home: str | None, found: Proposal) -> ApiHost:
    name = host.partition(":")[0]
    domain = registrable(name)
    known = domain is not None and domain not in found.unchecked_domains
    return ApiHost(
        host=host,
        domain=domain,
        same_site=None if home is None else registrable(name, private=True) == home,
        is_new=domain in found.new_domains if known else None,
    )


def _domain_of(address: str | None) -> str | None:
    return None if address is None else registrable(urlsplit(address).hostname or "", private=True)
