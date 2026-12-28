"""What an interview about how you write gathered so far, for you to see beside its chat (features §14, D145)."""

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import PAYLOAD
from jess.commands.runs.questions import answered
from jess.commands.writing.interviews import latest_interview
from jess.commands.writing.kept import read_page
from jess.commands.writing.seen import SeenPart
from jess.db.models import Decision
from jess.db.writing_models import WritingQuestion


class SaidOfPart(BaseModel):
    question: str
    answer: str


class PartSoFar(BaseModel):
    """A part, with what the interview has for it. Neither: it wasn't asked about yet."""

    name: str
    # What your sent emails showed, one habit a line
    seen: str
    said: list[SaidOfPart]


class InterviewSoFar(BaseModel):
    # How many questions there were
    asked: int
    parts: list[PartSoFar]


async def read_so_far(session: AsyncSession) -> InterviewSoFar | None:
    """Of the last interview, by part: those of the page, then those it found. None: there never was any."""
    interview = await latest_interview(session)
    if interview is None:
        return None
    parts = {each.name.casefold(): _part(each.name) for each in (await read_page(session)).every()}
    for seen in map(SeenPart.model_validate, interview.seen):
        parts.setdefault(seen.name.casefold(), _part(seen.name)).seen = seen.text
    row = WritingQuestion
    query = select(row.part, Decision).outerjoin(Decision, Decision.id == row.decision_id)
    asked = (await session.execute(query.where(row.interview_id == interview.id).order_by(row.id))).all()
    for name, card in asked:
        # A question keeps the name without its capitals
        part = parts.setdefault(name, _part(name[:1].upper() + name[1:]))
        if card is not None and (answer := answered(card)) is not None and answer.content["answer"]:
            question = PAYLOAD.validate_python(card.payload).title
            part.said.append(SaidOfPart(question=question, answer=answer.content["answer"]))
    return InterviewSoFar(asked=len(asked), parts=list(parts.values()))


def _part(name: str) -> PartSoFar:
    return PartSoFar(name=name, seen="", said=[])
