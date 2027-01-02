"""
The routines Jess ships (features §10): the brief, the wrap and the two reviews, with the parts each starts with.

- **There from the start, and off**: you see them with their times on the onboarding's card, or on the card for something
  new when the instance was set up before. Keeping that card turns them on, but for those you turned off on it.
- **Yours from then on**, as any routine. One you remove isn't shipped again.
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

from jess.commands.layer import Actor, ChangeSetRow, Command, CommandError, Done, execute, recording
from jess.commands.onboarding.progress import MarkState, OnboardingView, mark, read_onboarding
from jess.commands.routines.hours import next_run, your_hours
from jess.commands.routines.rows import get_routine, list_routines, write_routine
from jess.commands.routines.schedule import Follows, FollowsHours, Schedule
from jess.commands.routines.spec import BuiltInPart, RoutinePartSpec, RoutineSpec, RoutineView, Shipped
from jess.commands.runs.late import ALWAYS, LateLimit
from jess.commands.runs.registry import Outcome
from jess.commands.series import clock
from jess.db.models import Change
from jess.db.time_models import Routine, Wake
from jess.db.user import require_user

# The part a later release added to the weekly review (`jess.commands.coaching`)
COACHING = "coaching"
# One that the weekly review of a still earlier release doesn't have
GOALS = "review.goals"
# The onboarding's step (web/src/routes/setup/steps.ts)
STEP = "routines"


@dataclass(frozen=True)
class _Ships:
    name: str
    schedule: Schedule
    parts: tuple[str, ...]
    answered: bool = False
    length_min: int | None = None

    @property
    def spec(self) -> RoutineSpec:
        parts = tuple(RoutinePartSpec(part=BuiltInPart(kind=each)) for each in self.parts)
        said = {"name": self.name, "schedule": self.schedule, "answered": self.answered}
        return RoutineSpec(**said, length_min=self.length_min, parts=parts)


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
        (
            "wrap.done",
            "wrap.began",
            "wrap.slipped",
            "wrap.no_notes",
            "wrap.questions",
            "wrap.send_list",
            "wrap.tomorrow",
        ),
    ),
    Shipped.WEEKLY_REVIEW: _Ships(
        "Weekly review",
        FollowsHours(follows=Follows.WORK_WEEK_END),
        ("review.last_week", GOALS, "review.loose_ends", "review.objectives", COACHING, "review.plan"),
        answered=True,
        length_min=30,
    ),
    Shipped.GOALS_REVIEW: _Ships(
        "Goals review",
        FollowsHours(follows=Follows.QUARTER_END),
        ("goals_review.year", "goals_review.last_quarter", "goals_review.stalled", "goals_review.next_quarter"),
        answered=True,
        length_min=120,
    ),
}
# A brief is for the morning, and a wrap for its day (tech §3.4)
_USEFUL = {Shipped.BRIEF: LateLimit(until=time(12)), Shipped.WRAP: LateLimit(until=time())}

type Quiet = Callable[[AsyncSession, datetime], Awaitable[str | None]]
_QUIET: dict[Shipped, Quiet] = {}
# In place of only showing its parts: the routine, and the run it is in
type Script = Callable[[AsyncSession, RoutineView, UUID], Awaitable[Outcome]]
_SCRIPTS: dict[Shipped, Script] = {}


def late_limit(shipped: Shipped | None) -> LateLimit:
    return _USEFUL.get(shipped, ALWAYS) if shipped else ALWAYS


def title_of(routine: RoutineView) -> str:
    """Of its check-in: "Your evening wrap", or the name you gave it."""
    ships = SHIPS.get(routine.shipped) if routine.shipped else None
    return f"Your {ships.name.lower()}" if ships and routine.name == ships.name else routine.name


def quiet_when(shipped: Shipped, quiet: Quiet) -> None:
    """All it says, in one line, when there is nothing to tell; None: its parts speak."""
    _QUIET[shipped] = quiet


async def quiet_line(session: AsyncSession, routine: RoutineView, now: datetime) -> str | None:
    quiet = _QUIET.get(routine.shipped) if routine.shipped else None
    return None if quiet is None else await quiet(session, now)


def runs_by(shipped: Shipped, script: Script) -> None:
    """What its run does, when that is more than to show its parts."""
    _SCRIPTS[shipped] = script


def own_script(routine: RoutineView) -> Script | None:
    return _SCRIPTS.get(routine.shipped) if routine.shipped else None


async def shipped_routine(session: AsyncSession, shipped: Shipped) -> RoutineView | None:
    """As it is now. None: you removed it, or it isn't added yet."""
    return next((each for each in await list_routines(session) if each.shipped is shipped), None)


