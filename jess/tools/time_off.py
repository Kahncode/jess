"""
The tool that takes time off (features §7b, D119): an event of the user's own for each space, made at once or asked.

The model gives the days and the spaces. Whose calendar holds it, and whether Google has an out of office there, is found
by code.
"""

from datetime import date, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from jess.commands.brain.in_runs import NotSaidError, find_said, run_at_work
from jess.commands.effects.requesting import DeclinedError, RequestEffect
from jess.commands.time_off.adding import NO_OUT_OF_OFFICE, Asked, RecordTimeOff, find_places, time_off
from jess.outside.sources import Whose, declare
from jess.tools.effects import EffectResult, run_effect
from jess.tools.own_events import Name, Text
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool

_MOST_DAYS = 366


def _once(spaces: list[UUID]) -> list[UUID]:
    return list(dict.fromkeys(spaces))


class NewTimeOff(BaseModel):
    """
    `first` and `last`: whole days, both off. `space_ids`: off work, off personal life, or both.

    `words`: what the user said is fine meanwhile, when they said so, copied word for word from one message of theirs:
    Jess then asks them to confirm the rules it makes of them.
    """

    model_config = ConfigDict(extra="forbid")
    first: date
    last: date
    space_ids: Annotated[list[UUID], Field(min_length=1, max_length=10), AfterValidator(_once)]
    title: Name = "Out of office"
    words: Text = ""

    @model_validator(mode="after")
    def _forward(self) -> Self:
        if self.last < self.first:
            msg = "The last day is before the first"
            raise ValueError(msg)
        if (self.last - self.first).days >= _MOST_DAYS:
            msg = "Time off is a year at most"
            raise ValueError(msg)
        return self


class SpaceOff(BaseModel):
    """`out_of_office`: of that kind in the calendar; otherwise an ordinary event, which counts the same in Jess."""

    space_id: UUID
    out_of_office: bool
    event: EffectResult


class TimeOffResult(BaseModel):
    """What became of the event of each space."""

    spaces: list[SpaceOff]


# As `EffectResult`: code's own words and ids
declare(TimeOffResult, Whose.YOURS)


@tool(
    "time_off_add",
    "Take days off for the user, when they say they are off or away: nothing of those spaces is planned then. Give the"
    " ids of the spaces, from spaces_list: ask which when it isn't clear whether they are off work, off personal, or"
    " both. It adds an event for each to their calendar, at once or asked with a card: the answer says which. Google"
    " declines no meeting for it. To move or end it, move or cancel its event.",
    NewTimeOff,
    answers=TimeOffResult,
    given_to=NOT_SUB_RUNS,
    commands=(RequestEffect, RecordTimeOff),
)
async def add(call: Call, new: NewTimeOff) -> Result:
    async with call.transaction() as session:
        if new.words:
            # Kept and read back as the user's own, so never what the run read elsewhere
            run = await run_at_work(session)
            if run is None or await find_said(session, run, new.words) is None:
                raise NotSaidError
        places = await find_places(session, new.space_ids)
    asked = Asked(new.first, new.last + timedelta(days=1), new.title, new.words)
    found, said, card = list[SpaceOff](), list[str](), None
    for space_id, place in places.items():
        away = place.may_be_out_of_office
        try:
            made = await run_effect(call, time_off(asked, space_id, place, out_of_office=away))
            assert isinstance(made.content, EffectResult)  # noqa: S101 - what it answers
            if away and made.content.problem == NO_OUT_OF_OFFICE:
                # Google said no, so nothing was written. After no answer at all, nothing else is tried
                away = False
                made = await run_effect(call, time_off(asked, space_id, place, out_of_office=False))
        except DeclinedError as error:
            # A no to one space says nothing of the others
            if len(places) == 1:
                raise
            made = Result(f"Declined: {place.space}", EffectResult(state="failed", problem=str(error)))
        assert isinstance(made.content, EffectResult)  # noqa: S101
        found.append(SpaceOff(space_id=space_id, out_of_office=away, event=made.content))
        said.append(made.said)
        card = card or made.decision_id
    return Result("; ".join(said), TimeOffResult(spaces=found), card)
