"""
Keeps Jess's work in step with its tasks (features §9, tech §1.8).

`look` runs at the end of each change set that touches a task or what holds it, so a run is queued, or stopped, in the
same transaction. The worker's pass (`keep_up`) finds what only time changes: a pause that ends, a limit with room again,
a wait to look at; and the runs that were cut short.
"""

import uuid
from uuid import UUID

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.recorded import today
from jess.commands.followers import follow_tables
from jess.commands.item_work.cards import close_cards, stuck
from jess.commands.item_work.cut import may_have_acted, take_back
from jess.commands.item_work.holding import HeldBy, Known, at_limit, read_known
from jess.commands.item_work.together import keep_failed, prepare_next
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, Owner, Status
from jess.commands.layer import Actor, ChangeSetRow, CommandError, execute, recording
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.parking import carry_sources, go_on_from
from jess.commands.runs.questions import drop_questions
from jess.commands.runs.stopping import stop_in
from jess.db.agent import agent_of
from jess.db.fencing import fence_of
from jess.db.item_work_models import ItemWork
from jess.db.models import Item, WaitingOn
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.db.work_offer_models import TAKEN, WorkOffer

MOST_IN_A_ROW = 3
# Closing its own task is code's alone, from how the run says it ended
_NOT_FOR_IT = {"items_bring_back", "items_complete", "items_drop", "items_set_aside", "items_wait"}
CUT_AFTER_ACTING = "I was stopped in the middle, after I may have done something outside Jess. Look at what is done before I try again."
_CUT_AND_CHANGED = (
    "I was stopped in the middle, and what I had written was changed since. Look at it before I try again."
)
_CUT_OFTEN = "I was stopped in the middle three times in a row."
_BUG = "I hit a bug of mine. Its details are in my log."
_AS_NEW = {"doing": None, "looks_on": None, "limited_at": None, "limit_room": None}
# What a task of Jess's own is, to be worked on
_OURS = (Item.owner == Owner.JESS, Item.done_kind == "finite")


async def look(session: AsyncSession) -> None:
    """Bring the work in step with its tasks, in a change set under way. Again at once, it changes nothing."""
    if agent_of(session) is not None:
        return  # it can't read all of what holds a task: the worker's next pass does
    await _count_no_more(session)
    await _look_when_you_say(session)
    await _take_on(session)
    await prepare_next(session)
    query = select(ItemWork).where(ItemWork.state != "ended").order_by(ItemWork.id)
    query = query.with_for_update(skip_locked=True).execution_options(populate_existing=True)
    if not (rows := list((await session.scalars(query)).all())):
        return
    here = await _runs_here(session)
    known = await read_known(session, [each.item_id for each in rows])
    for work in rows:
        # A run never stops itself: its end looks again
        if work.run_id not in here or work.state == "held":
            await _settle(session, work, known)


async def _runs_here(session: AsyncSession) -> set[UUID]:
    """The run whose transaction this is, and those it works for."""
    fence, found = fence_of(session), set[UUID]()
    at = None if fence is None else fence.run_id
    while at is not None:
        found.add(at)
        at = await session.scalar(select(Run.parent_run_id).where(Run.id == at))
    return found


async def _count_no_more(session: AsyncSession) -> None:
    """Taken from Jess, or set aside: given to it again, or brought back, the task starts anew."""
    away = select(Item.id).where(or_(Item.owner != Owner.JESS, Item.status == Status.PAUSED))
    ended = update(ItemWork).where(ItemWork.state == "ended", ~ItemWork.let_go, ~ItemWork.prepares)
    await session.execute(ended.where(ItemWork.item_id.in_(away)).values(let_go=True))


async def _look_when_you_say(session: AsyncSession) -> None:
    """It looks again on the day the wait has now: you may have moved it."""
    moved = update(ItemWork).where(ItemWork.looks_on.is_not(None), ItemWork.looks_on != WaitingOn.chase_on)
    moved = moved.where(WaitingOn.item_id == ItemWork.item_id, WaitingOn.closed_at.is_(None))
    await session.execute(moved.values(looks_on=WaitingOn.chase_on).execution_options(synchronize_session=False))


