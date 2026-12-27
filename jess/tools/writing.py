"""
The tools of the interview about how you write (features §14, D145): one question at a time, then the page's changes.

It has no others: it reads nothing, and changes nothing by itself. What it asked is refused a second time, and the
page changes on your tap alone.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from jess.commands.decisions.raising import RaiseApproval, RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, QuestionPayload
from jess.commands.layer import Actor, execute
from jess.commands.runs.questions import Asked as AskedBy
from jess.commands.runs.questions import question
from jess.commands.writing.interviews import NotAnInterviewError, Topic, check_not_asked, interview_of, note_asked
from jess.commands.writing.page import EVERYWHERE_NAME, PartName
from jess.commands.writing.proposing import WritingWanted, propose_writing
from jess.db.writing_models import WritingInterview
from jess.tools.asking import Asked, asked
from jess.tools.questions import AskedCard
from jess.tools.registry import IN_INTERVIEWS, Call, Result, tool


class AskAboutWriting(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Topic
    # The name of the part it is about, one there is or a new one
    part: PartName = EVERYWHERE_NAME
    card: QuestionPayload

    @model_validator(mode="after")
    def _two_versions_to_choose_from(self) -> Self:
        if self.topic is Topic.TWO_VERSIONS and not isinstance(self.card, ChoosePayload):
            msg = "Two versions of a message are a card to choose from"
            raise ValueError(msg)
        return self


async def _interview(call: Call) -> WritingInterview:
    async with call.transaction() as session:
        found = None if call.held.chat_id is None else await interview_of(session, call.held.chat_id)
    if found is None:
        raise NotAnInterviewError
    return found


@tool(
    "writing_ask",
    "Ask the user one question about how they write, with a card, and wait for the answer. Each topic is asked once for"
    " each part: `everywhere` is the part for all they write. choose: two to four full answers, or two versions of one"
    " short message; confirm: two sides, each with its own label; fill_in: one value.",
    AskAboutWriting,
    given_to=IN_INTERVIEWS,
    answers=AskedCard,
    commands=(RaiseDecision,),
    waits=True,
)
async def ask(call: Call, wanted: AskAboutWriting) -> Result:
    interview = await _interview(call)
    about = AskedBy(run_id=call.held.id, chat_id=call.held.chat_id)
    async with call.transaction() as session:
        await check_not_asked(session, interview.id, wanted.topic, wanted.part)
        raised = question(wanted.card, about, f"interview:{interview.id}:{call.held.id}:{wanted.topic}:{wanted.part}")
        card = (await execute(session, raised, actor=Actor.JESS)).value
        assert card is not None  # noqa: S101 - a new matter is always raised
        await note_asked(session, interview.id, wanted.topic, wanted.part, card.id)
    return Result(f"Asked: {wanted.card.title}", AskedCard(decision_id=card.id), card.id)


@tool(
    "writing_propose",
    "Ask the user, with one card, to save what this interview found on their page. Give each part that changes with its"
    " whole new text, one habit a line. A part's name that is on the page changes that part; another is a new part, with"
    " where it holds. Nothing changes until they tap yes.",
    WritingWanted,
    given_to=IN_INTERVIEWS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def propose(call: Call, wanted: WritingWanted) -> Result:
    interview = await _interview(call)
    async with call.transaction() as session:
        return asked(await propose_writing(session, interview.id, wanted))
