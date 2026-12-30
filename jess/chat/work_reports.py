"""How work a chat handed over ends (features §9b): its report, a message of the chat, whatever ended it, and once."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from pydantic_ai.messages import ModelRequest, UserPromptPart
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.history import stored
from jess.agents.markers import broken_markers
from jess.ai.failures import ModelCallError
from jess.chat.runs_of import live_work
from jess.chat.store import Ending, add_reply, lock_chat
from jess.commands.importing.starting import stop_import
from jess.commands.layer import NotFoundError
from jess.commands.runs.questions import drop_questions
from jess.commands.runs.stopping import stop_run
from jess.commands.secrets.client import SecretsClient
from jess.db.chat_models import HandedWork
from jess.db.plain import plain
from jess.db.time_models import Run
from jess.outside.markers import marked, new_mark, unmarked

MADE_LENGTH = 20_000
_BUG = "I hit a bug of mine. Its details are in my log"


class WorkNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such work in this chat")


class WorkReport(BaseModel):
    # What the user reads in the chat, as Markdown: the result first
    text: str = Field(min_length=1)
    # What it made, to look at beside the chat, as Markdown with headings and tables. Empty: the text says it all
    beside: str = ""

    @field_validator("text", "beside")
    @classmethod
    def _markers_can_be_read(cls, text: str) -> str:
        if broken := broken_markers(text):
            msg = f"These markers can't be read: {', '.join(broken)}"
            raise ValueError(msg)
        return text


def shown_of(report: WorkReport) -> dict[str, Any]:
    made = unmarked(plain(report.beside)).strip()[:MADE_LENGTH]
    return {"doing": unmarked(plain(report.text)).strip()} | ({"made": made} if made else {})


@dataclass(frozen=True)
class WorkEnded:
    how: Ending
    report: WorkReport | None = None
    why: ModelCallError | None = None

    @property
    def reason(self) -> dict[str, Any] | None:
        if self.how != "failed":
            return None
        return {"code": self.why.code, "words": str(self.why)} if self.why else {"code": "failed", "words": _BUG}


async def tell(
    session: AsyncSession,
    work: HandedWork,
    ended: WorkEnded,
    *,
    also: list[str] | None = None,
    over: dict[str, Any] | None = None,
) -> None:
    """Its message in the chat, whose row the caller holds. What it read is the chat's from then on, and so its taint."""
    shown = shown_of(ended.report) if ended.report else {"doing": ""}
    text = "\n\n".join(each for each in (shown["doing"], *(also or [])) if each)
    tainted = (await session.execute(select(Run.tainted).where(Run.id == work.run_id))).scalar_one()
    said = "\n\n".join(each for each in (text or _why_none(ended), shown.get("made")) if each)
    said = marked(said, new_mark()) if tainted else said
    steps = [ModelRequest(parts=[UserPromptPart(content=f"[work in the background, ended: {work.title}]\n{said}")])]
    await add_reply(
        session,
        work.chat_id,
        work.run_id,
        ended=ended.how,
        text=text,
        steps=stored(steps),
        reason=ended.reason,
        over_limit=over,
    )
    values = {"state": "ended", "ended_at": func.clock_timestamp(), "doing": None}
    if "made" in shown:
        values["made"] = shown["made"]
    await session.execute(update(HandedWork).where(HandedWork.id == work.id).values(**values))


def _why_none(ended: WorkEnded) -> str:
    if ended.how == "stopped":
        return "The user stopped it before its end."
    return ended.reason["words"] if ended.reason else "It was cut off before its end, as when I was restarted."


async def stop_work(session: AsyncSession, client: SecretsClient, chat_id: UUID, work_id: UUID) -> None:
    """Whatever it is at, or waits for: nothing goes on from there. Nothing to do for one that reported already."""
    await lock_chat(session, chat_id)
    query = select(HandedWork).where(HandedWork.id == work_id, HandedWork.chat_id == chat_id)
    work = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if work is None:
        raise WorkNotFoundError
    if work.state == "ended":
        return
    if work.import_id is not None:
        await stop_import(session, client, work.import_id)
        return
    await _cut(session, client, work)
    await tell(session, work, WorkEnded("stopped"))


async def _cut(session: AsyncSession, client: SecretsClient, work: HandedWork) -> None:
    await stop_run(session, client, work.run_id)
    await drop_questions(session, run_id=work.run_id)
    await session.execute(update(Run).where(Run.id == work.run_id).values(state=None))


async def stop_all_work(session: AsyncSession, client: SecretsClient, chat_id: UUID) -> None:
    """For a chat about to be deleted: there is nowhere to report."""
    for work in await live_work(session, chat_id):
        await _cut(session, client, work)


async def tell_ended(session: AsyncSession) -> None:
    """Report the work whose run ended without a word: cut with its process, or stopped by its run alone."""
    lost = or_(Run.status.in_(("interrupted", "stopped")), and_(Run.status == "finished", Run.result == "failed"))
    query = select(HandedWork.chat_id, HandedWork.id).join(Run, Run.id == HandedWork.run_id)
    # An import goes on by itself (`jess.commands.importing.moving`)
    query = query.where(HandedWork.state != "ended", HandedWork.import_id.is_(None), lost)
    found = (await session.execute(query.order_by(HandedWork.id))).all()
    for chat_id, work_id in found:
        await lock_chat(session, chat_id)
        again = select(HandedWork, Run.status).join(Run, Run.id == HandedWork.run_id)
        again = again.where(HandedWork.id == work_id, HandedWork.state != "ended", lost)
        row = (await session.execute(again.execution_options(populate_existing=True))).first()
        if row is None:
            continue
        ending: dict[str, Ending] = {"stopped": "stopped", "finished": "failed"}
        await tell(session, row[0], WorkEnded(ending.get(row[1], "interrupted")))
