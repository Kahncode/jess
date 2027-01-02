"""
Replan (features §7, tech §2.3, §3.6): sync every calendar, plan the week, write it to the Jess calendar, and report.

A job that holds no transaction while it works, in steps:

1. Every calendar is synced. One that can't be read ends it there: nothing is planned or written.
2. What you changed in Google is taken over (`following`), then everything the plan depends on is read (`gathering`).
   Your rules in your own words are asked first, when something is new for them (`own_answers`): one that doesn't answer
   ends it there too.
3. The solver runs, in a thread, with no transaction open.
4. Under the lock that keeps syncs and other writes away, the same is read again. If anything differs, it starts over.
   If not, the events and the blocks are written as one change set (D79), and the run ends with its result.

An exception you allow is the same run, for one task beside the plan as it is.

A preview stops after step 3: its plan is shown and kept with the run, and nothing is written. Your yes to it is a run
too, which reads everything again and writes that plan, or shows a new one when something changed (`draft`).
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writes import CalendarWriteFailedError, Reason, WritableCalendar
from jess.commands.calendars.writing import hold_syncs, write_events
from jess.commands.layer import Actor, execute, record_failure
from jess.commands.planning.answering import offer_again
from jess.commands.planning.arriving import looked_at, note_seen
from jess.commands.planning.beside import conflicts_of
from jess.commands.planning.cards import follow_replan
from jess.commands.planning.draft import TIME_TO_READ, Draft, digest_of, has_begun
from jess.commands.planning.feasibility import changed_flags, due_at_risk
from jess.commands.planning.fresh import get_around, refresh
from jess.commands.planning.gathering import LOOK_AHEAD, Focus, Gathered, gather
from jess.commands.planning.in_the_way import ask_what_is_in_the_way
from jess.commands.planning.keeping import keep_up
from jess.commands.planning.offers import due_soon, from_result
from jess.commands.planning.own_answers import answered
from jess.commands.planning.own_words import UnansweredError
from jess.commands.planning.passed import find_slipped, keep_passed
from jess.commands.planning.placing import place_there
from jess.commands.planning.refusing import why_words
from jess.commands.planning.reporting import changed_in_google, result_of
from jess.commands.planning.result import PlanResult, Refusal, RefusedError, WhyRefused
from jess.commands.planning.runs import PlanRunKind, PlanRunView, end_run, is_running, read_draft, read_run
from jess.commands.planning.trips import with_travel
from jess.commands.planning.writing import (
    AllowedException,
    Changes,
    PlanOutdatedError,
    changes_of,
    command_for,
    events_of,
)
from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.following import queue_travel
from jess.commands.zones import NoTimeZoneError
from jess.db.fencing import RunStoppedError
from jess.db.item_models import Item
from jess.db.pause import JessIsUpdatingError
from jess.jobs import Priority, Work, defer, long_job
from jess.settings import get_settings
from jess.solver import Plan, Week, solve
from shared.core.logging import get_logger

# How often it starts over when something changes meanwhile, before it says so
ATTEMPTS = 4


def _utc_now() -> datetime:
    return datetime.now(UTC)


@long_job(name="plan.run", priority=Priority.CHAT)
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
    except JessIsUpdatingError, RunStoppedError:
        raise
    except Exception as error:
        get_logger().exception("The plan failed", run=str(run_id))
        await _refuse(work, run, Refusal(why=WhyRefused.FAILED, detail=type(error).__name__))
        raise
    else:
        return
    await _refuse(work, run, refusal)
    if refusal.why is WhyRefused.NO_LONGER_FREE and run.item_id is not None:
        await _offer_what_is_free(work, client, run.item_id, clock())


async def _offer_what_is_free(work: Work, client: SecretsClient, item_id: UUID, now: datetime) -> None:
    async def read() -> Gathered:
        async with work.transaction() as session:
            return await gather(session, now)

    try:
        gathered = await answered(work, read)
    except RefusedError:
        return  # The run said why it ended. The open card stays, and is checked again when answered
    async with work.transaction() as session:
        await offer_again(session, item_id, await get_around(session, client, gathered))


async def _refuse(work: Work, run: PlanRunView, refusal: Refusal) -> None:
    async with work.transaction() as session:
        if not await is_running(session, run.id):
            return
        await end_run(session, run.id, refusal=refusal)
        what = "a task with your exception" if run.kind is PlanRunKind.EXCEPTION else "your week"
        await record_failure(session, actor=Actor.JESS, summary=f"Couldn't plan {what}", failure=why_words(refusal))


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
        if self.of.kind is PlanRunKind.PREVIEW:
            if self.of.keeps is None or not await self._keep(self.of.keeps):
                await self._show()
            return
        for _ in range(ATTEMPTS):
            now = self.clock()
            await refresh(self.work, self.client, now)
            async with self.work.transaction() as session:
                await ask_what_is_in_the_way(session, now)
            gathered = await self._gather(now)
            week = await self._with_travel(gathered)
            plan = await asyncio.to_thread(self._solve, week)
            if await self._write(gathered, week, plan, now):
                return
        raise RefusedError(Refusal(why=WhyRefused.KEPT_CHANGING))

    async def _show(self) -> None:
        """Plan, and write nothing. What changes from here on is found when you say yes."""
        await refresh(self.work, self.client, self.clock())
        now = self.clock() + TIME_TO_READ
        gathered = await self._gather(now)
        week = await self._with_travel(gathered)
        plan = await asyncio.to_thread(self._solve, week)
        draft = Draft(now=now, made_from=digest_of(gathered), plan=plan)
        async with self.work.transaction() as session:
            await self._check_running(session)
            shown = replace(gathered, week=week)
            late, _ = await self._due_dates(session, shown, plan)
            result = result_of(shown, plan, changes_of(shown, plan), (), late)
            await end_run(session, self.of.id, result=result, draft=draft)

    async def _keep(self, shown: UUID) -> bool:
        """Write the plan shown, exactly. Not when a calendar, or anything else it was made from, changed since."""
        async with self.work.transaction() as session:
            draft = await read_draft(session, shown)
        if draft is None:
            return False
        await refresh(self.work, self.client, self.clock())
        gathered = await self._gather(draft.now)
        if digest_of(gathered) != draft.made_from or has_begun(changes_of(gathered, draft.plan), self.clock()):
            return False
        return await self._write(gathered, await self._with_travel(gathered), draft.plan, draft.now)

    def _solve(self, week: Week) -> Plan:
        if self._focus is None or self.of.place_at is None:
            return solve(week)
        return place_there(week, self._focus.item_id, self.of.place_at)

    async def _gather(self, now: datetime) -> Gathered:
        return await answered(self.work, lambda: self._read(now))

    async def _read(self, now: datetime) -> Gathered:
        async with self.work.transaction() as session:
            return await self._read_in(session, now)

    async def _read_in(self, session: AsyncSession, now: datetime) -> Gathered:
        return await gather(session, now, self._held, self._focus, self.of.week, self.of.keep_day)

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
                if await self._read_in(session, now) != gathered:
                    return False
                await self._record(session, calendar, replace(gathered, week=week), plan)
                # The trips of the blocks as they are now
                await queue_travel(session, now)
        except PlanOutdatedError, UnansweredError:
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
        await self._check_running(session)
        changes = changes_of(gathered, plan)
        late, flags = await self._due_dates(session, gathered, plan)
        in_google = await changed_in_google(session) if self._focus is None else ()
        # What gets a time now had one that passed: read before the new one is there
        slipped = await find_slipped(session, gathered.week.now)
        change_set_id = await self._write_blocks(session, calendar, gathered, changes, flags)
        # Dealt with: undone, `plan.keep_up` doesn't do the same again
        away = {each.id for each in (*(was for was, _, _ in changes.moved), *changes.removed)}
        await note_seen(session, [each for each in conflicts_of(gathered) if each.block.id in away])
        placed = {to.item_id for to, _ in changes.added}
        await keep_passed(session, [each for each in slipped if each.item_id in placed], change_set_id)
        if self._focus is None:
            await keep_passed(session, [each for each in slipped if each.item_id not in placed])
        result: PlanResult = result_of(gathered, plan, changes, in_google, late)
        await end_run(session, self.of.id, result=result, change_set_id=change_set_id)
        if self._focus is None:
            found = filter(None, (from_result(gathered, each, plan.blocks) for each in result.did_not_fit))
            unplaced = {each.item_id: each for each in found}
            late_ids = {each.task_id for each in plan.blocks if each.late and due_soon(gathered, each.task_id)}
            # What may ask for a time while you are off takes a search too
            late_ids |= unplaced.keys() & gathered.asking.keys()
            left = [each for each in unplaced.values() if each.item_id not in late_ids]
            if await follow_replan(session, left, late_ids, gathered.week.now):
                await defer(session, keep_up, daily=True)
            await looked_at(session, [each.id for each in gathered.week.tasks if each.minutes is not None])

    async def _check_running(self, session: AsyncSession) -> None:
        if not await is_running(session, self.of.id):
            raise RefusedError(Refusal(why=WhyRefused.FAILED, detail="interrupted"))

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
        sent, events = await events_of(session, calendar, changes)
        command = command_for(self.of.id, changes, events, flags, exception, keep_day=self.of.keep_day)
        if sent:
            done = await write_events(session, self.client, sent, command, actor=Actor.JESS, now=self.clock())
        else:
            done = await execute(session, command, actor=Actor.JESS)
        return done.change_set_id
