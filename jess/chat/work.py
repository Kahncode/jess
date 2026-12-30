"""
Long work a chat hands over (features §9b, tech §1.8): a run of the background, which reports where it was asked.

    await hand_over(held, Handed(title="Skis for two", task="Compare…", makes="The comparison"))

It has no more tools than the turn that starts it, and starts tainted if that turn was. It is outside the chat's turns,
so the chat goes on. What it says between its steps is where it is. Its report is a message of the chat, written with
its end in one transaction, so it comes once; one cut with its process is told as cut (`work_reports`), and never started
again by itself, as it may have changed things.

Whoever changes the state of such work holds the chat's row, and takes it before the run's.
"""

import uuid
from dataclasses import dataclass
from typing import Any, override
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.background import AgentTask, attempt
from jess.agents.loop import Watcher
from jess.agents.prompts import prompt
from jess.ai.failures import ModelCallError, OverLimitError
from jess.assistant import assistant_name
from jess.chat.missing import missing
from jess.chat.over import over_limit
from jess.chat.runs_of import live_work
from jess.chat.store import ChatNotFoundError, lock_chat
from jess.chat.work_reports import MADE_LENGTH, WorkEnded, WorkReport, shown_of, tell
from jess.chat.work_waiting import cards_waited_for
from jess.commands.calendars.days import zone_or_utc
from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish_in
from jess.commands.runs.parking import Parked, carry_sources
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.chat_models import Chat, HandedWork
from jess.db.fencing import RunStoppedError, check_fence
from jess.db.pause import JessIsUpdatingError
from jess.db.plain import plain
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.outside.markers import unmarked
from jess.settings import get_settings
from jess.tools.grants import grants_for
from shared.core.logging import get_logger

_JOB = "chats.work"
# At once, in one chat: a model that goes round in circles starts no more
MOST_AT_ONCE = 5
_LINE = 200


class TooMuchWorkError(CommandError):
    code = "too_much_work"

    def __init__(self) -> None:
        super().__init__(f"{MOST_AT_ONCE} pieces of work are under way for this chat already: wait until one reports")


class NotAChatError(CommandError):
    code = "not_a_chat"

    def __init__(self) -> None:
        super().__init__("Only a chat can hand work over")


@dataclass(frozen=True)
class Handed:
    title: str
    # All its run is told
    task: str
    # The name of what it makes, shown beside the chat
    makes: str


async def hand_over(held: HeldRun, handed: Handed) -> UUID:
    """Start it, once the turn's transaction is committed."""
    if held.chat_id is None:
        raise NotAChatError
    async with held.work().transaction() as session:
        await lock_chat(session, held.chat_id)
        await check_fence(session)
        if len(await live_work(session, held.chat_id)) >= MOST_AT_ONCE:
            raise TooMuchWorkError
        tainted = (await session.execute(select(Run.tainted).where(Run.id == held.id))).scalar_one()
        grants = held.grants & grants_for(RunKind.AGENT, "background")
        new = NewRun(
            RunKind.AGENT,
            "background",
            grants=grants,
            item_id=held.item_id,
            works_for_id=held.chat_id,
            tainted=tainted,
        )
        run_id = await queue_run(session, do_work, new)
        await carry_sources(session, held.id, run_id)
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "chat_id": held.chat_id}
        said = {"title": handed.title, "task": handed.task, "makes": handed.makes}
        await session.execute(insert(HandedWork).values(**values, run_id=run_id, **said))
    return run_id


@dataclass
class _Telling(Watcher):
    """What it says between its steps: where it is, in the first line, and what it has so far, in the rest."""

    held: HeldRun
    _said: str = ""

    @override
    async def said(self, words: str) -> None:
        self._said += words

    @override
    async def took_back(self) -> None:
        self._said = ""

    @override
    async def wrote(self) -> None:
        line, _, rest = unmarked(plain(self._said)).strip().partition("\n")
        self._said = ""
        if line:
            await _note(
                self.held, {"doing": line[:_LINE]} | ({"made": rest.strip()[:MADE_LENGTH]} if rest.strip() else {})
            )


async def _note(held: HeldRun, values: dict[str, Any]) -> None:
    async with held.work().transaction() as session:
        await check_fence(session, hold=True)
        await session.execute(update(HandedWork).where(HandedWork.run_id == held.id).values(**values))


@agent_job(name=_JOB)
async def do_work(held: HeldRun) -> None:
    try:
        ended = await attempt(held, await _task(held))
    except RunStoppedError, JessIsUpdatingError:
        raise
    except ModelCallError as error:
        await _end(held, WorkEnded("failed", why=error))
    except Exception:  # noqa: BLE001 - whatever stops it, the chat says so
        get_logger().exception("The work of a chat failed", run=str(held.id))
        await _end(held, WorkEnded("failed"))
    else:
        if isinstance(ended, Parked):
            await _park(held, ended)
        else:
            await _end(held, WorkEnded("answer", ended))


async def _task(held: HeldRun) -> AgentTask[WorkReport]:
    async with held.record.transaction() as session:
        query = select(HandedWork, Chat.model).join(Chat, Chat.id == HandedWork.chat_id)
        found = (await session.execute(query.where(HandedWork.run_id == held.id))).first()
        if found is None:
            raise RunStoppedError  # its chat was deleted
        work, model = found
        now = (await database_now(session)).astimezone(zone := await zone_or_utc(session))
        stable = prompt("work", await assistant_name(session, get_settings().data.root))
    told = f"It is {now:%A %Y-%m-%d %H:%M}, {zone.key}.\n\n# {work.title}\n\n{work.task}"

    async def waits(report: WorkReport) -> str | None:
        async with held.record.transaction() as session:
            cards = await cards_waited_for(session, held.id)
        if cards:
            # Shown while its card waits: the report itself comes once, when it is all done
            await _note(held, shown_of(report))
        return cards[0].payload.title if cards else None

    return AgentTask(Role.CHAT, stable, told, WorkReport, _outcome, model=model, watcher=_Telling(held), waits=waits)


def _outcome(_: WorkReport | None) -> Outcome:
    # Never its words, which go with the chat
    return Outcome(result=RunResult.DELIVER, output="Reported in its chat")


async def _park(held: HeldRun, parked: Parked) -> None:
    async with held.record.transaction() as session:
        await _hold(session, held.works_for_id)
        await finish_in(session, held, parked.outcome, parked.stored(_JOB))
        await session.execute(update(HandedWork).where(HandedWork.run_id == held.id).values(state="waiting"))


async def _hold(session: AsyncSession, chat_id: UUID | None) -> None:
    try:
        if chat_id is not None:
            await lock_chat(session, chat_id)
    except ChatNotFoundError:
        # Its run was stopped with it
        raise RunStoppedError from None


async def _end(held: HeldRun, ended: WorkEnded) -> None:
    """The run's end and its report, together or not at all."""
    reason = ended.reason
    outcome = Outcome(result=RunResult.FAILED, output=f"Stopped: {reason['words']}") if reason else _outcome(None)
    async with held.record.transaction() as session:
        await _hold(session, held.works_for_id)
        await finish_in(session, held, outcome)
        work = (await session.execute(select(HandedWork).where(HandedWork.run_id == held.id))).scalar_one()
        over = await over_limit(session, held) if isinstance(ended.why, OverLimitError) else None
        await tell(session, work, ended, also=missing(held), over=over)
