"""
The tools that change who is invited to the user's own events (D39): each always reaches someone, so it asks with a card.

The model gives addresses. Whom Google emails, the guests there already included, is read by code.
"""

from typing import Annotated

from pydantic import Field

from jess.commands.own_events.inviting import MOST_INVITED, AddGuests, RemoveGuests
from jess.tools.effects import EffectResult, run_effect
from jess.tools.own_events import WRITES, EventNamed, Invited, existing, found_event, others
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool


class GuestsNamed(EventNamed):
    guests: Annotated[list[Invited], Field(min_length=1, max_length=MOST_INVITED)]


@tool(
    "event_invite",
    "Invite people to one of the user's own events, by their email addresses. They, and everyone invited already, are"
    " emailed, and they can read all the event says. It asks with a card unless the user allowed it for these people.",
    GuestsNamed,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def invite(call: Call, wanted: GuestsNamed) -> Result:
    found = await found_event(call, wanted.event_id)
    async with call.transaction() as session:
        guests = await others(session, wanted.guests)
    return await run_effect(call, AddGuests(**existing(found, wanted.part), guests=guests))


@tool(
    "event_remove_guests",
    "Take people off one of the user's own events. They, and everyone still invited, are emailed. It asks with a card"
    " unless the user allowed it for these people.",
    GuestsNamed,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def remove(call: Call, wanted: GuestsNamed) -> Result:
    found = await found_event(call, wanted.event_id)
    async with call.transaction() as session:
        guests = await others(session, wanted.guests)
    return await run_effect(call, RemoveGuests(**existing(found, wanted.part), guests=guests))
