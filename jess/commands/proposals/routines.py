"""A routine to add or change, proposed from a chat: the yes makes exactly what the card says."""

import hashlib
import textwrap
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command, CommandError, Done
from jess.commands.proposals.asking import ChangedSinceAskedError, propose
from jess.commands.routines.commands import AddRoutine, ChangeRoutine, example_routine, settle_pages
from jess.commands.routines.kinds import PART_KINDS
from jess.commands.routines.rows import get_routine, part_values
from jess.commands.routines.schedule import Follows, FollowsHours, Schedule
from jess.commands.routines.spec import OwnPart, PartSpec, RoutineSpec, RoutineView

_DAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")
_FOLLOWS = {
    Follows.FIRST_WINDOW: "When your first window of the day starts",
    Follows.WORK_END: "When work ends",
    Follows.WORK_WEEK_END: "Two hours before your work week ends",
}
_NEW_PAGES = {"each_time": "a new page each time, from", "each_week": "a new page each week, from", None: "on"}
# What fits in a fact, and how many a card holds
_LONG, _MOST = 200, 20


class RoutineWanted(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # None: a new routine
    routine_id: UUID | None = None
    routine: RoutineSpec


class TooLongToShowError(CommandError):
    status = 422
    code = "too_long_to_show"

    def __init__(self) -> None:
        super().__init__("This is more than a card can show whole: change less at once, or do it on the routine's page")


class ApprovedRoutine(Command[None]):
    """The routine on the card. Refused when it isn't as it was when Jess asked."""

    command = "proposals.change_routine"
    # None: a new one
    was: RoutineView | None
    to: RoutineSpec

    async def prepare(self, session: AsyncSession) -> None:
        await settle_pages(session, self.to)

    async def apply(self, session: AsyncSession) -> Done[None]:
        if self.was is None:
            done = await AddRoutine(routine=self.to).apply(session)
        else:
            now = await get_routine(session, self.was.id, lock=True)
            if now.spec != self.was.spec:
                raise ChangedSinceAskedError
            done = await ChangeRoutine(routine_id=self.was.id, routine=self.to).apply(session)
        return Done(done.summary, None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        routine = await example_routine(session)
        return cls(was=routine, to=routine.spec.model_copy(update={"name": "Money, once a month"}))


class RoutineKind(ApprovalKind):
    name = "proposals.routine"
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedRoutine):
            msg = f"{self.name} approves a change to a routine"
            raise TypeError(msg)
        name = action.was.name if action.was else action.to.name
        title = f'Add the routine "{name}"?' if action.was is None else f'Change the routine "{name}"?'
        yes = "Add" if action.was is None else "Change"
        return ApprovePayload(title=title, facts=_facts(action.was, action.to), yes_label=yes, no_label="Keep as is")


ROUTINE = register_kind(RoutineKind())


def _facts(was: RoutineView | None, to: RoutineSpec) -> list[Fact]:
    """All that changes, in full: the words of a part are what Jess will do."""
    found: list[tuple[str, str]] = []
    if was is not None and was.name != to.name:
        found.append(("New name", to.name))
    if was is None or was.schedule != to.schedule:
        found.append(("When", schedule_words(to.schedule)))
    if to.answered != (was is not None and was.answered):
        found.append(("Your parts", "A chat you answer" if to.answered else "A few lines, by itself"))
    before = {each.id: each for each in was.parts} if was else {}
    for each in to.parts:
        old = before.get(each.id) if each.id else None
        if old is None or old.part != each.part:
            found += _whole("New part" if old is None else f'Change "{old.name}"'[:_LONG], _part_words(each.part))
        if each.is_on != (old is None or old.is_on):
            found.append(("Turn on" if each.is_on else "Turn off", _name(each.part)))
    kept = [each.id for each in to.parts if each.id is not None]
    found += [("Take out", each.name) for key, each in before.items() if key not in kept]
    if was is not None and _moved([each.id for each in was.parts], [each.id for each in to.parts]):
        found += _whole("In this order", ", ".join(_name(each.part) for each in to.parts))
    return [Fact(label=label, value=value) for label, value in found]


def _moved(before: list[UUID], after: list[UUID | None]) -> bool:
    """Whether the parts that stay changed their order, or a new one isn't last."""
    stay = [each for each in before if each in after]
    return after[: len(stay)] != stay


def _name(part: PartSpec) -> str:
    if isinstance(part, OwnPart):
        return part.name
    kind = PART_KINDS.get(part.kind)
    return kind.label if kind else part.kind


def _part_words(part: PartSpec) -> str:
    if not isinstance(part, OwnPart):
        settings = ", ".join(f"{name}: {value}" for name, value in part.settings.items())
        return f"{_name(part)}{f' ({settings})' if settings else ''}"
    kept = part.kept_on
    page = f". Kept {_NEW_PAGES[kept.new]} {kept.page}" if kept else ""
    return f'{part.name}: "{part.words}"{page}'


def _whole(label: str, text: str) -> list[tuple[str, str]]:
    """In as many facts as it takes: nothing of it is cut."""
    pieces = textwrap.wrap(text, _LONG, break_on_hyphens=False)
    return [(label if number == 0 else "And", piece) for number, piece in enumerate(pieces)]


def schedule_words(schedule: Schedule) -> str:
    if isinstance(schedule, FollowsHours):
        return _FOLLOWS[schedule.follows]
    days = ", ".join(_DAYS[day] for day in schedule.days)
    if schedule.monthly:
        days = "The first of each month of: " + days
    elif len(schedule.days) == len(_DAYS):
        days = "Every day"
    return f"{days} at {schedule.at:%H:%M}"


async def propose_routine(session: AsyncSession, wanted: RoutineWanted) -> DecisionView | None:
    """Ask for it. None when there is nothing to ask: it is so already, or you said no to this very change."""
    was = None if wanted.routine_id is None else await get_routine(session, wanted.routine_id)
    if was is not None and was.spec == wanted.routine:
        return None
    # What the yes would refuse is refused now, to whoever asks for it
    await settle_pages(session, wanted.routine)
    await part_values(session, wanted.routine, was)
    if len(_facts(was, wanted.routine)) > _MOST:
        raise TooLongToShowError
    digest = hashlib.sha256(wanted.routine.model_dump_json().encode()).hexdigest()[:32]
    return await propose(session, ROUTINE, ApprovedRoutine(was=was, to=wanted.routine), str(was.id) if was else digest)
