"""When a person can be reached, proposed from what you said in a chat: your yes sets exactly the hours on the card."""

from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.people.hours import SetPersonHours
from jess.commands.people.views import PersonHours, PersonView, read_person
from jess.commands.proposals.asking import ChangedSinceAskedError, propose
from jess.commands.scheduling.hours import Hours
from jess.commands.scheduling.opening import NewOpening

_FACT_LENGTH = 200
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class PersonHoursWanted(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    person_id: UUID
    opening: NewOpening


class ApprovedPersonHours(Command[PersonView]):
    """The hours on the card. Refused when the person's aren't as the card said they were."""

    command = "proposals.set_person_hours"
    only_yours = True
    person_id: UUID
    # As the card says it
    name: str
    was: PersonHours | None
    to: NewOpening

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        if (await read_person(session, self.person_id)).hours != self.was:
            raise ChangedSinceAskedError
        return await SetPersonHours(person_id=self.person_id, opening=self.to).apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        known = await SetPersonHours.example(session)
        person = (await execute(session, known, actor=Actor.YOU)).value
        to = known.opening.model_copy(update={"time_zone": "Europe/London"})
        return cls(person_id=person.id, name=person.name, was=person.hours, to=to)


class PersonHoursKind(ApprovalKind):
    name = "proposals.person_hours"
    own_times = ("expires_at",)
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedPersonHours):
            msg = f"{self.name} approves when a person can be reached"
            raise TypeError(msg)
        facts = [Fact(label="Person", value=action.name[:_FACT_LENGTH])]
        if action.was is not None:
            facts.append(Fact(label="Now", value=_said(action.was.hours)))
            facts.append(Fact(label="Time zone now", value=action.was.time_zone))
        facts.append(Fact(label="New" if action.was else "Hours", value=_said(action.to.hours)))
        facts.append(Fact(label="Their time zone", value=action.to.time_zone))
        return ApprovePayload(
            title="Set when they can be reached?", facts=facts, yes_label="Set", no_label="Keep as is"
        )


def _said(hours: Hours) -> str:
    """Every range, or how many more there are: a yes is never to hours the card leaves out without a word."""
    ranges = [f"{_DAYS[each.day]} {each.starts:%H:%M} to {each.ends:%H:%M}" for each in hours.weekly]
    for each in hours.dates:
        on = [f"{one.starts:%H:%M} to {one.ends:%H:%M}" for one in each.ranges]
        ranges.append(f"{each.on.isoformat()} {' and '.join(on) or 'not at all'}")
    said = ", ".join(ranges)
    while len(said) > _FACT_LENGTH:
        ranges.pop()
        total = len(hours.weekly) + len(hours.dates)
        said = f"{', '.join(ranges)} and {total - len(ranges)} more"
    return said


PERSON_HOURS = register_kind(PersonHoursKind())


async def propose_person_hours(session: AsyncSession, wanted: PersonHoursWanted) -> DecisionView | None:
    """None when there is nothing to ask: they are so already, or you said no."""
    person = await read_person(session, wanted.person_id)
    if person.hours is not None and dict(person.hours) == dict(wanted.opening):
        return None
    action = ApprovedPersonHours(person_id=person.id, name=person.name, was=person.hours, to=wanted.opening)
    return await propose(session, PERSON_HOURS, action, str(person.id))