async def _take_on(session: AsyncSession) -> None:
    """The tasks of Jess's that nothing was done for yet. A repeating one, for each of its times that came."""
    query = select(Item.id).where(*_OURS, Item.state == "active", Item.status.in_(OPEN_STATUSES))
    query = query.where(~exists().where(ItemWork.item_id == Item.id, ItemWork.state != "ended"))
    ids = (await session.scalars(query)).all()
    if not ids:
        return
    known, user_id = await read_known(session, ids), await require_user(session)
    counted = select(ItemWork.item_id, ItemWork.occurrence_id)
    counted = counted.where(ItemWork.item_id.in_(ids), ~ItemWork.let_go, ~ItemWork.prepares, ~ItemWork.off_schedule)
    done = {(row.item_id, row.occurrence_id) for row in await session.execute(counted)}
    for item_id in ids:
        occurrence = known.occurrence(item_id)
        if (item_id, occurrence) in done or (occurrence is None and known.held_by(item_id) is HeldBy.WAITING):
            continue
        values = {"id": uuid.uuid7(), "user_id": user_id, "item_id": item_id, "occurrence_id": occurrence}
        await session.execute(insert(ItemWork).values(**values).on_conflict_do_nothing())


async def _settle(session: AsyncSession, work: ItemWork, known: Known) -> None:
    item = known.tree.rows.get(work.item_id)
    is_ours = item is not None and item.owner == Owner.JESS
    over = item is None or item.status not in OPEN_STATUSES
    over |= (
        not work.off_schedule
        and work.occurrence_id is not None
        and known.occurrence(work.item_id) != work.occurrence_id
    )
    over |= work.together and item is not None and item.owner != Owner.TOGETHER
    if over or not (is_ours or work.prepares) or await _is_taken_back(session, work):
        await let_go(session, work)
        return
    if is_ours and work.prepares:
        await change(session, work, prepares=False)
    by = known.held_by(work.item_id, off_schedule=work.off_schedule, prepares=work.prepares)
    if work.state == "working" and by not in {None, HeldBy.STEPS} and work.run_id is not None:
        await stop_in(session, work.run_id)
        await change(session, work, state="held", doing=None)
    elif work.state == "held" and by is None and not await at_limit(session, work):
        await _start(session, work, tainted=await _is_tainted(session, work))


async def _is_taken_back(session: AsyncSession, work: ItemWork) -> bool:
    """Your yes to the offer it came from, or its start by itself, was undone."""
    taken = select(WorkOffer.id).where(WorkOffer.id == work.offer_id, WorkOffer.state.in_(TAKEN))
    return work.offer_id is not None and await session.scalar(taken) is None


async def _is_tainted(session: AsyncSession, work: ItemWork) -> bool:
    asked = exists().where(Run.id == work.asked_by_run_id, Run.tainted)
    return bool(await session.scalar(select(or_(Item.tainted, asked)).where(Item.id == work.item_id)))


async def change(session: AsyncSession, work: ItemWork, **values: object) -> None:
    await session.execute(update(ItemWork).where(ItemWork.id == work.id).values(**values))
    await session.refresh(work)


async def let_go(session: AsyncSession, work: ItemWork) -> None:
    """End it without a word, as you did something else with the task."""
    if work.run_id is not None:
        await stop_in(session, work.run_id)
        await session.execute(update(Run).where(Run.id == work.run_id).values(state=None))
    await close_cards(session, work.item_id, work.run_id)
    await change(session, work, state="ended", ended_at=func.now(), doing=None, let_go=True)


