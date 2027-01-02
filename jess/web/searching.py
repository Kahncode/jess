"""
A search, by Jess itself or by the model provider once you chose it (tech §5.4, D181).

A connection you chose searches with its own tools instead (`jess.tools.services`).

An engine that refuses is left alone, for longer each time, on the route it refused: your home, or the server. A search
that none answers from home is tried once from the server. When all refuse, the search fails and says so: nothing paid
ever takes over.
"""

from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.ai.web_search import provider_search
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.settings import WebSearch, read_settings
from jess.db.web_models import EngineRest
from jess.web.engines import ENGINES, Answers, Found, ask_engines
from jess.web.route import route_now, used_home
from shared.home_contract import Route

_FIRST_REST, _TIMES, _LONGEST_REST = timedelta(minutes=10), 3, timedelta(days=1)


class NoSearchError(CommandError):
    code = "no_search"

    def __init__(self) -> None:
        super().__init__("No search engine answers now. Don't guess what a search would have found")


async def search(held: HeldRun, query: str, now: datetime) -> list[Found]:
    """Raises `NoSearchError` when none answered, and the provider's own `ModelCallError`."""
    async with held.work().transaction() as session:
        by = (await read_settings(session)).web_search
    if by is WebSearch.PROVIDER:
        return await _by_the_provider(held, query)
    if by is WebSearch.CONNECTION:
        # Its tools are the researcher's own while they work (`jess.tools.services`): none does now
        raise NoSearchError
    if await route_now(held) is Route.HOME and (found := await _from(Route.HOME, held, query, now)) is not None:
        await used_home(held)
        return found
    if (found := await _from(Route.DIRECT, held, query, now)) is not None:
        return found
    if held.web is not None:
        held.web.engines_refused_direct = True
    raise NoSearchError


async def _from(route: Route, held: HeldRun, query: str, now: datetime) -> list[Found] | None:
    """None: none of those awake on this route answered, or none is awake."""
    async with held.work().transaction() as session:
        resting = await _resting(session, route, now)
    if not (awake := ENGINES.keys() - resting):
        return None
    answers = await ask_engines(held, query, awake, route)
    async with held.record.transaction() as session:
        await _note(session, route, answers, now)
    return answers.results


async def _by_the_provider(held: HeldRun, query: str) -> list[Found]:
    user = held.record.user_id
    assert user is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.RESEARCH, item_id=held.item_id, routine=held.routine, run_id=held.id)
    results = await provider_search(held.record.database, held.client, user, purpose, query)
    return [Found(address=each.address, title=each.title, text=each.text) for each in results]


async def _resting(session: AsyncSession, route: Route, now: datetime) -> set[str]:
    query = select(EngineRest.engine).where(EngineRest.route == route, EngineRest.until > now)
    return set((await session.execute(query)).scalars())


async def _note(session: AsyncSession, route: Route, answers: Answers, now: datetime) -> None:
    here = EngineRest.route == route
    if answers.answered:
        await session.execute(delete(EngineRest).where(here, EngineRest.engine.in_(answers.answered)))
    if not answers.refused:
        return
    known = select(EngineRest.engine, EngineRest.refusals).where(here, EngineRest.engine.in_(answers.refused))
    before = dict((await session.execute(known.with_for_update())).all())
    rows = [
        {
            "engine": each,
            "route": route.value,
            "refusals": before.get(each, 0) + 1,
            "until": now + _rest(before.get(each, 0)),
        }
        for each in sorted(answers.refused)
    ]
    write = insert(EngineRest)
    kept = {"refusals": write.excluded.refusals, "until": write.excluded.until}
    await session.execute(write.on_conflict_do_update(index_elements=["engine", "route"], set_=kept), rows)


def _rest(refusals: int) -> timedelta:
    """`refusals`: those before this one, in a row."""
    return min(_FIRST_REST * _TIMES ** min(refusals, 10), _LONGEST_REST)
