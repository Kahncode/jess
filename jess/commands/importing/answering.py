"""Your answers about a part of an import (features §4b): a question, a thing skipped or taken back, then Keep or Skip."""

from collections.abc import Sequence
from typing import Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.importing.becoming import BECOMES, KeptOption, Outcome, RuleBecomes, TaskBecomes
from jess.commands.importing.keeping import Keeping, keep_rules
from jess.commands.importing.moving import queue_next
from jess.commands.importing.proposing import get_part, pieces_of, questions_of, things_of
from jess.commands.importing.reading import of_table
from jess.commands.imports.deciding import Became, Decided, decide
from jess.commands.imports.views import Decision
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.db.import_part_models import ImportPart, ImportQuestion, ImportThing


class NotAskedError(CommandError):
    code = "not_asked"

    def __init__(self) -> None:
        super().__init__("This part was answered already, or isn't ready yet")


class ThingNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such thing in this part")


class NothingToKeepError(CommandError):
    code = "nothing_to_keep"

    def __init__(self) -> None:
        super().__init__("I made nothing of this one, so there is nothing to take back")


class AnsweredAlreadyError(CommandError):
    code = "answered_already"

    def __init__(self) -> None:
        super().__init__("You answered this already. Undo it to answer again")


class NoSuchOptionError(CommandError):
    code = "no_such_option"

    def __init__(self) -> None:
        super().__init__("There is no such answer to this question")


async def _asked(session: AsyncSession, part_id: UUID) -> ImportPart:
    part = await get_part(session, part_id, lock=True)
    if part.state != "asked" or part.answer is not None:
        raise NotAskedError
    return part


async def _set(session: AsyncSession, thing_id: UUID, **values: object) -> None:
    await session.execute(update(ImportThing).where(ImportThing.id == thing_id).values(**values))


