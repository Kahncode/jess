"""The card of a script or a skill that couldn't be made (features §4b): what is missing, and whether to leave it out."""

from typing import Any, Self, override
from uuid import UUID, uuid7

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import Answered, DecisionView, database_now
from jess.commands.importing.becoming import BECOMES, Outcome
from jess.commands.importing.keeping_work import library_names
from jess.commands.importing.making import ToMake, kept_work, one_to_make, try_again
from jess.commands.importing.moving import held, queue_next
from jess.commands.importing.proposing import CARD_WITHIN
from jess.commands.importing.work import RoutineBecomes, ScriptBecomes, SkillBecomes
from jess.commands.imports.deciding import Became, Decided, decide
from jess.commands.imports.views import Decision
from jess.commands.layer import Actor, Command, Done, Executed, execute
from jess.commands.routines.commands import RemoveRoutine
from jess.commands.routines.rows import get_routine, list_routines, write_routine
from jess.commands.routines.spec import RoutinePartSpec, ScriptPart, SkillPart
from jess.commands.secrets.client import SecretsClient
from jess.db.import_models import ImportPiece
from jess.db.import_part_models import ImportMaking, ImportThing

CARD, MATTER = "imports.cant_make", "import_making:"
_NAME, _WHY = 60, 500


async def ask_about(session: AsyncSession, one: ToMake, missing: str) -> None:
    name = one.becomes.name.replace("_", " ").replace("-", " ")
    # Shown as Markdown, in someone else's words
    line = f"{one.becomes.does} What is missing: {missing}".replace("<", "")
    card = RaiseDecision(
        kind=CARD,
        matter_key=f"{MATTER}{one.thing.id}",
        # Each time it fails is asked about
        material=str(uuid7()),
        payload=ConfirmPayload(
            title=f'I couldn\'t make "{name[:_NAME]}". Leave it out?',
            line=line,
            yes_label="Leave it out",
            no_label="Try again",
        ),
        decide_by=await database_now(session) + CARD_WITHIN,
    )
    await execute(session, card, actor=Actor.JESS)


class LeaveOutMaking(Command[None]):
    """Go on without one that couldn't be made: the routines that were to run it lose that part, or go when it was all."""

    command = "imports.leave_out"
    only_yours = True
    thing_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        if (one := await one_to_make(session, self.thing_id)) is None or one.state == "made":
            return Done("There is nothing to leave out any more", None)
        await held(session, one.import_id)
        missing = (one.making.missing if one.making else None) or "It couldn't be made"
        await _leave_out(session, one.thing, missing)
        if (one.becomes.kind, one.becomes.name) not in await library_names(session):
            # One that was to be written again is there as it was
            await _out_of_routines(session, one)
        await session.execute(delete(ImportMaking).where(ImportMaking.thing_id == one.thing.id))
        await queue_next(session, one.import_id)
        return Done(f"Left out {one.becomes.name.replace('_', ' ')}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_work  # noqa: PLC0415 - examples use the commands

        return cls(thing_id=(await example_work(session))[0])


async def _leave_out(session: AsyncSession, thing: ImportThing, why: str) -> None:
    left = update(ImportThing).where(ImportThing.id == thing.id)
    await session.execute(left.values(outcome=Outcome.LEFT_OUT, why=why[:_WHY]))
    # A text something else was made of is kept for that
    query = select(ImportThing.piece_ids).where(
        ImportThing.part_id == thing.part_id, ImportThing.id != thing.id, ImportThing.outcome == Outcome.PROPOSED
    )
    others = {each for some in (await session.execute(query)).scalars() for each in some}
    pieces = [each for each in thing.piece_ids if each not in others]
    if pieces:
        out = [Decided(piece_id=each, decision=Decision.LEFT_OUT, reason=why[:_WHY]) for each in pieces]
        await decide(session, out)


async def _out_of_routines(session: AsyncSession, one: ToMake) -> None:
    there = {each.id for each in await list_routines(session)}
    for thing in await kept_work(session, one.import_id):
        routine = BECOMES.validate_python(thing.becomes)
        if not isinstance(routine, RoutineBecomes) or routine.same_as is None or routine.same_as not in there:
            continue
        was = await get_routine(session, routine.same_as, lock=True)
        parts = tuple(
            RoutinePartSpec(id=each.id, is_on=each.is_on, part=each.part)
            for each in was.parts
            if not _names(each.part, one.becomes)
        )
        if len(parts) == len(was.parts):
            continue
        if not parts:
            await RemoveRoutine(routine_id=was.id).apply(session)
            await _leave_out(session, thing, "What it ran couldn't be made")
            continue
        await write_routine(session, was.spec.model_copy(update={"parts": parts}), was)
        await _note_routine(session, thing, was.id)


def _names(part: object, one: ScriptBecomes | SkillBecomes) -> bool:
    if isinstance(one, ScriptBecomes):
        return isinstance(part, ScriptPart) and part.script == one.name
    return isinstance(part, SkillPart) and part.skill == one.name


async def _note_routine(session: AsyncSession, thing: ImportThing, routine_id: UUID) -> None:
    """As it is now: that was no change of yours."""
    query = select(ImportPiece.id).where(ImportPiece.id.in_(thing.piece_ids), ImportPiece.became_kind == "routine")
    became = Became(kind="routine", id=routine_id)
    decided = [
        Decided(piece_id=each, decision=Decision.KEPT, became=became)
        for each in (await session.execute(query)).scalars()
    ]
    if decided:
        await decide(session, decided)


class CantMakeCard(DecisionKind):
    name = CARD
    own_times = ("decide_by",)
    template = Template.CONFIRM
    stays = True

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return LeaveOutMaking(thing_id=UUID(card.matter_key.removeprefix(MATTER))) if yes else None

    @override
    async def carry_out(
        self,
        session: AsyncSession,
        client: SecretsClient,
        card: DecisionView,
        answer: AnyAnswer,
    ) -> Executed[Answered] | None:
        """Trying again changes nothing of yours, so no command does it."""
        if isinstance(answer, ConfirmAnswer) and not answer.confirmed:
            one = await one_to_make(session, UUID(card.matter_key.removeprefix(MATTER)))
            if one is not None and one.state == "failed":
                await try_again(session, one)
        return None


register_kind(CantMakeCard())
