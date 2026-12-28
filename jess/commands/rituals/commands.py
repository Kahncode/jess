"""Your rituals, made and changed by you (D156). A run may only ask for a change (`jess.commands.proposals.rituals`)."""

from datetime import time
from typing import Self
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.recorded import settle
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.rituals.rows import get_ritual, routine_of, write_ritual
from jess.commands.rituals.schedule import AtTime, Follows, FollowsHours
from jess.commands.rituals.spec import OwnPart, RitualPartSpec, RitualSpec, RitualView
from jess.db.ritual_models import Ritual, RitualPart
from jess.db.time_models import Routine


async def settle_pages(session: AsyncSession, ritual: RitualSpec) -> None:
    """A page you wrote on the server by hand is known to Jess once it is recorded."""
    if any(isinstance(each.part, OwnPart) and each.part.kept_on for each in ritual.parts):
        await settle(session)


class AddRitual(Command[RitualView]):
    """A ritual of your own. Off until it ran once and you saw the result, as any routine."""

    command = "rituals.add"
    ritual: RitualSpec

    async def prepare(self, session: AsyncSession) -> None:
        await settle_pages(session, self.ritual)

    async def apply(self, session: AsyncSession) -> Done[RitualView]:
        ritual_id = await write_ritual(session, self.ritual, None)
        summary = f'Added the ritual "{self.ritual.name}". It goes on once you tried it'
        return Done(summary, await get_ritual(session, ritual_id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        schedule = AtTime(at=time(10), days=(5,), monthly=True)
        part = OwnPart(name="What did I spend on", words="Go through my spending list with me")
        return cls(ritual=RitualSpec(name="Look at money", schedule=schedule, parts=(RitualPartSpec(part=part),)))


async def example_ritual(session: AsyncSession) -> RitualView:
    return (await execute(session, await AddRitual.example(session), actor=Actor.YOU)).value


class ChangeRitual(Command[RitualView]):
    """The ritual as it is from now: its name, its time and its parts are all replaced."""

    command = "rituals.change"
    ritual_id: UUID
    ritual: RitualSpec

    async def prepare(self, session: AsyncSession) -> None:
        await settle_pages(session, self.ritual)

    async def apply(self, session: AsyncSession) -> Done[RitualView]:
        was = await get_ritual(session, self.ritual_id, lock=True)
        await write_ritual(session, self.ritual, was)
        now = await get_ritual(session, self.ritual_id)
        return Done(_said(was, now), now)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        ritual = await example_ritual(session)
        added = RitualPartSpec(part=OwnPart(name="What to save for", words="Ask me one thing I want to save for"))
        changed = {"schedule": FollowsHours(follows=Follows.WORK_END), "parts": (added, *ritual.spec.parts)}
        return cls(ritual_id=ritual.id, ritual=ritual.spec.model_copy(update=changed))


def _said(was: RitualView, now: RitualView) -> str:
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
        return f'Changed the ritual "{now.name}"'
    return f'In the ritual "{now.name}", {", ".join(said)}'


class RemoveRitual(Command[None]):
    """What it showed stays with its runs."""

    command = "rituals.remove"
    ritual_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        was = await get_ritual(session, self.ritual_id, lock=True)
        await session.execute(delete(Routine).where(Routine.name == routine_of(was.id)))
        await session.execute(delete(RitualPart).where(RitualPart.ritual_id == was.id))
        await session.execute(delete(Ritual).where(Ritual.id == was.id))
        return Done(f'Removed the ritual "{was.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(ritual_id=(await example_ritual(session)).id)
