"""
The tool that takes time off (features §7b, D119): an event of the user's own for each space, made at once or asked.

The model gives the days and the spaces. Whose calendar holds it, and whether Google has an out of office there, is found
by code.
"""

from datetime import date, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.auto_reply.opening import accounts_in, is_allowed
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


class ReplyOffer(BaseModel):
    """An account people may write to meanwhile. `allowed`: you may turn its automatic reply on, once the user says yes."""

    connection_id: UUID
    account: str
    allowed: bool


class SpaceOff(BaseModel):
    """
    `out_of_office`: of that kind in the calendar; otherwise an ordinary event, which counts the same in Jess.

    `replies`: the accounts to offer an automatic reply for.
    """

    space_id: UUID
    out_of_office: bool
    event: EffectResult
    replies: list[ReplyOffer] = []


class TimeOffResult(BaseModel):
    """What became of the event of each space."""

    spaces: list[SpaceOff]


# As `EffectResult`: code's own words and ids
declare(TimeOffResult, Whose.YOURS)
declare(ReplyOffer, Whose.YOURS)


async def _replies(session: AsyncSession, space_id: UUID) -> list[ReplyOffer]:
    found = await accounts_in(session, space_id)
    return [ReplyOffer(connection_id=each.id, account=each.name, allowed=is_allowed(each)) for each in found]


@tool(
    "time_off_add",
    "Take days off for the user, when they say they are off or away: nothing of those spaces is planned then. Give the"
    " ids of the spaces, from spaces_list: ask which when it isn't clear whether they are off work, off personal, or"
    " both. It adds an event for each to their calendar, at once or asked with a card: the answer says which. Google"
    " declines no meeting for it. To move or end it, move or cancel its event. When `replies` names an account and the"
    " user said nothing of it, offer in one line an automatic reply there, for mail_auto_reply.",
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
        replies = {each: await _replies(session, each) for each in new.space_ids}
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
        offered = [] if made.content.state == "failed" else replies[space_id]
        found.append(SpaceOff(space_id=space_id, out_of_office=away, event=made.content, replies=offered))
        said.append(made.said)
        card = card or made.decision_id
    return Result("; ".join(said), TimeOffResult(spaces=found), card)
