"""
The plan kept up between two replans (features §7), by one job, `plan.keep_up`.

Three things alone happen without a yes:

- A block that an appointment came on moves to the next free time within your hours. All of those together are one
  change set: one line, one undo.
- A new task for these weeks takes free time within your rules, all of them (D111).
- A task whose time passed, and that isn't done, takes the next free time in the same way (D153, `slipping`): at the end
  of the day's plan, or before the next morning (`end_of_day`). All of a day's are one change set.

None moves anything else, and none touches a block you pinned. All the rest is asked with a card (`cards`), by the
same job right after, or once a day (`checking`): a task that fits only if something moves, one that would miss its due
date, a pinned block that something is on.

Every calendar is synced first; one that can't be read ends it there, and so
does a rule in your own words that doesn't answer. As in a replan, the solver runs with no
transaction open, and what it was given is read again before anything is written.
"""

import asyncio
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writes import CalendarWriteFailedError, Reason
from jess.commands.calendars.writing import hold_syncs
from jess.commands.layer import Actor, record_failure
from jess.commands.planning import arriving
from jess.commands.planning.beside import Conflict, conflicts_of
from jess.commands.planning.cards import CONFLICTS, close_matters, matter_of, open_matters, raise_about
from jess.commands.planning.checking import Asked, look_over
from jess.commands.planning.fresh import get_around, refresh
from jess.commands.planning.gathering import Gathered, gather
from jess.commands.planning.in_the_way import ask_what_is_in_the_way
from jess.commands.planning.in_time_off import but_for, or_in_time_off, to_look_into
from jess.commands.planning.offer_words import moved_words, planned_words
from jess.commands.planning.offers import Offer, OfferedMove, for_conflicts, for_task, still_good
from jess.commands.planning.own_answers import answered
from jess.commands.planning.own_words import UnansweredError
from jess.commands.planning.passed import Passed, find_slipped, keep_passed
from jess.commands.planning.refusing import why_words
from jess.commands.planning.result import Refusal, RefusedError, When
from jess.commands.planning.slipped_words import slipped_line
from jess.commands.planning.slipping import for_slipped, new_times
from jess.commands.planning.taking import changes_from, write_changes
from jess.commands.planning.writing import PlanOutdatedError
from jess.commands.secrets.client import SecretsClient
from jess.commands.time_off.asks import look_into
from jess.commands.zones import NoTimeZoneError
from jess.jobs import Work, defer_at, long_job
from jess.settings import get_settings

# How often it starts over when something changes meanwhile; the next sync, or the next check, tries again
ATTEMPTS = 4
_TRY_AGAIN = timedelta(minutes=10)
# With each wait twice the one before: most of a day
_MOST_TRIES = 6


def _utc_now() -> datetime:
    return datetime.now(UTC)


@long_job(name=arriving.JOB)
async def keep_up(work: Work, *, daily: bool = False, slipped: bool = False, tries: int = 0) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        done = await keep_plan(work, client, daily=daily, slipped=slipped, again=tries > 0)
    finally:
        await client.close()
    if not done and (daily or slipped) and tries < _MOST_TRIES:
        async with work.transaction() as session:
            again = datetime.now(UTC) + _TRY_AGAIN * 2**tries
            await defer_at(session, again, keep_up, daily=daily, slipped=slipped, tries=tries + 1)


async def keep_plan(  # noqa: PLR0913 - what to look at
    work: Work,
    client: SecretsClient,
    clock: Callable[[], datetime] = _utc_now,
    *,
    daily: bool = False,
    slipped: bool = False,
    again: bool = False,
) -> bool:
    """
    Whether it looked at everything: not while a calendar can't be read.

    `daily`: over the whole plan too. `slipped`: the day's plan is over. `again`: it said already why it couldn't.
    """
    async with work.transaction() as session:
        if not await arriving.is_planning(session):
            return True
    keeping = _Keeping(work, client, clock)
    for _ in range(ATTEMPTS):
        try:
            await refresh(work, client, clock())
            if await keeping.arrived() and (not slipped or await keeping.slipped()):
                if daily:
                    await keeping.look_over()
                return True
        except RefusedError as error:
            if slipped and not again:
                await _say_why(work, error.refusal, clock())
            return False
        except NoTimeZoneError:
            return False
    return False


