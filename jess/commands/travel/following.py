"""
Travel follows what it is for (features §7): after a sync or a plan, what no longer holds is written again.

A job that holds no transaction from one step to the next. Your own changes to its events are taken over first, then the
trips are worked out, then each account's are written, with what they came from read again under the lock that keeps
syncs away. An account that can't be written stops no other: it is tried again later, with growing waits.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.writes import CalendarWriteFailedError, Reason
from jess.commands.calendars.writing import hold_syncs
from jess.commands.layer import Actor
from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.rows import TripRow, WriteTravel
from jess.commands.travel.situation import Situation, read_situation
from jess.commands.travel.times import WhyUnknown
from jess.commands.travel.writing import KNOWN, Change, Known, changes_for, ways_of, without_events, write_changes
from jess.commands.travel.yours import elsewhere, take_over
from jess.jobs import Work, defer, defer_at, long_job
from jess.providers.problems import ProviderError
from jess.settings import get_settings
from shared.core.logging import get_logger

NAME = "travel.follow"
_FIRST_WAIT, _LONGEST_WAIT = timedelta(minutes=10), timedelta(hours=6)
# How many events that can't be written are left aside, one after the other, before the rest of an account waits too
_ASIDE = 5


@long_job(name=NAME)
async def follow(work: Work, digest: str, tries: int = 0) -> None:  # noqa: ARG001 - looked for in the queue
    """`digest`: what there was to do when it was queued, so the same isn't queued twice."""
    client = SecretsClient(get_settings().secrets)
    try:
        await follow_travel(work, client, KNOWN, datetime.now(UTC), tries)
    finally:
        await client.close()


async def follow_travel(work: Work, client: SecretsClient, known: Known, now: datetime, tries: int = 0) -> None:
    try:
        async with work.transaction() as session:
            await take_over(session, client, now)
    except ProviderError as error:
        # Until your changes are known, nothing of yours may be written over
        get_logger().warning("Travel couldn't be read", problem=error.problem)
    else:
        async with work.transaction() as session:
            changes = await _worked_out(session, client, known, await read_situation(session, now), now)
        for account in sorted({_account(each) for each in changes}):
            await _write_account(work, client, [each for each in changes if _account(each) == account], now)
    async with work.transaction() as session:
        if (digest := await _to_do(session, now)) and not await _is_queued(session, digest):
            wait = min(_FIRST_WAIT * 2 ** min(tries, 10), _LONGEST_WAIT)
            await defer_at(session, now + wait, follow, digest=digest, tries=tries + 1)


def _account(change: Change) -> str:
    """Whose calendar it changes, or nobody's."""
    return calendar.account_id if (calendar := change.touches) else ""


async def _worked_out(
    session: AsyncSession, client: SecretsClient, known: Known, situation: Situation, now: datetime
) -> list[Change]:
    ways = ways_of(session, client, known, situation.home, now)
    found = [Change(None, row) for row in situation.gone]
    for each in situation.to_write:
        found += await changes_for(ways, situation, each)
    return found


async def _write_account(work: Work, client: SecretsClient, changes: list[Change], now: datetime) -> None:
    held: set[str] = set()
    for _ in range(_ASIDE):
        try:
            async with work.transaction() as session:
                await _write(session, client, without_events(changes, held), now)
        except CalendarWriteFailedError as error:
            get_logger().warning("Travel couldn't be written", reason=error.reason.value)
            if error.reason is Reason.CHANGED and error.event_id is not None and error.event_id not in held:
                held.add(error.event_id)
                continue
            async with work.transaction() as session:
                await _tell_not_written(session, client, changes, now)
        return


async def _write(session: AsyncSession, client: SecretsClient, changes: Sequence[Change], now: datetime) -> None:
    accounts = {row.account_id for each in changes for row in (each.was,) if row and row.account_id}
    accounts |= {each.goes_in.account_id for each in changes if each.goes_in}
    if accounts:
        await hold_syncs(session, accounts)
    if still := await _still_right(session, changes, now):
        await _record(session, client, still, now)


async def _still_right(session: AsyncSession, changes: Sequence[Change], now: datetime) -> list[Change]:
    """Without those whose event, block or trip changed while the times were asked for: they are for the next one."""
    situation = await read_situation(session, now)
    wanted = {(key, each.digest) for each in situation.to_write for key in each.keys}
    return [
        each
        for each in changes
        if (each.now is None and each.was in situation.gone)
        or (
            (each.now is not None and (each.now.key, each.now.made_from) in wanted)
            and situation.rows.get(each.now.key) == each.was
        )
    ]


async def _record(session: AsyncSession, client: SecretsClient, changes: Sequence[Change], now: datetime) -> None:
    gone = tuple(each.was.id for each in changes if each.now is None and each.was is not None)

    def command(rows: tuple[TripRow, ...]) -> WriteTravel:
        # One that was tried again with the same answer says nothing new
        before = {each.was.id: each.was for each in changes if each.was}
        return WriteTravel(rows=tuple(row for row in rows if before.get(row.id) != row), gone=gone)

    if gone or any(each.now != each.was for each in changes):
        await write_changes(session, client, changes, command, actor=Actor.JESS, now=now)


async def _tell_not_written(
    session: AsyncSession, client: SecretsClient, changes: Sequence[Change], now: datetime
) -> None:
    """The events whose travel isn't in the calendar say so. One written before stays as it is, and is tried again."""
    told = []
    for each in changes:
        if each.now is None or (each.was is not None and each.was.google_event_id is not None):
            continue
        nowhere = {"why": WhyUnknown.NOT_WRITTEN, "starts_at": None, "ends_at": None}
        told.append(Change(each.now.model_copy(update=nowhere) if each.now.starts_at else each.now, each.was))
    await _record(session, client, await _still_right(session, told, now), now)


async def queue_travel(session: AsyncSession, now: datetime) -> None:
    """After a sync or a plan: queue the job when there is something to do that isn't waiting already."""
    if (digest := await _to_do(session, now)) and not await _is_queued(session, digest):
        # What waited to be tried again is part of what there is to do now
        waiting = text("DELETE FROM procrastinate_jobs WHERE task_name = :name AND status = 'todo'")
        await session.execute(waiting, {"name": NAME})
        await defer(session, follow, digest=digest)


async def _to_do(session: AsyncSession, now: datetime) -> str | None:
    situation = await read_situation(session, now)
    moved = [f"{each.id} {each.made_from}" for each in await elsewhere(session, now)]
    if not situation.to_write and not situation.gone and not moved:
        return None
    return " ".join([situation.digest, *moved])


async def _is_queued(session: AsyncSession, digest: str) -> bool:
    query = text(
        "SELECT EXISTS (SELECT 1 FROM procrastinate_jobs"
        " WHERE task_name = :name AND status = 'todo' AND args->>'digest' = :digest)"
    )
    return bool((await session.execute(query, {"name": NAME, "digest": digest})).scalar_one())
