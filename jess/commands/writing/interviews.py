"""
The interview about how you write (features §14, D145): a chat of its own kind, on what your sent emails can't tell.

Jess reads emails you sent first (`reading_run`), then asks one thing at a time. What was asked is kept with the
interview, so code refuses a question asked before, however long ago you left. It is done once you answered the card
with the page's changes: starting again then is another interview.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import exists, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import PAYLOAD
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.agents import queue_run
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.questions import answered
from jess.commands.writing.kept import read_page
from jess.commands.writing.reading_run import read_sent_emails
from jess.db.connection_models import Connection
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.db.writing_models import WritingInterview, WritingQuestion

CHANGE_KIND = "writing.change"


class Topic(StrEnum):
    """What an interview may ask about, once for each part. Stored: never rename one."""

    # Whom they write to differently, and where
    AUDIENCES = "audiences"
    GREETING = "greeting"
    SIGN_OFF = "sign_off"
    LENGTH = "length"
    FORMALITY = "formality"
    HUMOR_AND_EMOJI = "humor_and_emoji"
    ASKING = "asking"
    REFUSING = "refusing"
    REMINDING = "reminding"
    BAD_NEWS = "bad_news"
    THANKING = "thanking"
    LANGUAGES = "languages"
    WORDS_THEY_USE = "words_they_use"
    WORDS_THEY_AVOID = "words_they_avoid"
    # Two versions of one message: which would they send
    TWO_VERSIONS = "two_versions"


class InterviewView(BaseModel):
    id: UUID
    # `reading`: your sent emails. `ready`: ask to start it again, and its chat opens. `done`: you answered its changes
    state: Literal["reading", "ready", "open", "done"]
    # How many of your emails were read
    emails: int
    # Why none were, when they should have been
    problem: str | None
    chat_id: UUID | None
    begun_at: datetime


class AlreadyAskedError(CommandError):
    code = "already_asked"

    def __init__(self) -> None:
        super().__init__("This was asked already in this interview: go on with something else")


class NotAnInterviewError(CommandError):
    code = "not_an_interview"

    def __init__(self) -> None:
        super().__init__("This chat isn't an interview about how they write")


def changes_of(interview_id: UUID) -> str:
    """What the matters of the cards with the page's changes start with."""
    return f"{CHANGE_KIND}:{interview_id}:"


async def _view(session: AsyncSession, row: WritingInterview) -> InterviewView:
    state, problem = "ready", None
    if row.reading_run_id is not None:
        query = select(Run.status, Run.result, Run.output).where(Run.id == row.reading_run_id)
        status, result, output = (await session.execute(query)).one()
        state = "reading" if status == "running" else "ready"
        if status not in {"running", "finished"}:
            problem = "I was stopped while I read your emails"
        elif result == "failed":
            problem = output
    if row.chat_id is not None:
        state = "done" if await _is_done(session, row.id) else "open"
    told = {"emails": row.emails, "problem": problem, "chat_id": row.chat_id, "begun_at": row.created_at}
    return InterviewView(id=row.id, state=state, **told)


async def _is_done(session: AsyncSession, interview_id: UUID) -> bool:
    mine = Decision.matter_key.startswith(changes_of(interview_id), autoescape=True)
    states = (await session.execute(select(Decision.state).where(mine))).scalars().all()
    return bool(states) and DecisionState.OPEN not in states


async def latest_interview(session: AsyncSession) -> WritingInterview | None:
    query = select(WritingInterview).order_by(WritingInterview.id.desc()).limit(1)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def read_interview(session: AsyncSession) -> InterviewView | None:
    """The last one. None: there never was any, or you deleted its chat."""
    row = await latest_interview(session)
    return None if row is None else await _view(session, row)


async def begin_interview(session: AsyncSession) -> InterviewView:
    """The one you left, as you left it; a new one when it is done, which reads your sent emails first."""
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"interview:{await require_user(session)}"})
    if (last := await read_interview(session)) is not None and last.state != "done":
        return last
    run_id = None
    with_mail = select(exists().where(Connection.mail))
    if (await session.execute(with_mail)).scalar_one() and await model_for(session, Role.SUMMARIES) is not None:
        run_id = await queue_run(session, read_sent_emails, NewRun(RunKind.MODEL, "background"))
    values = {"id": uuid7(), "user_id": await require_user(session), "reading_run_id": run_id}
    await session.execute(insert(WritingInterview).values(values))
    begun = await read_interview(session)
    assert begun is not None  # noqa: S101 - just written
    return begun


async def interview_of(session: AsyncSession, chat_id: UUID | None) -> WritingInterview | None:
    query = select(WritingInterview).where(WritingInterview.chat_id == chat_id)
    return (await session.execute(query)).scalar_one_or_none()


def _part_key(part: str) -> str:
    return " ".join(part.casefold().split())


async def check_not_asked(session: AsyncSession, interview_id: UUID, topic: Topic, part: str) -> None:
    row = WritingQuestion
    same = exists().where(row.interview_id == interview_id, row.topic == topic, row.part == _part_key(part))
    if (await session.execute(select(same))).scalar_one():
        raise AlreadyAskedError


async def note_asked(session: AsyncSession, interview_id: UUID, topic: Topic, part: str, decision_id: UUID) -> None:
    ids = {"id": uuid7(), "user_id": await require_user(session), "interview_id": interview_id}
    asked = {"topic": topic.value, "part": _part_key(part), "decision_id": decision_id}
    await session.execute(insert(WritingQuestion).values(**ids, **asked))


async def interview_so_far(session: AsyncSession, interview: WritingInterview) -> dict[str, Any]:
    """What its model is told in each turn: the page, what the emails showed, and what was asked already."""
    page = await read_page(session)
    query = select(Connection.id, Connection.name, Connection.kind).order_by(Connection.id)
    accounts = [{"id": str(each.id), "name": each.name, "kind": each.kind} for each in await session.execute(query)]
    asked = select(WritingQuestion.topic, WritingQuestion.part, Decision)
    asked = asked.outerjoin(Decision, Decision.id == WritingQuestion.decision_id)
    asked = asked.where(WritingQuestion.interview_id == interview.id).order_by(WritingQuestion.id)
    fields = {"name", "text", "channel", "connection_id", "audience"}
    return {
        "page": [each.model_dump(mode="json", include=fields, exclude_none=True) for each in page.every()],
        "emails_read": interview.emails,
        "seen_in_emails": interview.seen,
        "accounts": accounts,
        "asked": [
            {"topic": topic, "part": part} | _said(card) for topic, part, card in (await session.execute(asked)).all()
        ],
    }


def _said(card: Decision | None) -> dict[str, Any]:
    if card is None:
        return {"answer": None}
    title = PAYLOAD.validate_python(card.payload).title
    if (answer := answered(card)) is not None:
        return {"question": title, **answer.content}
    waits = card.state == DecisionState.OPEN
    return {"question": title, "answer": "Not yet" if waits else "They closed it, or answered in the chat"}