async def _say_why(work: Work, refusal: Refusal, now: datetime) -> None:
    """In Activity, when something waits for a new time."""
    async with work.transaction() as session:
        if left := len(await find_slipped(session, now)):
            what = "what wasn't done in its time" if left > 1 else "a task that wasn't done in its time"
            summary = f"Couldn't find a new time for {what}, so nothing moved"
            await record_failure(session, actor=Actor.JESS, summary=summary, failure=why_words(refusal))


@dataclass
class _Keeping:
    work: Work
    client: SecretsClient
    clock: Callable[[], datetime]
    # The events Jess can't write: their blocks stay
    _held: set[str] = field(default_factory=set)

    async def _gather(self) -> tuple[Gathered, frozenset[str], list[UUID]]:
        """The plan as it is, the conflicts dealt with, and the new tasks that are ready, the most pressing first."""
        gathered = await answered(self.work, self._read)
        async with self.work.transaction() as session:
            known = await arriving.seen(session, gathered.week.now)
            new = arriving.ready_among(await arriving.new_tasks(session), gathered.wanted.values(), gathered.horizon)
        return gathered, known, sorted(new, key=lambda each: arriving.order_of(gathered.wanted[each]))

    async def _read(self) -> Gathered:
        async with self.work.transaction() as session:
            return await gather(session, self.clock(), self._held)

    async def _around(self, gathered: Gathered) -> Gathered:
        """To look for free time in: what is written is checked against what was gathered."""
        async with self.work.transaction() as session:
            return await get_around(session, self.client, gathered)

    async def arrived(self) -> bool:
        """Deal with what arrived, one thing after the other. False when something changed meanwhile."""
        while True:
            gathered, known, new = await self._gather()
            conflicts = [each for each in conflicts_of(gathered) if each.key not in known]
            if not conflicts and not new:
                return True
            done = self._make_way(gathered, conflicts) if conflicts else self._place(gathered, new[0])
            if not await done:
                return False

    async def _make_way(self, gathered: Gathered, conflicts: list[Conflict]) -> bool:
        free = [each for each in conflicts if each.block in gathered.movable]
        found = await asyncio.to_thread(for_conflicts, await self._around(gathered), free)
        moves = found.moves if found else ()
        moved = {each.block_id for each in moves}
        left = {each.key for each in conflicts if each.block.id not in moved}

        async def then(session: AsyncSession, _: UUID | None) -> None:
            await arriving.note_seen(session, conflicts)

        said = moved_words(moves, gathered.horizon.zone, gathered.week.now)
        if not await self._write(gathered, moves, said, then):
            return False
        if left:
            await self.look_over(left)
        return True

    async def _place(self, gathered: Gathered, item_id: UUID) -> bool:
        around = await self._around(gathered)
        found = await asyncio.to_thread(lambda: or_in_time_off(around, item_id, for_task(around, item_id)))
        moves = found.moves if isinstance(found, Offer) and found.within_rules else ()

        async def then(session: AsyncSession, _: UUID | None) -> None:
            await arriving.looked_at(session, [item_id])
            looking = await look_into(session, to_look_into(gathered, [item_id]), gathered.week.now)
            for each in but_for([found] if found and not moves else [], looking):
                await raise_about(session, each, gathered.week.now)

        said = planned_words(moves, gathered.horizon.zone, gathered.week.now)
        return await self._write(gathered, moves, said, then)

    async def slipped(self) -> bool:
        """New times for what wasn't done in its own, together; then a card for each that needs your yes."""
        async with self.work.transaction() as session:
            await ask_what_is_in_the_way(session, self.clock())
        gathered, slipped = await self._slipped()
        order = sorted(slipped, key=lambda each: arriving.order_of(gathered.wanted[each]))
        moves = await asyncio.to_thread(new_times, await self._around(gathered), order) if order else ()
        placed = {each.item_id for each in moves}

        async def then(session: AsyncSession, change_set_id: UUID | None) -> None:
            await keep_passed(session, [slipped[each] for each in placed], change_set_id)

        said = slipped_line(moves, gathered.horizon.zone, gathered.week.now) if moves else ""
        if moves and not await self._write(gathered, moves, said, then):
            return False
        return len(placed) == len(slipped) or await self._ask_about_slipped()

    async def _slipped(self) -> tuple[Gathered, dict[UUID, Passed]]:
        gathered, *_ = await self._gather()
        async with self.work.transaction() as session:
            found = await find_slipped(session, gathered.week.now)
        return gathered, {each.item_id: each for each in found if each.item_id in gathered.wanted}

    async def _ask_about_slipped(self) -> bool:
        gathered, slipped = await self._slipped()
        around = await self._around(gathered)
        offers = {}
        for item_id, each in slipped.items():
            was = When(starts_at=each.starts_at, ends_at=each.ends_at)
            found = await asyncio.to_thread(for_slipped, around, item_id, was)
            offers[item_id] = await asyncio.to_thread(or_in_time_off, around, item_id, found)

        async def then(session: AsyncSession, _: UUID | None) -> None:
            for item_id, offer in offers.items():
                # One that waits for something with no time itself is looked at again the next day
                if offer is not None:
                    await keep_passed(session, [slipped[item_id]])
                    await raise_about(session, offer, gathered.week.now, again=True)

        return await self._write(gathered, (), "", then)

    async def _write(
        self,
        gathered: Gathered,
        moves: Sequence[OfferedMove],
        said: str,
        then: Callable[[AsyncSession, UUID | None], Awaitable[None]],
    ) -> bool:
        """The moves, and what goes with them, if the plan is still as it was gathered."""
        try:
            async with self.work.transaction() as session:
                if (calendar := await jess_calendar(session)) is None:
                    return False
                await hold_syncs(session, {calendar.account_id})
                if await gather(session, gathered.week.now, self._held) != gathered:
                    return False
                change_set_id = None
                if moves:
                    changes, now = changes_from(gathered, moves), self.clock()
                    done = await write_changes(session, self.client, changes, said=said, actor=Actor.JESS, now=now)
                    change_set_id = done.change_set_id
                await then(session, change_set_id)
        except PlanOutdatedError, UnansweredError:
            return False
        except CalendarWriteFailedError as error:
            if error.event_id is not None and error.reason is not Reason.ACCOUNT:
                self._held.add(error.event_id)
            return False
        return True

    async def look_over(self, conflicts: Collection[str] | None = None) -> None:
        """Ask about what doesn't fit any more: over the whole plan, or about these conflicts alone. Nothing moves."""
        gathered, known, _ = await self._gather()
        gathered = await self._around(gathered)
        async with self.work.transaction() as session:
            cards = await open_matters(session)
        card = cards.get(CONFLICTS)
        # Those of the card there is stay in it
        asked = set(card.conflicts) if isinstance(card, Offer) else set()
        here = conflicts_of(gathered)
        news = [e for e in here if arriving.asked_key(e.key) not in known and (conflicts is None or e.key in conflicts)]
        mine = [each for each in here if each in news or each.key in asked]
        about = {each.item_id for key, each in cards.items() if key != CONFLICTS and each.item_id is not None}
        slipped = {
            each.item_id: each.stuck[0].was if each.stuck else None
            for each in cards.values()
            if isinstance(each, Offer) and each.slipped and each.item_id is not None
        }
        every = None if conflicts is None else frozenset[UUID]()
        what = Asked(conflicts=tuple(mine), tasks=every, also=frozenset(about), slipped=slipped)
        offers = await asyncio.to_thread(look_over, gathered, what)
        async with self.work.transaction() as session:
            kinds = to_look_into(gathered, gathered.asking if conflicts is None else ())
            looking = await look_into(session, kinds, gathered.week.now)
            for each in but_for(offers, looking):
                before = cards.get(matter_of(each))
                # An open card whose times were taken since shows the new ones
                again = before is not None and before != each and not still_good(gathered, before)
                await raise_about(session, each, gathered.week.now, again=again)
            await arriving.note_seen(session, mine, asked=True)
            if conflicts is None:
                await close_matters(session, cards.keys() - {matter_of(each) for each in offers})
