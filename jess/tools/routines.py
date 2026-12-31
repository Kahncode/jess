"""
The tools on your routines (features §10): read them, ask to change one, and keep what comes out of a part.

What runs by itself is yours to change (D93, D156): a change is a card. Only a chat may ask, and never one that is
itself a part of a routine: that one, and the runs of parts, get `routine_keep` instead.
"""

from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select

from jess.commands.brain.loaded import LinkedPage, pages_now
from jess.commands.conditions.specs import EventChanges, EventEnds, ItemStatusIs, ReplyArrives
from jess.commands.decisions.raising import RaiseApproval
from jess.commands.proposals.routines import RoutineWanted, propose_routine
from jess.commands.routines.keeping import KeepInRoutine, KeptText, NoPageError
from jess.commands.routines.kinds import PART_KINDS
from jess.commands.routines.rows import list_routines
from jess.commands.routines.schedule import (
    AtTime,
    ConditionMet,
    FileAdded,
    FollowsHours,
    MeetingEnded,
    NewMail,
    WhenHappens,
)
from jess.commands.routines.spec import (
    BuiltInPart,
    KeptOn,
    OwnPart,
    RoutinePartView,
    RoutineView,
    ScriptPart,
    SkillPart,
)
from jess.db.routine_models import RoutineRunPart
from jess.outside.sources import Whose, declare
from jess.tools.asking import Asked, NoArguments, asked
from jess.tools.registry import CHAT_ONLY, IN_ROUTINES, Call, Result, tool


class PartBuiltIn(BaseModel):
    kind: str
    label: str


class Routines(BaseModel):
    routines: list[RoutineView]
    # The parts there are, to add to one
    built_in: list[PartBuiltIn]


class KeepWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: KeptText
    # The name of the marked part it goes in. Null: the page has none
    place: str | None = None


class RoutineKept(BaseModel):
    page: LinkedPage


_NEW = (ScriptPart, SkillPart, WhenHappens, NewMail, FileAdded, MeetingEnded, ConditionMet, ItemStatusIs, EventEnds)
_NEW += (EventChanges, ReplyArrives)
# Yours, or approved by you word for word
for _type in (RoutineView, RoutinePartView, OwnPart, BuiltInPart, KeptOn, FollowsHours, AtTime, PartBuiltIn, *_NEW):
    declare(_type, Whose.YOURS)


@tool(
    "routines_read",
    "Read the user's routines that are made of parts: when each runs, and its parts in order.",
    NoArguments,
    answers=Routines,
)
async def read_routines(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        found = await list_routines(session)
    built_in = [PartBuiltIn(kind=each.name, label=each.label) for each in PART_KINDS.values()]
    return Result(f"Read {len(found)} routines", Routines(routines=found, built_in=built_in))


@tool(
    "routines_propose",
    "Ask the user, with a card, to change one of their routines or add one: its name, when it runs, its parts and their"
    " order. Give the whole routine as it should be, with the `id` of each part that stays: a part left out is removed."
    " Write the words of a new part as the user said them. A part may also be built in (routines_read lists them), a"
    " script, for what code can do each time, or a skill: write and keep those it needs first. Each part gets what those"
    " before it found; a script gets it as `found`, when its Given has that. It starts at a time, or when something"
    " happens: new mail, a file added, a meeting that ended, or a condition. To go through the notes after meetings, it"
    " starts on those that ended and its part is the built-in meetings.go_through: a file attached to the event is looked"
    " for by itself, and `services` in its settings names the connections that take notes, as the user calls them. Nothing changes until they tap yes: a new"
    " routine then runs once, and goes on when they have seen what it gave.",
    RoutineWanted,
    given_to=CHAT_ONLY,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def propose(call: Call, wanted: RoutineWanted) -> Result:
    async with call.transaction() as session:
        return asked(await propose_routine(session, wanted))


@tool(
    "routine_keep",
    "Keep what came out of this part on its page, in one of the parts the user marked for you: what was there is"
    " replaced. On a page without any, it is added as a line.",
    KeepWanted,
    given_to=IN_ROUTINES,
    answers=RoutineKept,
    commands=(KeepInRoutine,),
)
async def keep(call: Call, wanted: KeepWanted) -> Result:
    # Which part it is for is the run's own, never the model's to say
    mine = RoutineRunPart.part_run_id == call.held.id
    if call.held.chat_id is not None:
        mine = or_(mine, RoutineRunPart.chat_id == call.held.chat_id)
    async with call.transaction() as session:
        shown_id = (await session.execute(select(RoutineRunPart.id).where(mine))).scalar_one_or_none()
    if shown_id is None:
        raise NoPageError
    done = await call.execute(KeepInRoutine(shown_id=shown_id, text=wanted.text, place=wanted.place))
    async with call.transaction() as session:
        page = (await pages_now(session)).named(done.value)
    return Result(done.summary or "It said so already", RoutineKept(page=page))
