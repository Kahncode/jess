"""What slipped on a day, and where it went (features §12): for the brief, the wrap and the app. It moves nothing."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars.syncing import UnreadCalendar
from jess.commands.decisions.views import DecisionState
from jess.commands.items.common import OPEN_STATUSES, Status
from jess.commands.planning.passed import Passed, events_over, find_slipped, put_off
from jess.commands.planning.result import Refusal, When, WhyRefused
from jess.commands.planning.settled import IN_THE_WAY, TASK
from jess.commands.series.engine import NoTimeZoneError
from jess.db.calendar_models import CalendarSync
from jess.db.calendar_reads import unread
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.db.item_models import Item
from jess.db.models import ChangeSet, Decision
from jess.db.passed_models import PassedTime
from jess.db.planning_models import PlannedBlock
from jess.db.series_models import Occurrence, Series
from jess.providers.events import Period


class SlippedTask(BaseModel):
    item_id: UUID
    title: str
    was: When
    # When it is planned now; None: it has no time
    now: When | None
    # What gave it a new time, to undo: the same for all that Jess moved together. None: nothing did, or it was undone
    change_set_id: UUID | None
    # You did it after all
    done: bool
    # What was in your calendar then: maybe someone else's words. It then doesn't count as put off
    taken_by: list[str]
    # How often it was put off since it was last worked on
    put_off: int
    # The open card that asks about it
    decision_id: UUID | None


class SlippedDay(BaseModel):
    day: date
    tasks: list[SlippedTask]
    # Why those with no time have none yet: a calendar can't be read
    refusal: Refusal | None


async def read_slipped(session: AsyncSession, day: date, now: datetime) -> SlippedDay:
    row, undo = PassedTime, aliased(ChangeSet)
    undone = exists().where(undo.undoes == row.change_set_id)
    query = select(row, Item.title, Item.status, undone.label("undone")).join(Item, Item.id == row.item_id)
    shown = query.where(row.day == day, Item.status != Status.DROPPED).order_by(row.starts_at, row.id)
    tasks = []
    for kept, title, status, was_undone in await session.execute(shown):
        done = status == Status.DONE or await _done_since(session, kept.item_id, kept.created_at)
        passed = Passed(kept.item_id, title, kept.block_id, day, kept.starts_at, kept.ends_at, kept.event_there)
        by = None if was_undone or done else kept.change_set_id
        tasks.append(await _task(session, passed, now, done=done or status not in OPEN_STATUSES, by=by))
    try:
        waiting = [each for each in await find_slipped(session, now) if each.day == day]
    except NoTimeZoneError:
        waiting = []
    tasks += [await _task(session, each, now, done=False, by=None) for each in waiting]
    return SlippedDay(day=day, tasks=tasks, refusal=await _unread(session, now) if waiting else None)


async def _task(session: AsyncSession, passed: Passed, now: datetime, *, done: bool, by: UUID | None) -> SlippedTask:
    was = Period(starts_at=passed.starts_at, ends_at=passed.ends_at)
    block, card = PlannedBlock, Decision
    next_one = select(block.starts_at, block.ends_at).where(block.item_id == passed.item_id, block.ends_at > now)
    planned = (await session.execute(next_one.order_by(block.starts_at).limit(1))).first()
    keys = [f"{matter}{passed.item_id}" for matter in (IN_THE_WAY, TASK)]
    asked = select(card.id).where(card.matter_key.in_(keys), card.state == DecisionState.OPEN).order_by(card.id)
    return SlippedTask(
        item_id=passed.item_id,
        title=passed.title,
        was=When(starts_at=passed.starts_at, ends_at=passed.ends_at),
        now=When(starts_at=planned.starts_at, ends_at=planned.ends_at) if planned and not done else None,
        change_set_id=by,
        done=done,
        taken_by=await events_over(session, [was]) if passed.event_there else [],
        put_off=len((await put_off(session, passed.item_id)).times),
        decision_id=(await session.execute(asked.limit(1))).scalar_one_or_none(),
    )


async def _done_since(session: AsyncSession, item_id: UUID, since: datetime) -> bool:
    """One of the times of something that repeats."""
    one = select(Occurrence.id).join(Series, Series.id == Occurrence.series_id)
    query = one.where(Series.item_id == item_id, Occurrence.done_at > since).limit(1)
    return (await session.execute(query)).first() is not None


async def _unread(session: AsyncSession, now: datetime) -> Refusal | None:
    """The calendars that can't be read now, by what was last read of each."""
    problem = func.coalesce(Connection.problem, ConnectionRead.problem, CalendarSync.problem)
    query = (
        select(Connection.name, CalendarRow.id, CalendarRow.name.label("calendar"), problem.label("problem"))
        .outerjoin(CalendarRow, CalendarRow.connection_id == Connection.id)
        .outerjoin(ConnectionRead, ConnectionRead.connection_id == Connection.id)
        .outerjoin(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(Connection.account_id.is_not(None), unread(now), problem.is_not(None))
        .order_by(CalendarRow.id)
    )
    found = tuple(
        UnreadCalendar(account=row.name, calendar_id=row.id, calendar=row.calendar, problem=row.problem)
        for row in await session.execute(query)
    )
    return Refusal(why=WhyRefused.CALENDAR_UNREAD, unread=found) if found else None