class SkipThing(Command[None]):
    """Leave one thing out of what Keep would make, or take it back."""

    command = "imports.skip_thing"
    only_yours = True
    thing_id: UUID
    skipped: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(ImportThing).where(ImportThing.id == self.thing_id)
        if (thing := (await session.execute(query)).scalar_one_or_none()) is None:
            raise ThingNotFoundError
        await _asked(session, thing.part_id)
        if thing.becomes is None:
            raise NothingToKeepError
        await _set(session, thing.id, outcome=Outcome.SKIPPED if self.skipped else Outcome.PROPOSED)
        return Done("Left one thing out" if self.skipped else "Took one thing back", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_asked  # noqa: PLC0415 - examples use the commands

        return cls(thing_id=(await things_of(session, (await example_asked(session)).id))[0].id, skipped=True)


class AnswerQuestion(Command[None]):
    """Your answer to a question of a part: what it changes is what Keep would make from then on."""

    command = "imports.answer"
    only_yours = True
    question_id: UUID
    option: int

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(ImportQuestion).where(ImportQuestion.id == self.question_id)
        question = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
        if question is None:
            raise ThingNotFoundError
        part = await _asked(session, question.part_id)
        if question.answer is not None:
            raise AnsweredAlreadyError
        if not 0 <= self.option < len(question.options):
            raise NoSuchOptionError
        option = KeptOption.model_validate(question.options[self.option])
        things = await things_of(session, part.id)
        for change in option.changes:
            for thing in (things[each] for each in change.things if each < len(things)):
                if thing.becomes is None:
                    continue
                becomes = change.of(BECOMES.validate_python(thing.becomes))
                outcome = thing.outcome
                if change.skip is not None:
                    outcome = Outcome.SKIPPED if change.skip else Outcome.PROPOSED
                thing.becomes, thing.outcome = becomes.model_dump(mode="json"), outcome
                await _set(session, thing.id, becomes=thing.becomes, outcome=outcome)
        answered = update(ImportQuestion).where(ImportQuestion.id == question.id).values(answer=self.option)
        await session.execute(answered)
        return Done(f"{question.title} {option.label}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_asked  # noqa: PLC0415 - examples use the commands

        return cls(question_id=(await questions_of(session, (await example_asked(session)).id))[0].id, option=0)


class KeepPart(Command[None]):
    """Your yes to a part: all that is still proposed in it, in one change that one undo takes back."""

    command = "imports.keep"
    only_yours = True
    part_id: UUID
    skipped_ids: tuple[UUID, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        part = await _asked(session, self.part_id)
        things = await things_of(session, part.id)
        if set(self.skipped_ids) - {each.id for each in things}:
            raise ThingNotFoundError
        for each in things:
            if each.id in self.skipped_ids and each.outcome == Outcome.PROPOSED:
                each.outcome = Outcome.SKIPPED
                await _set(session, each.id, outcome=Outcome.SKIPPED)
        keeping, became, rules = await self._keeping(session, part), dict[UUID, UUID](), list[RuleBecomes]()
        kept = [each for each in things if each.outcome == Outcome.PROPOSED]
        for each in kept:
            becomes = BECOMES.validate_python(each.becomes)
            if isinstance(becomes, TaskBecomes):
                became[each.id] = await keeping.task(becomes, each.piece_ids[0])
            else:
                rules.append(becomes)
        await keep_rules(session, rules)
        await decide(session, _decided(things, became))
        await _answered(session, part, "kept")
        return Done(f'Kept "{part.title}" from an import: {len(kept)} of {len(things)}', None)

    async def _keeping(self, session: AsyncSession, part: ImportPart) -> Keeping:
        if part.columns is None:
            return Keeping(session)
        return Keeping(session, await of_table(session, (await pieces_of(session, part.id))[0]))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_asked  # noqa: PLC0415 - examples use the commands

        return cls(part_id=(await example_asked(session)).id)


class SkipPart(Command[None]):
    """Your no to a part: nothing of it is made, and it isn't asked about again while it stays the same."""

    command = "imports.skip"
    only_yours = True
    part_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        part = await _asked(session, self.part_id)
        things = await things_of(session, part.id)
        for each in things:
            if each.outcome == Outcome.PROPOSED:
                each.outcome = Outcome.SKIPPED
                await _set(session, each.id, outcome=Outcome.SKIPPED)
        await decide(session, _decided(things, {}))
        await _answered(session, part, "skipped")
        return Done(f'Skipped "{part.title}" from an import', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_asked  # noqa: PLC0415 - examples use the commands

        return cls(part_id=(await example_asked(session)).id)


def _decided(things: Sequence[ImportThing], became: dict[UUID, UUID]) -> list[Decided]:
    """Of each piece, once: kept when anything of it was, else refused by you, else left out by Jess."""
    found: dict[UUID, Decided] = {}
    rank = {Outcome.PROPOSED: 2, Outcome.SKIPPED: 1, Outcome.LEFT_OUT: 0}
    for each in sorted(things, key=lambda thing: -rank[Outcome(thing.outcome)]):
        item_id = became.get(each.id)
        for piece_id in each.piece_ids:
            if piece_id in found:
                continue
            if each.outcome == Outcome.LEFT_OUT:
                found[piece_id] = Decided(piece_id=piece_id, decision=Decision.LEFT_OUT, reason=each.why)
            elif each.outcome == Outcome.SKIPPED:
                found[piece_id] = Decided(piece_id=piece_id, decision=Decision.REFUSED)
            else:
                item = None if item_id is None else Became(kind="item", id=item_id)
                found[piece_id] = Decided(piece_id=piece_id, decision=Decision.KEPT, became=item)
    return list(found.values())


async def _answered(session: AsyncSession, part: ImportPart, answer: str) -> None:
    values = {"answer": answer, "answered_at": await database_now(session)}
    await session.execute(update(ImportPart).where(ImportPart.id == part.id).values(**values))
    await queue_next(session, part.import_id)
