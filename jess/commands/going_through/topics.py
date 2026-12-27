"""Asking a reader the three questions about a part of a source (tech §1.3, §2.9): no tools, and one typed answer each."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel
from pydantic_ai.models import Model
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.views import database_now
from jess.commands.going_through.knowing import Beside, about_now, known_beside
from jess.commands.going_through.places import Place, find
from jess.commands.going_through.steps import Kinds, KindSaid, Matches, MatchSaid, Split, missing, unmatched
from jess.commands.runs.leases import HeldRun

# The prompt of each question
SPLIT, SORT, MATCH = STEPS = ("split-source", "sort-topics", "match-topics")


@dataclass(frozen=True)
class Passed:
    """A passage as a model reads it: its sentences, from the number of the first, and its text as it was checked."""

    label: str
    first: int
    sentences: tuple[str, ...]
    text: str

    @property
    def numbered(self) -> str:
        said = "\n".join(f"[{at}] {each.strip()}" for at, each in enumerate(self.sentences, start=self.first))
        return f"{self.label}\n{said}" if self.label else said


@dataclass(frozen=True)
class Topic:
    place: Place
    kind: KindSaid
    match: MatchSaid


@dataclass(frozen=True)
class Reader:
    """`prompts`: the instructions of each step, with how to work with you."""

    held: HeldRun
    model: Model
    prompts: Mapping[str, str]
    found_in: FoundIn

    async def topics(self, passages: Sequence[Passed]) -> tuple[list[Topic], Beside]:
        """What these passages are about, each topic found in them by its excerpt. The rest is thrown away."""
        from jess.outside.gate import Gate  # noqa: PLC0415 - `jess.ai` and the agents use the commands

        async with self.held.record.transaction() as session:
            now = await _today(session)
        split = await self._ask(SPLIT, passages, Split, now)
        units = [each for passage in passages for each in passage.sentences]
        found = placed(split, units)
        async with self.held.work().transaction() as session:
            beside = await known_beside(session, "\n".join(units))
            await _record(session, self.held, beside)
        if not found:
            return [], beside
        listed, numbers = topics_told(found, self.held.mark), range(len(found))
        kinds = await self._ask(
            SORT, passages, Kinds, f"{now}\n\n{listed}", lambda said: missing(_numbers(said), numbers)
        )
        there = await beside.told(Gate(self.held))
        matches = await self._ask(
            MATCH,
            passages,
            Matches,
            f"{listed}\n\n{there}",
            lambda said: unmatched(said, numbers, beside.known, beside.people),
        )
        kind_of, match_of = {each.number: each for each in kinds.topics}, {each.number: each for each in matches.topics}
        return [Topic(place, kind_of[at], match_of[at]) for at, (_, place) in enumerate(found)], beside

    async def _ask[T: BaseModel](
        self,
        step: str,
        passages: Sequence[Passed],
        output: type[T],
        beside: str,
        problem: Callable[[T], str | None] = lambda _: None,
    ) -> T:
        from jess.outside.reader import read_numbered  # noqa: PLC0415 - as above

        texts = [(each.text, each.numbered) for each in passages]
        return await read_numbered(
            self.held,
            self.model,
            self.prompts[step],
            self.found_in,
            output,
            texts=texts,
            beside=beside,
            problem=problem,
        )


def topics_told(found: Sequence[tuple[str, Place]], mark: str) -> str:
    """The topics so far. A model wrote them from someone else's words, so they are marked as such."""
    from jess.outside.markers import marked  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    return "\n".join(
        f"Topic {at}, sentences {place.first} to {place.last}: {marked(summary, mark)}"
        for at, (summary, place) in enumerate(found)
    )


def placed(said: Split, units: Sequence[str]) -> list[tuple[str, Place]]:
    """The topics whose excerpt is in the text, with their place."""
    found = [(each.summary, find(units, each.first, each.last, each.excerpt)) for each in said.topics]
    return [(summary, place) for summary, place in found if place is not None]


def _numbers(said: Kinds) -> list[int]:
    return [each.number for each in said.topics]


async def _today(session: AsyncSession) -> str:
    return await about_now(session, await database_now(session))


async def _record(session: AsyncSession, held: HeldRun, beside: Beside) -> None:
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    await record_sources(session, held.id, Loaded(items=beside.items, untrusted=True))
