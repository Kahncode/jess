"""
A search, by whoever searches for you (tech §5.4, D181): Jess itself, or the model provider once you chose it.

An engine that refuses is left alone, for longer each time. When all refuse, the search fails and says so: nothing paid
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

_FIRST_REST, _TIMES, _LONGEST_REST = timedelta(minutes=10), 3, timedelta(days=1)


class NoSearchError(CommandError):
    code = "no_search"

    def __init__(self) -> None:
        super().__init__("No search engine answers now. Don't guess what a search would have found")


async def search(held: HeldRun, query: str, now: datetime) -> list[Found]:
    """Raises `NoSearchError` when none answered, and the provider's own `ModelCallError`."""
    async with held.work().transaction() as session:
        by, resting = (await read_settings(session)).web_search, await _resting(session, now)
    if by is WebSearch.PROVIDER:
        return await _by_the_provider(held, query)
    if not (awake := ENGINES.keys() - resting):
        raise NoSearchError
    answers = await ask_engines(held, query, awake)
    async with held.record.transaction() as session:
        await _note(session, answers, now)
    if answers.results is None:
        raise NoSearchError
    return answers.results


async def _by_the_provider(held: HeldRun, query: str) -> list[Found]:
    user = held.record.user_id
    assert user is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.RESEARCH, item_id=held.item_id, routine=held.routine, run_id=held.id)
    results = await provider_search(held.record.database, held.client, user, purpose, query)
    return [Found(address=each.address, title=each.title, text=each.text) for each in results]


async def _resting(session: AsyncSession, now: datetime) -> set[str]:
    return set((await session.execute(select(EngineRest.engine).where(EngineRest.until > now))).scalars())


async def _note(session: AsyncSession, answers: Answers, now: datetime) -> None:
    if answers.answered:
        await session.execute(delete(EngineRest).where(EngineRest.engine.in_(answers.answered)))
    if not answers.refused:
        return
    known = select(EngineRest.engine, EngineRest.refusals).where(EngineRest.engine.in_(answers.refused))
    before = dict((await session.execute(known.with_for_update())).all())
    rows = [
        {"engine": each, "refusals": before.get(each, 0) + 1, "until": now + _rest(before.get(each, 0))}
        for each in sorted(answers.refused)
    ]
    write = insert(EngineRest)
    kept = {"refusals": write.excluded.refusals, "until": write.excluded.until}
    await session.execute(write.on_conflict_do_update(index_elements=["engine"], set_=kept), rows)


def _rest(refusals: int) -> timedelta:
    """`refusals`: those before this one, in a row."""
    return min(_FIRST_REST * _TIMES ** min(refusals, 10), _LONGEST_REST)
