"""Your answers about a part of an import (features §4b): a question, a thing skipped or taken back, then Keep or Skip."""

from collections.abc import Sequence
from typing import Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.recorded import settle
from jess.commands.decisions.views import database_now
from jess.commands.importing.authors import ask_by_folder
from jess.commands.importing.becoming import (
    BECOMES,
    AnyBecomes,
    KeptOption,
    Outcome,
    PartKind,
    RuleBecomes,
    TaskBecomes,
)
from jess.commands.importing.keeping import Keeping, keep_rules
from jess.commands.importing.keeping_notes import keep_notes
from jess.commands.importing.keeping_work import keep_work
from jess.commands.importing.moving import queue_next
from jess.commands.importing.proposing import get_part, pieces_of, questions_of, things_of
from jess.commands.importing.reading import of_table
from jess.commands.importing.settling import settle_pieces
from jess.commands.imports.deciding import Became
from jess.commands.imports.views import get_import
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
        await session.refresh(question)
        await ask_by_folder(session, part, question, (await get_import(session, part.import_id)).source)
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
        kept = [each for each in things if each.outcome == Outcome.PROPOSED]
        made = [(each, BECOMES.validate_python(each.becomes)) for each in kept]
        became = await self._tasks(session, part, made)
        await keep_rules(session, [each for _, each in made if isinstance(each, RuleBecomes)])
        if part.kind == PartKind.NOTES:
            became |= await keep_notes(session, part, made)
        elif part.kind == PartKind.WORK:
            became |= await keep_work(session, things)
        await settle_pieces(session, part, things, became)
        await _answered(session, part, "kept")
        return Done(f'Kept "{part.title}" from an import: {len(kept)} of {len(things)}', None)

    async def prepare(self, session: AsyncSession) -> None:
        """As any command on the brain: what you changed there by hand is recorded first."""
        if (await get_part(session, self.part_id)).kind == PartKind.NOTES:
            await settle(session)

    async def _tasks(
        self, session: AsyncSession, part: ImportPart, made: Sequence[tuple[ImportThing, AnyBecomes]]
    ) -> dict[UUID, list[Became]]:
        keeping, became = await self._keeping(session, part), dict[UUID, list[Became]]()
        for thing, task in made:
            if isinstance(task, TaskBecomes):
                items = await keeping.task(task, thing.piece_ids)
                became[thing.id] = [Became(kind="item", id=each) for each in items]
        return became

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
        await settle_pieces(session, part, things, {})
        await _answered(session, part, "skipped")
        return Done(f'Skipped "{part.title}" from an import', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_asked  # noqa: PLC0415 - examples use the commands

        return cls(part_id=(await example_asked(session)).id)


async def _answered(session: AsyncSession, part: ImportPart, answer: str) -> None:
    values = {"answer": answer, "answered_at": await database_now(session)}
    await session.execute(update(ImportPart).where(ImportPart.id == part.id).values(**values))
    await queue_next(session, part.import_id)
