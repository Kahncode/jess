"""
The tools on your rituals (features §10): read them, ask to change one, and keep what comes out of a part.

What runs by itself is yours to change (D93, D156): a change is a card. Only a chat may ask, and never one that is
itself a part of a ritual: that one, and the runs of parts, get `ritual_keep` instead.
"""

from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select

from jess.commands.brain.loaded import LinkedPage, pages_now
from jess.commands.decisions.raising import RaiseApproval
from jess.commands.proposals.rituals import RitualWanted, propose_ritual
from jess.commands.rituals.keeping import KeepInRitual, KeptText, NoPageError
from jess.commands.rituals.kinds import PART_KINDS
from jess.commands.rituals.rows import list_rituals
from jess.commands.rituals.schedule import AtTime, FollowsHours
from jess.commands.rituals.spec import BuiltInPart, KeptOn, OwnPart, RitualPartView, RitualView
from jess.db.ritual_models import RitualRunPart
from jess.outside.sources import Whose, declare
from jess.tools.asking import Asked, NoArguments, asked
from jess.tools.registry import CHAT_ONLY, IN_RITUALS, Call, Result, tool


class PartBuiltIn(BaseModel):
    kind: str
    label: str


class Rituals(BaseModel):
    rituals: list[RitualView]
    # The parts there are, to add to one
    built_in: list[PartBuiltIn]


class KeepWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: KeptText
    # The name of the marked part it goes in. Null: the page has none
    place: str | None = None


class RitualKept(BaseModel):
    page: LinkedPage


# Yours, or approved by you word for word
for _type in (RitualView, RitualPartView, OwnPart, BuiltInPart, KeptOn, FollowsHours, AtTime, PartBuiltIn):
    declare(_type, Whose.YOURS)


@tool(
    "rituals_read",
    "Read the user's rituals: routines made of parts, with when each runs and its parts in order.",
    NoArguments,
    answers=Rituals,
)
async def read_rituals(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        found = await list_rituals(session)
    built_in = [PartBuiltIn(kind=each.name, label=each.label) for each in PART_KINDS.values()]
    return Result(f"Read {len(found)} rituals", Rituals(rituals=found, built_in=built_in))


@tool(
    "rituals_propose",
    "Ask the user, with a card, to change one of their rituals or add one: its name, when it runs, its parts and their"
    " order. Give the whole ritual as it should be, with the `id` of each part that stays: a part left out is removed."
    " Write the words of a new part as the user said them. Nothing changes until they tap yes, and a new ritual goes on"
    " only once they tried it.",
    RitualWanted,
    given_to=CHAT_ONLY,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def propose(call: Call, wanted: RitualWanted) -> Result:
    async with call.transaction() as session:
        return asked(await propose_ritual(session, wanted))


@tool(
    "ritual_keep",
    "Keep what came out of this part on its page, in one of the parts the user marked for you: what was there is"
    " replaced. On a page without any, it is added as a line.",
    KeepWanted,
    given_to=IN_RITUALS,
    answers=RitualKept,
    commands=(KeepInRitual,),
)
async def keep(call: Call, wanted: KeepWanted) -> Result:
    # Which part it is for is the run's own, never the model's to say
    mine = RitualRunPart.part_run_id == call.held.id
    if call.held.chat_id is not None:
        mine = or_(mine, RitualRunPart.chat_id == call.held.chat_id)
    async with call.transaction() as session:
        shown_id = (await session.execute(select(RitualRunPart.id).where(mine))).scalar_one_or_none()
    if shown_id is None:
        raise NoPageError
    done = await call.execute(KeepInRitual(shown_id=shown_id, text=wanted.text, place=wanted.place))
    async with call.transaction() as session:
        page = (await pages_now(session)).named(done.value)
    return Result(done.summary or "It said so already", RitualKept(page=page))
