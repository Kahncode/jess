"""
The rituals Jess ships (features §10): the brief, the wrap and the weekly review, with the parts each starts with.

- **There from the start, and off**: you see them with their times on the onboarding's card, or on the card for something
  new when the instance was set up before. Keeping that card turns them on, but for those you turned off on it.
- **Yours from then on**, as any ritual. One you remove isn't shipped again.
- What is shipped works, so it goes on with no try of its own.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, time
from typing import Self
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.onboarding.progress import MarkState, OnboardingView, mark, read_onboarding
from jess.commands.rituals.hours import next_run, your_hours
from jess.commands.rituals.rows import get_ritual, list_rituals, write_ritual
from jess.commands.rituals.schedule import Follows, FollowsHours, Schedule
from jess.commands.rituals.spec import BuiltInPart, RitualPartSpec, RitualSpec, RitualView, Shipped
from jess.commands.runs.late import ALWAYS, LateLimit
from jess.commands.runs.registry import Outcome
from jess.commands.series import clock
from jess.db.models import Change
from jess.db.time_models import Routine, Wake
from jess.db.user import require_user

# The onboarding's step (web/src/routes/setup/steps.ts)
STEP = "routines"


@dataclass(frozen=True)
class _Ships:
    name: str
    schedule: Schedule
    parts: tuple[str, ...]
    answered: bool = False

    @property
    def spec(self) -> RitualSpec:
        parts = tuple(RitualPartSpec(part=BuiltInPart(kind=each)) for each in self.parts)
        return RitualSpec(name=self.name, schedule=self.schedule, answered=self.answered, parts=parts)


SHIPS = {
    Shipped.BRIEF: _Ships(
        "Morning brief",
        FollowsHours(follows=Follows.FIRST_WINDOW),
        (
            "brief.day",
            "brief.matters",
            "brief.answers",
            "brief.decide",
            "brief.since",
            "brief.waiting",
            "brief.coming",
        ),
    ),
    Shipped.WRAP: _Ships(
        "Evening wrap",
        FollowsHours(follows=Follows.WORK_END),
        ("wrap.done", "wrap.slipped", "wrap.questions", "wrap.send_list", "wrap.tomorrow"),
    ),
    Shipped.WEEKLY_REVIEW: _Ships(
        "Weekly review",
        FollowsHours(follows=Follows.WORK_WEEK_END),
        ("review.last_week", "review.loose_ends", "review.objectives", "review.plan"),
        answered=True,
    ),
}
# A brief is for the morning, and a wrap for its day (tech §3.4)
_USEFUL = {Shipped.BRIEF: LateLimit(until=time(12)), Shipped.WRAP: LateLimit(until=time())}

type Quiet = Callable[[AsyncSession, datetime], Awaitable[str | None]]
_QUIET: dict[Shipped, Quiet] = {}
# In place of only showing its parts: the ritual, and the run it is in
type Script = Callable[[AsyncSession, RitualView, UUID], Awaitable[Outcome]]
_SCRIPTS: dict[Shipped, Script] = {}


def late_limit(shipped: Shipped | None) -> LateLimit:
    return _USEFUL.get(shipped, ALWAYS) if shipped else ALWAYS


def title_of(ritual: RitualView) -> str:
    """Of its check-in: "Your evening wrap", or the name you gave it."""
    ships = SHIPS.get(ritual.shipped) if ritual.shipped else None
    return f"Your {ships.name.lower()}" if ships and ritual.name == ships.name else ritual.name


def quiet_when(shipped: Shipped, quiet: Quiet) -> None:
    """All it says, in one line, when there is nothing to tell; None: its parts speak."""
    _QUIET[shipped] = quiet


async def quiet_line(session: AsyncSession, ritual: RitualView, now: datetime) -> str | None:
    quiet = _QUIET.get(ritual.shipped) if ritual.shipped else None
    return None if quiet is None else await quiet(session, now)


def runs_by(shipped: Shipped, script: Script) -> None:
    """What its run does, when that is more than to show its parts."""
    _SCRIPTS[shipped] = script


def own_script(ritual: RitualView) -> Script | None:
    return _SCRIPTS.get(ritual.shipped) if ritual.shipped else None


async def shipped_ritual(session: AsyncSession, shipped: Shipped) -> RitualView | None:
    """As it is now. None: you removed it, or it isn't added yet."""
    return next((each for each in await list_rituals(session) if each.shipped is shipped), None)


class ShipRituals(Command[None]):
    """Add those that never were, off."""

    command = "rituals.ship"

    async def apply(self, session: AsyncSession) -> Done[None]:
        new = await _never_shipped(session)
        for each in new:
            await write_ritual(session, SHIPS[each].spec, None, each)
        names = " and the ".join(SHIPS[each].name.lower() for each in new)
        return Done(f"Prepared the {names}: they start once you keep them" if new else "Nothing to add", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls()


async def _never_shipped(session: AsyncSession) -> list[Shipped]:
    """One you removed left its trace: it was added once."""
    was = Change.after["shipped"].astext
    query = select(was).where(Change.table_name == "rituals", Change.before.is_(None), was.in_(list(SHIPS)))
    there = set((await session.execute(query)).scalars())
    return [each for each in SHIPS if each.value not in there]


async def ship(session: AsyncSession) -> None:
    if await _never_shipped(session):
        await execute(session, ShipRituals(), actor=Actor.JESS)


class NotShippedError(CommandError):
    code = "not_shipped"

    def __init__(self) -> None:
        super().__init__("Only the rituals I came with are kept or left out here")


async def turn_on(session: AsyncSession, ritual: RitualView) -> None:
    """In a command, for one that Jess ships: from its next time on."""
    routine_id, user_id = uuid.uuid7(), await require_user(session)
    await session.execute(insert(Routine).values(id=routine_id, user_id=user_id, name=ritual.routine))
    if (due_at := next_run(await your_hours(session), ritual, clock.now())) is not None:
        wake = {"id": uuid.uuid7(), "user_id": user_id, "kind": "routine", "routine_id": routine_id}
        await session.execute(insert(Wake).values(**wake, due_at=due_at))


class KeepShipped(Command[OnboardingView]):
    """The onboarding's card kept: those that never were on go on, but for the ones you turned off."""

    command = "rituals.keep_shipped"
    off: tuple[UUID, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[OnboardingView]:
        ours = [each for each in await list_rituals(session) if each.shipped is not None]
        if not set(self.off) <= {each.id for each in ours}:
            raise NotShippedError
        new = [each for each in ours if not each.is_on and each.id not in self.off]
        for each in new:
            # Locked: two answers to the card turn it on once
            if not (await get_ritual(session, each.id, lock=True)).is_on:
                await turn_on(session, each)
        await mark(session, STEP, MarkState.CONFIRMED, replace=True)
        said = f"Turned on {' and '.join(each.name for each in new)}" if new else "Kept your routines as they are"
        return Done(said, await read_onboarding(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await ship(session)
        return cls()
