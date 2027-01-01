"""
The run that looks something up before a task's time (features §11, tech §5.4).

A model with no tools reads the task once and says what must be found out, if anything. A researcher, which gets that
question and nothing else of yours, looks it up, and its report is put on the task. Whatever it read marks the run, so
the report is kept as maybe someone else's words.
"""

from typing import Annotated

from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.about_items import tell_items
from jess.agents.prompts import prompt
from jess.agents.researcher import research
from jess.agents.structured import structured
from jess.agents.sub_runs import SubRunFailedError
from jess.ai.client import ModelCalls
from jess.ai.failures import ModelCallError, OverLimitError
from jess.assistant import assistant_name
from jess.chat.missing import missing
from jess.commands.costs.ledger import Purpose
from jess.commands.items.log import EntryKind, write_to_log
from jess.commands.layer import Actor
from jess.commands.models.roles import Role
from jess.commands.research.choosing import NAME
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun, finish_in
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.db.fencing import fenced
from jess.db.plain import plain
from jess.db.research_models import TaskResearch
from jess.db.user import require_user
from jess.outside.gate import Gate
from jess.outside.markers import unmarked
from jess.settings import get_settings
from jess.tools.loaded import Loaded, record_sources
from jess.web.report import Report

# Of the note, whose own limit is a little above: what doesn't fit is the last pages
_LENGTH = 9_000
_TITLE = 200


class Needed(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)] | None


@agent_job(name="items.research")
async def research_task(held: HeldRun) -> Outcome | None:
    # What it costs, the researcher included, is the routine's as well as the task's
    held.routine = NAME
    question = None
    try:
        if (question := await _question(held)) is None:
            await _end(held, "nothing", Outcome(result=RunResult.SILENT, output="Nothing to look up"))
            return None
        report = await research(held, question, clock.now)
    except (ModelCallError, SubRunFailedError) as error:
        limited = error.code == OverLimitError.code
        result = RunResult.SILENT if limited else RunResult.FAILED
        await _end(held, "limited" if limited else "failed", Outcome(result=result, output=str(error)), question)
        return None
    await _keep(held, question, report)
    return None


async def _question(held: HeldRun) -> str | None:
    """What must be found out. None: nothing, or the task is gone."""
    async with held.record.transaction() as session:
        row = await _row(session, held)
        name = await assistant_name(session, get_settings().data.root)
        user_id = await require_user(session)
    if row is None:
        return None
    (task,) = await tell_items(held.work(), Gate(held), [row.item_id])
    purpose = Purpose(Role.CLASSIFIER, item_id=row.item_id, routine=NAME, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    asked = f"It is {clock.now():%Y-%m-%d}.\n\nThe task:\n{task}"
    return (await structured(model, prompt("needs-research", name), asked, Needed)).question


async def _keep(held: HeldRun, question: str, report: Report) -> None:
    held.unsearched_web |= report.could_not_search
    if not report.claims:
        if report.could_not_search:
            await _end(held, "failed", Outcome(result=RunResult.FAILED, output="Couldn't search the web"), question)
        else:
            await _end(held, "nothing", Outcome(result=RunResult.SILENT, output="Found nothing"), question)
        return
    async with held.work().transaction() as session:
        await record_sources(session, held.id, Loaded(untrusted=True))
    done = Outcome(result=RunResult.PROGRESS, output="Put what it found on the task")
    await _end(held, "done", done, question, _note(held, question, report))


def _note(held: HeldRun, question: str, report: Report) -> str:
    """The answer, what it is from and what is missing, as Markdown."""
    said = [f"**{_line(question)}**", report.answer.strip(), *missing(held)]
    for title, lines in (
        ("From:", [f"- [{_label(each.title or each.address)}]({_target(each.address)})" for each in report.pages]),
        (
            "I couldn't read:",
            [f"- [{_label(each.address)}]({_target(each.address)}): {each.why}" for each in report.unread],
        ),
    ):
        room = _LENGTH - len("\n\n".join([*said, title]))
        kept = list[str]()
        for line in lines:
            if (room := room - len(line) - 2) < 0:
                break
            kept.append(line)
        if kept:
            said.append("\n".join([title, "", *kept]))
    return unmarked(plain("\n\n".join(said)))


def _line(text: str) -> str:
    return " ".join(text.split()).replace("*", "")


def _label(text: str) -> str:
    """A page's title is its own: it can't end the link it is in."""
    line = " ".join(text.split())[:_TITLE]
    return "".join(f"\\{each}" if each in "\\[]<>`*_!" else each for each in line)


def _target(address: str) -> str:
    return "".join(f"%{ord(each):02X}" if each in "()<> \\" else each for each in address)


async def _end(held: HeldRun, state: str, outcome: Outcome, question: str | None = None, note: str = "") -> None:
    """What it found, what is kept of it and the run's own end, together or not at all."""
    async with held.record.transaction() as session:
        row = await _row(session, held)
        if row is not None:
            row.state, row.question, row.ended_at = state, question, clock.now()
            if note:
                # As this run's: what it read marks it as maybe someone else's words
                with fenced(session, held.fence):
                    await write_to_log(session, row.item_id, EntryKind.NOTE, note, actor=Actor.JESS)
        await finish_in(session, held, outcome)


async def _row(session: AsyncSession, held: HeldRun) -> TaskResearch | None:
    """None: its task is gone."""
    query = select(TaskResearch).where(TaskResearch.run_id == held.id).with_for_update()
    return await session.scalar(query)
