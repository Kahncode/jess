"""
Replan (features §7, tech §2.3, §3.6): sync every calendar, plan the week, write it to the Jess calendar, and report.

A job that holds no transaction while it works, in steps:

1. Every calendar is synced. One that can't be read ends it there: nothing is planned or written.
2. What you changed in Google is taken over (`following`), then everything the plan depends on is read (`gathering`).
3. The solver runs, in a thread, with no transaction open.
4. Under the lock that keeps syncs and other writes away, the same is read again. If anything differs, it starts over.
   If not, the events and the blocks are written as one change set (D79), and the run ends with its result.

An exception you allow is the same run, for one task beside the plan as it is.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRefused, busy_time
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.syncing import UnreadCalendar
from jess.commands.calendars.writes import CalendarWriteFailedError, Reason, WritableCalendar
from jess.commands.calendars.writing import hold_syncs, write_events
from jess.commands.layer import Actor, execute, record_failure
from jess.commands.planning.blocks import delete_events, place_events
from jess.commands.planning.feasibility import changed_flags, due_at_risk
from jess.commands.planning.following import follow_google
from jess.commands.planning.gathering import LOOK_AHEAD, Focus, Gathered, Horizon, gather
from jess.commands.planning.placing import place_there
from jess.commands.planning.reporting import changed_in_google, result_of
from jess.commands.planning.result import PlanResult, Refusal, RefusedError, WhyRefused
from jess.commands.planning.runs import PlanRunKind, PlanRunView, end_run, is_running, read_run
from jess.commands.planning.trips import with_travel
from jess.commands.planning.writing import AllowedException, Changes, PlanOutdatedError, changes_of, command_for
from jess.commands.secrets.client import SecretsClient
from jess.commands.series.engine import NoTimeZoneError
from jess.commands.travel.following import queue_travel
from jess.db.item_models import Item
from jess.db.pause import JessIsUpdatingError
from jess.jobs import Work, long_job
from jess.providers.events import Period
from jess.providers.problems import ProviderError
from jess.settings import get_settings
from jess.solver import Plan, Week, solve
from shared.core.logging import get_logger

# How often it starts over when something changes meanwhile, before it says so
ATTEMPTS = 4

_WORDS = {
    WhyRefused.CALENDAR_UNREAD: "A calendar couldn't be read, so nothing was planned",
    WhyRefused.NO_TIME_ZONE: "Your home time zone isn't set",
    WhyRefused.NO_JESS_CALENDAR: "The Jess calendar isn't set up",
    WhyRefused.WRITE_FAILED: "The Jess calendar couldn't be written",
    WhyRefused.KEPT_CHANGING: "Something changed each time while I was planning",
    WhyRefused.NO_LONGER_FREE: "That time is no longer free",
    WhyRefused.FAILED: "Something unexpected stopped it",
}


def _utc_now() -> datetime:
    return datetime.now(UTC)


@long_job(name="plan.run")
async def run_plan(work: Work, run_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await plan(work, client, UUID(run_id))
    finally:
        await client.close()


async def plan(work: Work, client: SecretsClient, run_id: UUID, clock: Callable[[], datetime] = _utc_now) -> None:
    """Carry out the run. Whatever stops it is kept with it, but an update, which interrupts it."""
    async with work.transaction() as session:
        run = await read_run(session, run_id)
    if run is None or run.finished_at is not None:
        return
    try:
        await _Planning(work, client, run, clock).run()
    except RefusedError as error:
        refusal = error.refusal
    except NoTimeZoneError:
        refusal = Refusal(why=WhyRefused.NO_TIME_ZONE)
    except JessIsUpdatingError:
        raise
    except Exception as error:
        get_logger().exception("The plan failed", run=str(run_id))
        await _refuse(work, run, Refusal(why=WhyRefused.FAILED, detail=type(error).__name__))
        raise
    else:
        return
    await _refuse(work, run, refusal)


async def _refuse(work: Work, run: PlanRunView, refusal: Refusal) -> None:
    async with work.transaction() as session:
        if not await is_running(session, run.id):
            return
        await end_run(session, run.id, refusal=refusal)
        why = _WORDS[refusal.why] + "".join(f"; {each.calendar or each.account}" for each in refusal.unread)
        summary = (
            "Couldn't plan your week" if run.kind is PlanRunKind.REPLAN else "Couldn't plan a task with your exception"
        )
        await record_failure(session, actor=Actor.JESS, summary=summary, failure=why)


@dataclass
class _Planning:
    work: Work
    client: SecretsClient
    of: PlanRunView
    clock: Callable[[], datetime]
    # The events that changed under the plan twice, or that say more than Jess can write: their blocks stay
    _held: set[str] = field(default_factory=set)
    _refused_once: set[str] = field(default_factory=set)

    @property
    def _focus(self) -> Focus | None:
        if self.of.item_id is None or self.of.rule_id is None:
            return None
        return Focus(self.of.item_id, self.of.rule_id)

    async def run(self) -> None:
        for _ in range(ATTEMPTS):
            now = self.clock()
            await self._sync(now)
            gathered = await self._gather(now)
            week = await self._with_travel(gathered)
            plan = await asyncio.to_thread(self._solve, week)
            if await self._write(gathered, week, plan, now):
                return
        raise RefusedError(Refusal(why=WhyRefused.KEPT_CHANGING))

    def _solve(self, week: Week) -> Plan:
        if self._focus is None or self.of.place_at is None:
            return solve(week)
        return place_there(week, self._focus.item_id, self.of.place_at)

    async def _sync(self, now: datetime) -> None:
        """What a transaction that waits for a provider wrote is told once it ends, so this is one of its own."""
        async with self.work.transaction() as session:
            starts_at = (await Horizon.read(session, now)).starts_at
            busy = await busy_time(session, self.client, Period(starts_at=starts_at, ends_at=now + LOOK_AHEAD), now)
        if isinstance(busy, BusyRefused):
            raise RefusedError(Refusal(why=WhyRefused.CALENDAR_UNREAD, unread=busy.unread))

    async def _gather(self, now: datetime) -> Gathered:
        async with self.work.transaction() as session:
            calendar = await jess_calendar(session)
            try:
                await follow_google(session, self.client, now)
            except ProviderError as error:
                name = calendar.external_id if calendar else ""
                unread = UnreadCalendar(account=name, problem=error.problem)
                raise RefusedError(Refusal(why=WhyRefused.CALENDAR_UNREAD, unread=(unread,))) from error
        async with self.work.transaction() as session:
            return await gather(session, now, self._held, self._focus)

    async def _with_travel(self, gathered: Gathered) -> Week:
        """The week with the time to get around. What Google Maps doesn't tell counts for nothing: never a guess."""
        async with self.work.transaction() as session:
            return await with_travel(session, self.client, gathered.week, gathered.places)

    async def _write(self, gathered: Gathered, week: Week, plan: Plan, now: datetime) -> bool:
        """Whether it was written: not when something the plan was made from changed."""
        try:
            async with self.work.transaction() as session:
                if (calendar := await jess_calendar(session)) is None:
                    raise RefusedError(Refusal(why=WhyRefused.NO_JESS_CALENDAR))
                await hold_syncs(session, {calendar.account_id})
                if await gather(session, now, self._held, self._focus) != gathered:
                    return False
                await self._record(session, calendar, replace(gathered, week=week), plan)
                # The trips of the blocks as they are now
                await queue_travel(session, now)
        except PlanOutdatedError:
            return False
        except CalendarWriteFailedError as error:
            if error.left or error.reason not in (Reason.CHANGED, Reason.NOT_RECORDED):
                detail = error.problem.problem.value if error.problem else error.reason.value
                raise RefusedError(Refusal(why=WhyRefused.WRITE_FAILED, left=error.left, detail=detail)) from error
            if error.event_id is not None:
                # Once, the next sync may explain it. Twice, it is an event Jess can't write
                (self._held if error.event_id in self._refused_once else self._refused_once).add(error.event_id)
            return False
        return True

    async def _record(self, session: AsyncSession, calendar: WritableCalendar, gathered: Gathered, plan: Plan) -> None:
        if not await is_running(session, self.of.id):
            raise RefusedError(Refusal(why=WhyRefused.FAILED, detail="interrupted"))
        changes = changes_of(gathered, plan)
        late, flags = await self._due_dates(session, gathered, plan)
        in_google = await changed_in_google(session) if self._focus is None else ()
        change_set_id = await self._write_blocks(session, calendar, gathered, changes, flags)
        result: PlanResult = result_of(gathered, plan, changes, in_google, late)
        await end_run(session, self.of.id, result=result, change_set_id=change_set_id)

    async def _due_dates(
        self, session: AsyncSession, gathered: Gathered, plan: Plan
    ) -> tuple[tuple[UUID, ...], dict[UUID, bool]]:
        if self._focus is not None:
            return (), {}
        late = due_at_risk(gathered, plan, gathered.week.now + LOOK_AHEAD)
        flagged = (await session.execute(select(Item.id).where(Item.due_at_risk))).scalars().all()
        return late, changed_flags(flagged, late)

    async def _write_blocks(
        self,
        session: AsyncSession,
        calendar: WritableCalendar,
        gathered: Gathered,
        changes: Changes,
        flags: dict[UUID, bool],
    ) -> UUID | None:
        """Its change set, None when nothing changes."""
        exception = None
        if (focus := self._focus) is not None:
            until = gathered.week.period.ends_at
            exception = AllowedException(item_id=focus.item_id, rule_id=focus.rule_id, until=until)
        places = [to for _, to, _ in changes.moved] + [to for to, _ in changes.added]
        writes = await place_events(session, calendar, places)
        gone = [each.event_id for each in changes.removed if each.event_id]
        removed = await delete_events(session, calendar, gone)
        events = {block_id: (calendar.external_id, write.event_id) for block_id, write in writes.items()}
        command = command_for(self.of.id, changes, events, flags, exception)
        if sent := [*removed, *writes.values()]:
            done = await write_events(session, self.client, sent, command, actor=Actor.JESS, now=self.clock())
        else:
            done = await execute(session, command, actor=Actor.JESS)
        return done.change_set_id
