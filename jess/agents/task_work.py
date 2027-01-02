"""
Jess's work on a task (features §9, tech §1.8): a run of the background, about the task, which ends in a typed way.

`jess.commands.item_work` starts it, and stops it; `task_end` applies how it ended. It has the tools of a background run,
but those that close its task or set it aside. It parks and goes on as work that a chat hands over.
"""

from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.about_items import tell_items
from jess.agents.background import AgentTask, attempt
from jess.agents.prompts import prompt
from jess.agents.task_end import (
    TaskEnd,
    apply_end,
    end_at_limit,
    end_failed,
    held_work,
    leaves_steps,
    note,
    wrong_together,
)
from jess.agents.telling import Telling
from jess.ai.failures import ModelCallError, OverLimitError
from jess.assistant import assistant_name
from jess.chat.work_waiting import cards_waited_for
from jess.commands.calendars.days import zone_or_utc
from jess.commands.decisions.views import database_now
from jess.commands.item_work.keeping_up import change
from jess.commands.items.next_step import read_tree
from jess.commands.layer import Actor, execute
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun, finish_in
from jess.commands.runs.parking import Parked
from jess.commands.runs.questions import Asked, question
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.slow_burn.leaving import steps_left
from jess.db.effect_models import EffectRow
from jess.db.fencing import RunStoppedError, check_fence
from jess.db.item_work_models import ItemWork
from jess.db.pause import JessIsUpdatingError
from jess.db.time_models import Run
from jess.outside.gate import Gate
from jess.outside.markers import marked
from jess.settings import get_settings
from shared.core.logging import get_logger

_JOB = "items.work"
_MOST_ABOVE = 4
_BUG = "I hit a bug of mine. Its details are in my log."
_NEVER_GOT_TO = "[the user never gets to this task]\nGive in `left` what only they can still do, once this is prepared."
_LEFT_BEFORE = (
    "[left by your earlier work, still to do: the ids of these tasks under it]\n{ids}\n"
    "What you give in `left` takes their place: give again each one that only the user can still do."
)
_MADE = {"done": "done", "waiting": "on its way", "running": "on its way", "uncertain": "nobody knows if it was done"}


@agent_job(name=_JOB)
async def work_on_task(held: HeldRun) -> None:
    try:
        ended = await attempt(held, await _task(held))
        if isinstance(ended, Parked):
            await _park(held, ended)
        else:
            await apply_end(held, ended)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except OverLimitError:
        await end_at_limit(held, _JOB)
    except ModelCallError as error:
        await end_failed(held, str(error))
    except Exception:  # noqa: BLE001 - whatever stops it, its card says so
        get_logger().exception("Work on a task failed", run=str(held.id))
        await end_failed(held, _BUG)


async def _task(held: HeldRun) -> AgentTask[TaskEnd]:
    async with held.record.transaction() as session:
        work = await held_work(session, held)
        now = (await database_now(session)).astimezone(zone := await zone_or_utc(session))
        name = await assistant_name(session, get_settings().data.root)
        stable = prompt("task-work", name)
        if work.together:
            stable += f"\n\n{prompt('task-together', name)}"
        line = list((await read_tree(session, [work.item_id])).line(work.item_id))[: _MOST_ABOVE + 1]
    text = ""
    if held.state is None:
        time = f"It is {now:%A %Y-%m-%d %H:%M}, {zone.key}."
        text = "\n\n".join([time, *await _told(held, work, line)])

    async def tell(doing: str, _: str) -> None:
        async with held.work().transaction() as session:
            # The work before its run, as whatever stops them holds them
            work = await held_work(session, held)
            await check_fence(session, hold=True)
            await session.execute(update(ItemWork).where(ItemWork.id == work.id).values(doing=doing))

    async def waits(end: TaskEnd) -> str | None:
        return await _waits_for(held, end)

    watcher = Telling(tell)
    if work.together:
        # A card it raised for your yes is answered without it
        return AgentTask(Role.CHAT, stable, text, TaskEnd, _outcome, watcher=watcher, problem=wrong_together)
    return AgentTask(Role.CHAT, stable, text, TaskEnd, _outcome, watcher=watcher, waits=waits)


def _outcome(end: TaskEnd) -> Outcome:
    return Outcome(result=RunResult.DELIVER, output=f"Ended: {end.how}")


async def _told(held: HeldRun, work: ItemWork, line: list[UUID]) -> list[str]:
    """What it starts from: the task, what it is in, what was asked for it and what is done outside already."""
    task, *above = await tell_items(held.work(), Gate(held), line)
    whose = "the user's: prepare what was asked, and leave it open" if work.prepares else "yours to finish"
    if work.together:
        whose = "done together with the user: prepare your part"
    told = [f"[the task, {whose}]\n{task}"]
    if above:
        told.append("[what it is part of, the nearest first]\n" + "\n".join(above))
    if work.asked:
        told.append(f"[what to do]\n{work.asked}")
    if work.said:
        told.append(f"[the user's own words]\n{work.said}")
    async with held.record.transaction() as session:
        made = await _made_already(session, held, work.item_id)
        if await leaves_steps(session, work):
            told.append(_NEVER_GOT_TO)
            if before := await steps_left(session, work.item_id):
                # By id: their titles are in the task above, checked and marked
                told.append(_LEFT_BEFORE.format(ids="\n".join(f"- {each}" for each in before)))
    return [*told, "[already done outside, never to do again]\n" + "\n".join(made)] if made else told


async def _made_already(session: AsyncSession, held: HeldRun, item_id: UUID) -> list[str]:
    runs = select(Run.id).where(Run.item_id == item_id)
    under = select(Run.id).where(Run.parent_run_id.in_(runs))
    query = select(EffectRow).where(or_(EffectRow.run_id.in_(runs), EffectRow.run_id.in_(under)))
    query = query.where(EffectRow.state.in_(_MADE)).order_by(EffectRow.id)
    made = (await session.scalars(query)).all()
    return [f"- {marked(each.title, held.mark) if each.tainted else each.title}: {_MADE[each.state]}" for each in made]


async def _waits_for(held: HeldRun, end: TaskEnd) -> str | None:
    """What of yours it ends on: its question, asked here, or a card it raised for your yes."""
    async with held.record.transaction() as session:
        if end.how != "needs_you" or end.question is None:
            cards = await cards_waited_for(session, held.id)
            return cards[0].payload.title if cards else None
        await note(session, held, await held_work(session, held), end.result)
        matter = f"items.work:{held.id}"
        asked = question(end.question, Asked(run_id=held.id, ready=end.ready), matter, item_id=held.item_id)
        await execute(session, asked, actor=Actor.JESS)
    return end.question.title


async def _park(held: HeldRun, parked: Parked) -> None:
    async with held.record.transaction() as session:
        work = await held_work(session, held)
        await finish_in(session, held, parked.outcome, parked.stored(_JOB))
        await change(session, work, state="waiting", in_a_row=0, doing=None)
