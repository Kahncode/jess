"""
The plan kept up between two replans (features §7), by one job, `plan.keep_up`.

Two things alone happen without a yes:

- A block that an appointment came on moves to the next free time within your hours. All of those together are one
  change set: one line, one undo.
- A new task for these weeks takes free time within your rules, all of them (D111).

Neither moves anything else, and neither touches a block you pinned. All the rest is asked with a card (`cards`), by the
same job right after, or once a day (`checking`): a task that fits only if something moves, one that would miss its due
date, a pinned block that something is on.

Every calendar is synced first; one that can't be read ends it there. As in a replan, the solver runs with no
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
from jess.commands.layer import Actor
from jess.commands.planning import arriving
from jess.commands.planning.beside import Conflict, conflicts_of
from jess.commands.planning.cards import CONFLICTS, close_matters, matter_of, open_matters, raise_about
from jess.commands.planning.checking import Asked, look_over
from jess.commands.planning.fresh import get_around, refresh
from jess.commands.planning.gathering import Gathered, gather
from jess.commands.planning.offer_words import moved_words, planned_words
from jess.commands.planning.offers import Offer, OfferedMove, for_conflicts, for_task, still_good
from jess.commands.planning.result import RefusedError
from jess.commands.planning.taking import changes_from, write_changes
from jess.commands.planning.writing import PlanOutdatedError
from jess.commands.secrets.client import SecretsClient
from jess.commands.series.engine import NoTimeZoneError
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
async def keep_up(work: Work, *, daily: bool = False, tries: int = 0) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        done = await keep_plan(work, client, daily=daily)
    finally:
        await client.close()
    if not done and daily and tries < _MOST_TRIES:
        async with work.transaction() as session:
            again = datetime.now(UTC) + _TRY_AGAIN * 2**tries
            await defer_at(session, again, keep_up, daily=True, tries=tries + 1)


async def keep_plan(
    work: Work, client: SecretsClient, clock: Callable[[], datetime] = _utc_now, *, daily: bool = False
) -> bool:
    """Whether it looked at everything: not while a calendar can't be read. `daily`: over the whole plan too."""
    async with work.transaction() as session:
        if not await arriving.is_planning(session):
            return True
    keeping = _Keeping(work, client, clock)
    for _ in range(ATTEMPTS):
        try:
            await refresh(work, client, clock())
            if await keeping.arrived():
                if daily:
                    await keeping.look_over()
                return True
        except RefusedError, NoTimeZoneError:
            return False
    return False


@dataclass
class _Keeping:
    work: Work
    client: SecretsClient
    clock: Callable[[], datetime]
    # The events Jess can't write: their blocks stay
    _held: set[str] = field(default_factory=set)

    async def _gather(self) -> tuple[Gathered, frozenset[str], list[UUID]]:
        """The plan as it is, the conflicts dealt with, and the new tasks that are ready, the most pressing first."""
        async with self.work.transaction() as session:
            gathered = await gather(session, self.clock(), self._held)
            known = await arriving.seen(session, gathered.week.now)
            new = arriving.ready_among(await arriving.new_tasks(session), gathered.wanted.values(), gathered.horizon)
        return gathered, known, sorted(new, key=lambda each: arriving.order_of(gathered.wanted[each]))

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

        async def then(session: AsyncSession) -> None:
            await arriving.note_seen(session, conflicts)

        said = moved_words(moves, gathered.horizon.zone, gathered.week.now)
        if not await self._write(gathered, moves, said, then):
            return False
        if left:
            await self.look_over(left)
        return True

    async def _place(self, gathered: Gathered, item_id: UUID) -> bool:
        found = await asyncio.to_thread(for_task, await self._around(gathered), item_id)
        moves = found.moves if isinstance(found, Offer) and found.within_rules else ()

        async def then(session: AsyncSession) -> None:
            await arriving.looked_at(session, [item_id])
            if found is not None and not moves:
                await raise_about(session, found, gathered.week.now)

        said = planned_words(moves, gathered.horizon.zone, gathered.week.now)
        return await self._write(gathered, moves, said, then)

    async def _write(
        self,
        gathered: Gathered,
        moves: Sequence[OfferedMove],
        said: str,
        then: Callable[[AsyncSession], Awaitable[None]],
    ) -> bool:
        """The moves, and what goes with them, if the plan is still as it was gathered."""
        try:
            async with self.work.transaction() as session:
                if (calendar := await jess_calendar(session)) is None:
                    return False
                await hold_syncs(session, {calendar.account_id})
                if await gather(session, gathered.week.now, self._held) != gathered:
                    return False
                if moves:
                    changes, now = changes_from(gathered, moves), self.clock()
                    await write_changes(session, self.client, changes, said=said, actor=Actor.JESS, now=now)
                await then(session)
        except PlanOutdatedError:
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
        what = Asked(conflicts=tuple(mine), tasks=None if conflicts is None else frozenset(), also=frozenset(about))
        offers = await asyncio.to_thread(look_over, gathered, what)
        async with self.work.transaction() as session:
            for each in offers:
                before = cards.get(matter_of(each))
                # An open card whose times were taken since shows the new ones
                again = before is not None and before != each and not still_good(gathered, before)
                await raise_about(session, each, gathered.week.now, again=again)
            await arriving.note_seen(session, mine, asked=True)
            if conflicts is None:
                await close_matters(session, cards.keys() - {matter_of(each) for each in offers})
