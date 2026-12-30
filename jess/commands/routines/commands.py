"""Your routines, made and changed by you (D156). A run may only ask for a change (`jess.commands.proposals.routines`)."""

from datetime import time
from typing import Self
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.recorded import settle
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.routines.rows import get_routine, routine_of, write_routine
from jess.commands.routines.schedule import AtTime, Follows, FollowsHours
from jess.commands.routines.spec import OwnPart, RoutinePartSpec, RoutineSpec, RoutineView
from jess.db.routine_models import MadeRoutine, RoutinePart
from jess.db.time_models import Routine


async def settle_pages(session: AsyncSession, routine: RoutineSpec) -> None:
    """A page you wrote on the server by hand is known to Jess once it is recorded."""
    if any(isinstance(each.part, OwnPart) and each.part.kept_on for each in routine.parts):
        await settle(session)


class AddRoutine(Command[RoutineView]):
    """A routine of your own. Off until it ran once and you saw the result, as any routine."""

    command = "routines.add"
    routine: RoutineSpec
    # In a chat, by a card: it goes on with your yes to what its first run gave (`first_run`)
    asked: bool = False

    async def prepare(self, session: AsyncSession) -> None:
        await settle_pages(session, self.routine)

    async def apply(self, session: AsyncSession) -> Done[RoutineView]:
        routine_id = await write_routine(session, self.routine, None, asked=self.asked)
        summary = f'Added the routine "{self.routine.name}". It goes on once you tried it'
        return Done(summary, await get_routine(session, routine_id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        schedule = AtTime(at=time(10), days=(5,), monthly=True)
        part = OwnPart(name="What did I spend on", words="Go through my spending list with me")
        return cls(routine=RoutineSpec(name="Look at money", schedule=schedule, parts=(RoutinePartSpec(part=part),)))


async def example_routine(session: AsyncSession) -> RoutineView:
    return (await execute(session, await AddRoutine.example(session), actor=Actor.YOU)).value


class ChangeRoutine(Command[RoutineView]):
    """The routine as it is from now: its name, its time and its parts are all replaced."""

    command = "routines.change"
    routine_id: UUID
    routine: RoutineSpec

    async def prepare(self, session: AsyncSession) -> None:
        await settle_pages(session, self.routine)

    async def apply(self, session: AsyncSession) -> Done[RoutineView]:
        was = await get_routine(session, self.routine_id, lock=True)
        await write_routine(session, self.routine, was)
        now = await get_routine(session, self.routine_id)
        return Done(_said(was, now), now)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        routine = await example_routine(session)
        added = RoutinePartSpec(part=OwnPart(name="What to save for", words="Ask me one thing I want to save for"))
        changed = {"schedule": FollowsHours(follows=Follows.WORK_END), "parts": (added, *routine.spec.parts)}
        return cls(routine_id=routine.id, routine=routine.spec.model_copy(update=changed))


def _said(was: RoutineView, now: RoutineView) -> str:
    """What changed, by name: Activity and Undo say it."""
    before, after = {each.id: each for each in was.parts}, {each.id: each for each in now.parts}
    said = [f'took out "{before[each].name}"' for each in before if each not in after]
    said += [f'added "{after[each].name}"' for each in after if each not in before]
    for each in (each for each in before if each in after):
        if before[each].is_on != after[each].is_on:
            said.append(f'turned {"on" if after[each].is_on else "off"} "{after[each].name}"')
        if before[each].part != after[each].part:
            said.append(f'changed "{after[each].name}"')
    if [each for each in before if each in after] != [each for each in after if each in before]:
        said.append("changed the order")
    if was.schedule != now.schedule:
        said.append("changed when it runs")
    if not said:
        return f'Changed the routine "{now.name}"'
    return f'In the routine "{now.name}", {", ".join(said)}'


class RemoveRoutine(Command[None]):
    """What it showed stays with its runs."""

    command = "routines.remove"
    routine_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        was = await get_routine(session, self.routine_id, lock=True)
        await session.execute(delete(Routine).where(Routine.name == routine_of(was.id)))
        await session.execute(delete(RoutinePart).where(RoutinePart.routine_id == was.id))
        await session.execute(delete(MadeRoutine).where(MadeRoutine.id == was.id))
        return Done(f'Removed the routine "{was.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(routine_id=(await example_routine(session)).id)