async def _start(session: AsyncSession, work: ItemWork, *, tainted: bool) -> None:
    from jess.agents.task_work import work_on_task  # noqa: PLC0415 - it uses models, which use commands
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    last = None if work.run_id is None else await session.get(Run, work.run_id, populate_existing=True)
    if last is not None and last.status in {"stopped", "interrupted"} and await may_have_acted(session, last.id):
        if work.together:
            await keep_failed(session, work, CUT_AFTER_ACTING)
        await (await stuck(session, work, CUT_AFTER_ACTING)).apply(session)
        await change(session, work, state="ended", ended_at=func.now())
        return
    if last is not None and last.state is not None:
        # Stopped at a limit, or cut after it had gone on: it still has where it was
        await go_on_from(session, last, {})
        await change(session, work, **_AS_NEW)
        return
    grants = grants_for(RunKind.AGENT, "background") - _NOT_FOR_IT
    if work.together:
        # What it would ask, it asks in the chat the task's time opens
        grants -= {"ask_user"}
    new = NewRun(RunKind.AGENT, "background", grants=grants, item_id=work.item_id, tainted=tainted)
    run_id = await queue_run(session, work_on_task, new)
    if work.asked_by_run_id is not None:
        await carry_sources(session, work.asked_by_run_id, run_id)
    await change(session, work, state="working", run_id=run_id, **_AS_NEW)


async def look_again(session: AsyncSession) -> None:
    """The same, on its own: what only time changed."""
    async with recording(session, ChangeSetRow(actor=Actor.SYSTEM, summary="Went on with Jess's tasks")):
        await look(session)


async def keep_up(session: AsyncSession) -> None:
    """The worker's pass."""
    cut = select(ItemWork.id).join(Run, Run.id == ItemWork.run_id)
    cut = cut.where(ItemWork.state == "working", Run.status != "running").order_by(ItemWork.id)
    for work_id in (await session.scalars(cut)).all():
        await _after_cut(session, work_id)
    waits = select(ItemWork).where(ItemWork.state == "held", ItemWork.looks_on <= await today(session))
    for work in (await session.scalars(waits.with_for_update(skip_locked=True))).all():
        await _look_at_wait(session, work)
    await look_again(session)


async def _look_at_wait(session: AsyncSession, work: ItemWork) -> None:
    """The day it said to look again: the wait is over, for it to see what came."""
    await change(session, work, looks_on=None)
    status = await session.scalar(select(Item.status).where(Item.id == work.item_id))
    if status == Status.WAITING:
        await execute(session, ChangeItem(item_id=work.item_id, status=Status.IN_PROGRESS), actor=Actor.JESS)


async def _after_cut(session: AsyncSession, work_id: UUID) -> None:
    """Its run ended without a word: cut with its process, or stopped by you."""
    query = select(ItemWork, Run).join(Run, Run.id == ItemWork.run_id).where(ItemWork.id == work_id)
    query = query.where(ItemWork.state == "working", Run.status != "running").with_for_update()
    row = (await session.execute(query.execution_options(populate_existing=True))).first()
    if row is None:
        return
    work, run = row
    await drop_questions(session, run_id=run.id)
    if run.status == "stopped":
        await change(session, work, state="ended", ended_at=func.now(), doing=None)
        return
    many = work.in_a_row + 1
    why = await _why_not_again(session, run, many)
    if why is None:
        await change(session, work, state="held", in_a_row=many, doing=None)
    else:
        await give_up(session, work, why)


async def _why_not_again(session: AsyncSession, run: Run, many: int) -> str | None:
    if run.status == "finished":
        return _BUG
    if await may_have_acted(session, run.id):
        return CUT_AFTER_ACTING
    if not await take_back(session, run):
        return _CUT_AND_CHANGED
    return _CUT_OFTEN if many >= MOST_IN_A_ROW else None


async def give_up(session: AsyncSession, work: ItemWork, why: str) -> None:
    """End it with its card. Never in a change set under way."""
    if work.together:
        await keep_failed(session, work, why)
    await change(session, work, state="ended", ended_at=func.now(), doing=None)
    try:
        await execute(session, await stuck(session, work, why), actor=Actor.JESS)
    except CommandError:
        # The task was deleted meanwhile
        return


follow_tables(
    {"allowances", "blocks", "conditions", "item_links", "items", "occurrences", "spaces", "waiting_on", "work_offers"},
    look,
)
