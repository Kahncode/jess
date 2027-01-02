"""
The worker's loop over wakes (tech §3.1): claim what is due, then sleep until the next wake, at most a minute.

Writing a wake that is due notifies `jess_wakes` (a trigger), and so does lifting the update pause: the loop wakes at
once, so a wake due now runs within a second. Each pass is one transaction: it marks the runs cut short interrupted,
finds what happened that starts a routine (`jess.commands.routines.watching`), then claims the due wakes (`jess.commands.runs.starting`), holding some back after a restart (the gentle restart).
While the update pause is on, a pass claims nothing. Then it looks after the work that chats handed over, and Jess's on
its tasks, looks for work to offer on yours, follows the numbers of your goals, and looks at what waits out a trip.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import psycopg
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.work_reports import tell_ended
from jess.chat.work_waiting import go_on_when_settled
from jess.commands.goals.looking import start_looks
from jess.commands.goals.proposing import propose_measures
from jess.commands.item_work.keeping_up import keep_up
from jess.commands.routines.chaining import go_on_after_cuts
from jess.commands.routines.watching import watch_events
from jess.commands.runs.starting import CLAIM_BATCH, Restart, claim_due_wakes, next_due, recover_interrupted
from jess.commands.trips.placing import look_ahead
from jess.commands.work_offers.looking import look_for_work
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError, wakes_may_be_claimed
from jess.db.user import act_for_instance_user
from shared.core.logging import get_logger

CHANNEL = "jess_wakes"
# The longest the loop sleeps: it then also finds the runs a stopped worker left
MAX_SLEEP_SECONDS = 60.0
# After the database failed, before the loop tries again
RETRY_SECONDS = 5.0

type Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


async def claim_pass(database: Database, now: datetime, restart: Restart) -> float:
    """One pass at `now`: recover, then claim what is due. Return how long to sleep before the next one."""
    # The claim applies the pause itself, after the job-starts lock, in the order a pause takes them
    async with database.transaction(ignore_pause=True) as session:
        if not await wakes_may_be_claimed(session) or await act_for_instance_user(session) is None:
            return MAX_SLEEP_SECONDS
        await recover_interrupted(session)
        await _look_for_events(session, now)
        if await claim_due_wakes(session, now, restart) >= CLAIM_BATCH:
            return 0
        due_at = await next_due(session, now)
    await _look_after_work(database)
    await _try_pass(database, look_for_work, "look for work to offer")
    await _try_pass(database, start_looks, "read the numbers of goals")
    await _try_pass(database, propose_measures, "propose how to measure a goal")
    await _try_pass(database, look_ahead, "look at what waits until a trip is over")
    if now < restart.models_from:  # the wakes held back since the restart may start then
        due_at = restart.models_from if due_at is None else min(due_at, restart.models_from)
    if due_at is None:
        return MAX_SLEEP_SECONDS
    return min(max((due_at - now).total_seconds(), 0), MAX_SLEEP_SECONDS)


async def _look_for_events(session: AsyncSession, now: datetime) -> None:
    """Whatever stops it, the wakes that are due are claimed."""
    try:
        async with session.begin_nested():
            await watch_events(session, now)
    except Exception:  # noqa: BLE001 - at the next pass
        get_logger().exception("The worker could not look for what starts a routine")


async def _look_after_work(database: Database) -> None:
    """The work chats handed over: what was cut is told there, and what waited for you goes on. And the routines' parts."""
    try:
        async with database.transaction() as session:
            if await act_for_instance_user(session) is not None:
                await tell_ended(session)
                await go_on_when_settled(session)
                await go_on_after_cuts(session)
                await keep_up(session)
    except JessIsUpdatingError:
        pass  # at the next pass


async def _try_pass(database: Database, work: Callable[[AsyncSession], Awaitable[None]], does: str) -> None:
    """What Jess could do on your tasks and goals. Each apart, so that whatever stops it, the work under way goes on."""
    try:
        async with database.transaction() as session:
            if await act_for_instance_user(session) is not None:
                await work(session)
    except JessIsUpdatingError:
        pass  # at the next pass
    except Exception:  # noqa: BLE001 - at the next pass
        get_logger().exception("The worker could not do a part of its pass", part=does)


async def _listen_and_claim(database: Database, url: str, restart: Restart, clock: Clock) -> None:
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as listener:
        # Listening first, so a wake written during a pass is not missed
        await listener.execute(f"LISTEN {CHANNEL}")
        while True:
            delay = await claim_pass(database, clock(), restart)
            if delay > 0:
                async for _ in listener.notifies(timeout=delay, stop_after=1):
                    pass


async def watch_wakes(database: Database, url: str, restart: Restart, clock: Clock = utc_now) -> None:
    """Claim wakes as they come due, until cancelled. A database outage is logged, and the loop tries again."""
    while True:
        try:
            await _listen_and_claim(database, url, restart, clock)
        except Exception as error:  # noqa: BLE001 - an outage must not stop the worker
            get_logger().warning("The worker could not claim its wakes", error=repr(error))
        await asyncio.sleep(RETRY_SECONDS)