class ShipRoutines(Command[None]):
    """Add those that never were, off."""

    command = "routines.ship"

    async def apply(self, session: AsyncSession) -> Done[None]:
        new = await _never_shipped(session)
        for each in new:
            await write_routine(session, SHIPS[each].spec, None, each)
        names = " and the ".join(SHIPS[each].name.lower() for each in new)
        return Done(f"Prepared the {names}: they start once you keep them" if new else "Nothing to add", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls()


async def _never_shipped(session: AsyncSession) -> list[Shipped]:
    """One you removed left its trace: it was added once."""
    was = Change.after["shipped"].astext
    query = select(was).where(Change.table_name == "made_routines", Change.before.is_(None), was.in_(list(SHIPS)))
    there = set((await session.execute(query)).scalars())
    return [each for each in SHIPS if each.value not in there]


class AddCoaching(Command[None]):
    """
    The coaching, in the weekly review of an instance set up before it, in its place.

    Once, and never in a review whose parts you changed: you add it on its page, with the other parts there are.
    """

    command = "routines.add_coaching"

    async def apply(self, session: AsyncSession) -> Done[None]:
        if (review := await _review_without_coaching(session)) is None:
            return Done("Nothing to add", None)
        await get_routine(session, review.id, lock=True)
        parts = {each.part.kind: each for each in review.spec.parts if isinstance(each.part, BuiltInPart)}
        new = RoutinePartSpec(part=BuiltInPart(kind=COACHING))
        shipped = SHIPS[Shipped.WEEKLY_REVIEW].parts
        now = tuple(parts.get(each, new) for each in shipped if each in parts or each == COACHING)
        await write_routine(session, review.spec.model_copy(update={"parts": now}), review)
        return Done(f'Added "Coaching" to the routine "{review.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        before = tuple(
            each for each in SHIPS[Shipped.WEEKLY_REVIEW].spec.parts if each.part != BuiltInPart(kind=COACHING)
        )
        spec = SHIPS[Shipped.WEEKLY_REVIEW].spec.model_copy(update={"parts": before})
        async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Prepared the weekly review")):
            await write_routine(session, spec, None, Shipped.WEEKLY_REVIEW)
        return cls()


async def _review_without_coaching(session: AsyncSession) -> RoutineView | None:
    """As an earlier release shipped it, and nobody changed its parts, nor ever had this one in it."""
    review = await shipped_routine(session, Shipped.WEEKLY_REVIEW)
    if review is None or not all(each.is_on for each in review.parts):
        return None
    now = [each.part for each in review.parts]
    ours = SHIPS[Shipped.WEEKLY_REVIEW].parts
    missing = {each for each in ours if BuiltInPart(kind=each) not in now}
    if not {COACHING} <= missing <= {COACHING, GOALS} or now != [
        BuiltInPart(kind=each) for each in ours if each not in missing
    ]:
        return None
    # One that was there is one you took out
    kind = Change.after["kind"].astext
    was = select(Change.id).where(Change.table_name == "routine_parts", kind.in_(missing))
    return None if (await session.execute(was.limit(1))).first() else review


async def ship(session: AsyncSession) -> None:
    """What this release brings, once."""
    if await _never_shipped(session):
        await execute(session, ShipRoutines(), actor=Actor.JESS)
    if await _review_without_coaching(session) is not None:
        await execute(session, AddCoaching(), actor=Actor.JESS)


class NotShippedError(CommandError):
    code = "not_shipped"

    def __init__(self) -> None:
        super().__init__("Only the routines I came with are kept or left out here")


async def turn_on(session: AsyncSession, routine: RoutineView) -> None:
    """In a command, for one that Jess ships: from its next time on."""
    routine_id, user_id = uuid.uuid7(), await require_user(session)
    await session.execute(insert(Routine).values(id=routine_id, user_id=user_id, name=routine.runs_as))
    if (due_at := next_run(await your_hours(session), routine, clock.now())) is not None:
        wake = {"id": uuid.uuid7(), "user_id": user_id, "kind": "routine", "routine_id": routine_id}
        await session.execute(insert(Wake).values(**wake, due_at=due_at))


class KeepShipped(Command[OnboardingView]):
    """The onboarding's card kept: those that never were on go on, but for the ones you turned off."""

    command = "routines.keep_shipped"
    off: tuple[UUID, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[OnboardingView]:
        ours = [each for each in await list_routines(session) if each.shipped is not None]
        if not set(self.off) <= {each.id for each in ours}:
            raise NotShippedError
        new = [each for each in ours if not each.is_on and each.id not in self.off]
        for each in new:
            # Locked: two answers to the card turn it on once
            if not (await get_routine(session, each.id, lock=True)).is_on:
                await turn_on(session, each)
        await mark(session, STEP, MarkState.CONFIRMED, replace=True)
        said = f"Turned on {' and '.join(each.name for each in new)}" if new else "Kept your routines as they are"
        return Done(said, await read_onboarding(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await ship(session)
        return cls()
