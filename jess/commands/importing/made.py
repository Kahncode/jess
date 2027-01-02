"""
Once the scripts and the skills of a routine you kept are in use (features §4b): what each became, and one card to try it.

Trying it runs it once, and what it gave comes with **Turn it on**, as for any routine you asked for (`routines.first_run`).
"""

from hashlib import sha256
from typing import Any, Self, override
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import Answered, DecisionView, database_now
from jess.commands.importing.becoming import BECOMES
from jess.commands.importing.cleanup import keep_up
from jess.commands.importing.making import kept_work, one_to_make
from jess.commands.importing.proposing import CARD_WITHIN
from jess.commands.importing.work import RoutineBecomes
from jess.commands.imports.deciding import Became, Decided, decide
from jess.commands.imports.views import Decision
from jess.commands.layer import Actor, Command, Done, Executed, execute
from jess.commands.library.recorded import settle
from jess.commands.library.services import waiting
from jess.commands.routines.rows import list_routines
from jess.commands.routines.spec import RoutineView, ScriptPart
from jess.commands.runs.starting import try_routine
from jess.commands.secrets.client import SecretsClient
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.library_models import LibraryFile
from jess.db.models import Decision as DecisionRow
from jess.db.skill_models import SkillRow
from jess.library.tree import script_path

CARD, MATTER = "imports.routine_ready", "import_ready:"
_NAME = 60


class NoteMade(Command[None]):
    """What the pieces of a thing you kept became, once it is in use, for the next import of the same source."""

    command = "imports.made"
    thing_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        one = await one_to_make(session, self.thing_id)
        if one is None:
            return Done("It was taken back", None)
        kind, name = one.becomes.kind, one.becomes.name
        query = select(LibraryFile.id).where(LibraryFile.path == script_path(name))
        query = query if kind == "script" else select(SkillRow.id).where(SkillRow.name == name)
        if (made_id := (await session.execute(query)).scalar_one_or_none()) is not None:
            pieces = select(ImportPiece).where(ImportPiece.id.in_(one.thing.piece_ids))
            became = Became(kind=kind, id=made_id)
            # The text of a job may hold its script too: it is the routine's
            decided = [
                Decided(piece_id=each.id, decision=Decision.KEPT, became=became)
                for each in (await session.execute(pieces.execution_options(populate_existing=True))).scalars()
                if each.became_kind in {None, kind} and each.decision == Decision.KEPT
            ]
            if decided:
                await decide(session, decided, answers_too=False)
        return Done(f"Made the {kind} {name} from what you kept of an import", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_made  # noqa: PLC0415 - examples use the commands

        return cls(thing_id=await example_made(session))


async def after_making(session: AsyncSession, row: ImportRow) -> None:
    """Tell of each routine that can be tried now, once, and say in the task to clean up what runs here since."""
    routines = {each.id: each for each in await list_routines(session)}
    kept = [BECOMES.validate_python(each.becomes) for each in await kept_work(session, row.id)]
    ids = [each.same_as for each in kept if isinstance(each, RoutineBecomes) and each.same_as]
    ours = [routines[each] for each in ids if each in routines]
    for routine in ours:
        if not routine.is_on and routine.asked and await _is_ready(session, routine):
            await _tell(session, routine)
    if ours:
        await keep_up(session, row)


async def _is_ready(session: AsyncSession, routine: RoutineView) -> bool:
    """All it runs is in use, and reaches only what you allowed."""
    parts = [each for each in routine.parts if each.is_on]
    if not parts or any(each.part_gone for each in parts):
        return False
    scripts = {each.part.script for each in parts if isinstance(each.part, ScriptPart)}
    return not scripts or not scripts & (await waiting(session, (await settle(session)).in_use)).keys()


async def _tell(session: AsyncSession, routine: RoutineView) -> None:
    # Once for what it runs: another import may change that
    parts = " ".join(sorted(str(each.id) for each in routine.parts))
    matter, material = f"{MATTER}{routine.id}", sha256(parts.encode()).hexdigest()
    query = select(DecisionRow.id).where(DecisionRow.matter_key == matter, DecisionRow.material == material)
    if (await session.execute(query.limit(1))).first() is not None:
        return
    payload = ConfirmPayload(
        title=f'"{routine.name[:_NAME]}" is ready. Try it?',
        line="It runs once, and you see what it gives. It goes on when you say so.",
        yes_label="Try it",
        no_label="Later",
    )
    card = RaiseDecision(
        kind=CARD,
        matter_key=matter,
        material=material,
        payload=payload,
        decide_by=await database_now(session) + CARD_WITHIN,
    )
    await execute(session, card, actor=Actor.JESS)


class ReadyCard(DecisionKind):
    name = CARD
    own_times = ("decide_by",)
    template = Template.CONFIRM
    stays = True

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        return None

    @override
    async def carry_out(
        self,
        session: AsyncSession,
        client: SecretsClient,
        card: DecisionView,
        answer: AnyAnswer,
    ) -> Executed[Answered] | None:
        """A try changes nothing of yours, so there is nothing of it to undo: no command does it."""
        if isinstance(answer, ConfirmAnswer) and answer.confirmed:
            routine_id = UUID(card.matter_key.removeprefix(MATTER))
            routine = next((each for each in await list_routines(session) if each.id == routine_id), None)
            # It may be on, or gone, by now
            if routine is not None and not routine.is_on:
                await try_routine(session, routine.runs_as)
        return None


register_kind(ReadyCard())
