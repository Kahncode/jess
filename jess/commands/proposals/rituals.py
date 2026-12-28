"""A ritual to add or change, proposed from a chat: the yes makes exactly what the card says."""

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
from jess.commands.rituals.commands import AddRitual, ChangeRitual, example_ritual, settle_pages
from jess.commands.rituals.kinds import PART_KINDS
from jess.commands.rituals.rows import get_ritual, part_values
from jess.commands.rituals.schedule import Follows, FollowsHours, Schedule
from jess.commands.rituals.spec import OwnPart, PartSpec, RitualSpec, RitualView

_DAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")
_FOLLOWS = {
    Follows.FIRST_WINDOW: "When your first window of the day starts",
    Follows.WORK_END: "When work ends",
    Follows.WORK_WEEK_END: "Two hours before your work week ends",
}
_NEW_PAGES = {"each_time": "a new page each time, from", "each_week": "a new page each week, from", None: "on"}
# What fits in a fact, and how many a card holds
_LONG, _MOST = 200, 20


class RitualWanted(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # None: a new ritual
    ritual_id: UUID | None = None
    ritual: RitualSpec


class TooLongToShowError(CommandError):
    status = 422
    code = "too_long_to_show"

    def __init__(self) -> None:
        super().__init__("This is more than a card can show whole: change less at once, or do it on the ritual's page")


class ApprovedRitual(Command[None]):
    """The ritual on the card. Refused when it isn't as it was when Jess asked."""

    command = "proposals.change_ritual"
    # None: a new one
    was: RitualView | None
    to: RitualSpec

    async def prepare(self, session: AsyncSession) -> None:
        await settle_pages(session, self.to)

    async def apply(self, session: AsyncSession) -> Done[None]:
        if self.was is None:
            done = await AddRitual(ritual=self.to).apply(session)
        else:
            now = await get_ritual(session, self.was.id, lock=True)
            if now.spec != self.was.spec:
                raise ChangedSinceAskedError
            done = await ChangeRitual(ritual_id=self.was.id, ritual=self.to).apply(session)
        return Done(done.summary, None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        ritual = await example_ritual(session)
        return cls(was=ritual, to=ritual.spec.model_copy(update={"name": "Money, once a month"}))


class RitualKind(ApprovalKind):
    name = "proposals.ritual"
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedRitual):
            msg = f"{self.name} approves a change to a ritual"
            raise TypeError(msg)
        name = action.was.name if action.was else action.to.name
        title = f'Add the ritual "{name}"?' if action.was is None else f'Change the ritual "{name}"?'
        yes = "Add" if action.was is None else "Change"
        return ApprovePayload(title=title, facts=_facts(action.was, action.to), yes_label=yes, no_label="Keep as is")


RITUAL = register_kind(RitualKind())


def _facts(was: RitualView | None, to: RitualSpec) -> list[Fact]:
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


async def propose_ritual(session: AsyncSession, wanted: RitualWanted) -> DecisionView | None:
    """Ask for it. None when there is nothing to ask: it is so already, or you said no to this very change."""
    was = None if wanted.ritual_id is None else await get_ritual(session, wanted.ritual_id)
    if was is not None and was.spec == wanted.ritual:
        return None
    # What the yes would refuse is refused now, to whoever asks for it
    await settle_pages(session, wanted.ritual)
    await part_values(session, wanted.ritual, was)
    if len(_facts(was, wanted.ritual)) > _MOST:
        raise TooLongToShowError
    digest = hashlib.sha256(wanted.ritual.model_dump_json().encode()).hexdigest()[:32]
    return await propose(session, RITUAL, ApprovedRitual(was=was, to=wanted.ritual), str(was.id) if was else digest)
