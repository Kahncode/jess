"""What a chat about to be shortened knows of the brain, and the facts in it, kept there first (D98, D136)."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select, union
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.facts import RememberFact
from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.in_runs import run_at_work
from jess.commands.brain.keeping import NewFact, keep_fact, names_core_facts
from jess.commands.brain.loaded import PageRead, pages_now
from jess.commands.brain.pages import CreatePage, SeveralPeopleError
from jess.commands.brain.paths import CORE_FACTS, PageKind, is_name
from jess.commands.people.persons import StartPage
from jess.commands.people.views import PersonNotFoundError
from jess.db.brain_models import FactSource
from jess.db.run_models import RunSource
from jess.db.time_models import Run
from jess.outside.gate import Gate
from jess.outside.markers import cut
from jess.tools.loaded import loaded_in, record_sources
from shared.core.logging import get_logger

KEEPS = frozenset({CreatePage.command, RememberFact.command, StartPage.command})
_MOST_PAGES, _PAGE_LENGTH = 20, 4_000


async def pages_of_chat(gate: Gate, chat_id: UUID) -> str:
    """
    The pages its turns read or wrote, so that what they say already isn't said again. Empty: none.

    One with someone else's words is left out of a run that read none: it would only be tainted by what it wrote.
    """
    runs = select(Run.id).where(Run.chat_id == chat_id)
    read = select(RunSource.page).where(RunSource.run_id.in_(runs))
    wrote = select(FactSource.path).where(FactSource.run_id.in_(runs))
    async with gate.held.work().transaction() as session:
        run = await run_at_work(session)
        paths = (await session.execute(union(read, wrote))).scalars().all()
        try:
            pages = await pages_now(session)
        except BrainUnavailableError:
            return ""
        there: list[PageRead] = [pages.read(path) for path in pages.content if path in paths and path != CORE_FACTS]
        shown = [each for each in there if not _outside(each) or (run is not None and run.tainted)][:_MOST_PAGES]
        for each in shown:
            await record_sources(session, gate.held.id, loaded_in(each))
    told = []
    for each in shown:
        content = (await gate.answer(each, ())).content
        told.append(f"{content['path']}\n{cut(content['text'], _PAGE_LENGTH)}")
    return "\n\n".join(told)


def _outside(page: PageRead) -> bool:
    return loaded_in(page).untrusted


def cant_keep(facts: Sequence[NewFact]) -> str | None:
    """What is wrong with them, for the model."""
    if any(each.kind is PageKind.CORE or names_core_facts(each.name) for each in facts):
        return "Facts go on the page of a person, a company, a project or a note, never in the core facts"
    wrong = [each.name for each in facts if not is_name(each.name)]
    return f"These can't be names of pages: {', '.join(wrong)}" if wrong else None


async def keep_facts(session: AsyncSession, facts: Sequence[NewFact]) -> None:
    """
    By the same rules as in a turn, each once. In a transaction that may run `KEEPS`.

    One about nobody it can tell is left out: nobody is there to ask whose it is, and the chat is shortened all the same.
    """
    run = await run_at_work(session)
    assert run is not None  # noqa: S101 - a chat is shortened by its turn
    for each in facts:
        try:
            await keep_fact(session, run, each)
        except (SeveralPeopleError, PersonNotFoundError) as error:
            get_logger().info("Left out a fact of a chat", reason=error.code)
