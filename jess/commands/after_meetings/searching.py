"""
The search for a meeting's notes (features §5b): when Jess looks, less and less often, and how it ends.

It ends when the notes are gone through, or a day after the meeting, with no alert: an evening wrap says so. A service
that refuses for now isn't a failure: the search only waits.
"""

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.after_meetings.found import Looked, Notes
from jess.commands.after_meetings.keeping import keep
from jess.commands.after_meetings.meetings import Meeting
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.series import clock
from jess.db.notes_search_models import FoundNotesRow, NotesSearch, NotesWait
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.jobs import defer_at, job

# After the end of the meeting. The last look is a day after it
LOOKS = tuple(timedelta(minutes=each) for each in (5, 15, 30, 60, 120, 240, 480, 960, 1440))
# Another place may still give fuller ones
_FOR_THE_OTHERS = timedelta(minutes=30)
# A run cut short, as by a restart, is taken over then
_LOOK_AGAIN = timedelta(minutes=10)


def next_look(ends_at: datetime, now: datetime) -> datetime | None:
    """None: a day is over."""
    return next((ends_at + each for each in LOOKS if ends_at + each > now), None)


async def search_notes(session: AsyncSession, meeting: Meeting, servers: Sequence[UUID], now: datetime) -> NotesSearch:
    """The meeting's one search, whatever asks for it. Another routine may add a service to look in, until it ends."""
    first = max(meeting.ends_at + LOOKS[0], now)
    row = NotesSearch
    new = insert(row).values(
        id=uuid.uuid7(),
        user_id=await require_user(session),
        key=meeting.key,
        title=meeting.title,
        starts_at=meeting.starts_at,
        ends_at=meeting.ends_at,
        servers=list(servers),
        state="looking",
        next_look_at=first,
        # Long after it, as in the try of a routine, there is no use in saying that none came
        told_at=now if next_look(meeting.ends_at, now) is None else None,
    )
    added = await session.execute(new.on_conflict_do_nothing(index_elements=[row.user_id, row.key]).returning(row.id))
    if (search_id := added.scalar_one_or_none()) is not None:
        await defer_at(session, first, start_look, search_id=str(search_id))
    elif servers:
        there = await find_search(session, (row.key == meeting.key) & (row.state == "looking"), lock=True)
        if there is not None and (more := [each for each in servers if each not in there.servers]):
            await _write(session, there, servers=[*there.servers, *more])
    query = select(row).where(row.key == meeting.key).execution_options(populate_existing=True)
    return (await session.execute(query)).scalar_one()


@job(name="meetings.look")
async def start_look(session: AsyncSession, search_id: str) -> None:
    """Queue its run. Does nothing for one that ended, or isn't due yet."""
    from jess.commands.after_meetings.look_run import look_for_notes  # noqa: PLC0415 - it uses this
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the commands

    search, now = await find_search(session, NotesSearch.id == UUID(search_id), lock=True), clock.now()
    if search is None or search.next_look_at is None or search.next_look_at > now:
        return
    status = (await session.execute(select(Run.status).where(Run.id == search.run_id))).scalar_one_or_none()
    if status == "stopped":
        # You stopped it: the next look is another
        await settle(session, search, (), {}, now)
        return
    if status not in {None, "running"} and next_look(search.ends_at, now) is None:
        # The last look failed
        await _end(session, search, "none")
        return
    if status != "running":
        # The reader (tech §1.3): no tools, and someone else's words from the start
        run_id = await queue_run(session, look_for_notes, NewRun(RunKind.MODEL, "background", tainted=True))
        await session.execute(update(NotesSearch).where(NotesSearch.id == search.id).values(run_id=run_id))
    await defer_at(session, now + _LOOK_AGAIN, start_look, search_id=search_id)


async def find_search(session: AsyncSession, which, *, lock: bool = False) -> NotesSearch | None:  # noqa: ANN001 - a condition of a query
    query = select(NotesSearch).where(which).execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def found_in(session: AsyncSession, search_id: UUID) -> list[FoundNotesRow]:
    query = select(FoundNotesRow).where(FoundNotesRow.search_id == search_id).order_by(FoundNotesRow.id)
    return list((await session.execute(query)).scalars())


async def waits_in(session: AsyncSession, search_id: UUID, now: datetime) -> dict[UUID, datetime]:
    """The services that asked to wait and may not be asked yet, each with when it may."""
    query = select(NotesWait.server_id, NotesWait.until).where(NotesWait.search_id == search_id, NotesWait.until > now)
    return {row.server_id: row.until for row in await session.execute(query)}


async def settle(
    session: AsyncSession, search: NotesSearch, places: Collection[UUID], looked: dict[UUID, Looked], now: datetime
) -> None:
    """After a look. `places`: all that may have the notes; `looked`: what those asked this time answered."""
    for place, each in looked.items():
        if each.notes is not None:
            await _add(session, search, each.notes)
        elif each.wait_minutes:
            await _hold_off(session, search, place, now + timedelta(minutes=each.wait_minutes))
    there = await found_in(session, search.id)
    following = _following(search, now, (await waits_in(session, search.id, now)).values())
    if there:
        since = search.first_found_at or now
        missing = set(places) - {each.connection_id for each in there}
        if missing and now < (until := since + _FOR_THE_OTHERS) and following is not None:
            await _wait(session, search, min(until, following), first_found_at=since)
            return
        source_id = await keep(session, search, there)
        await _end(session, search, "found", source_id=source_id)
    elif following is None:
        await _end(session, search, "none")
    else:
        await _wait(session, search, following)


def _following(search: NotesSearch, now: datetime, waits: Collection[datetime]) -> datetime | None:
    """The look after this one, no sooner than a service asked, and at the end of the day at the latest."""
    if (following := next_look(search.ends_at, now)) is None:
        return None
    return min(max((following, *waits)), search.ends_at + LOOKS[-1])


async def _wait(session: AsyncSession, search: NotesSearch, until: datetime, **more: object) -> None:
    await _write(session, search, next_look_at=until, run_id=None, **more)
    await defer_at(session, until, start_look, search_id=str(search.id))


async def _hold_off(session: AsyncSession, search: NotesSearch, server_id: UUID, until: datetime) -> None:
    ids = {"id": uuid.uuid7(), "user_id": search.user_id, "search_id": search.id}
    new = insert(NotesWait).values(**ids, server_id=server_id, until=until)
    there = [NotesWait.search_id, NotesWait.server_id]
    await session.execute(new.on_conflict_do_update(index_elements=there, set_={"until": until}))


async def _add(session: AsyncSession, search: NotesSearch, notes: Notes) -> None:
    ids = {"id": uuid.uuid7(), "user_id": search.user_id, "search_id": search.id}
    where = {"connection_id": notes.connection_id, "external_id": notes.external_id, "space_id": notes.space_id}
    said = {"name": notes.name, "link": notes.link, "characters": len(notes.text)}
    new = insert(FoundNotesRow).values(**ids, **where, **said, text=notes.text if notes.copied else None)
    await session.execute(new.on_conflict_do_nothing())


async def _end(session: AsyncSession, search: NotesSearch, state: str, **more: object) -> None:
    """Nothing that a place gave is kept once the search is over: a source has what is gone through."""
    for each in (FoundNotesRow, NotesWait):
        await session.execute(delete(each).where(each.search_id == search.id))
    await _write(session, search, state=state, next_look_at=None, run_id=None, **more)


async def _write(session: AsyncSession, search: NotesSearch, **values: object) -> None:
    await session.execute(update(NotesSearch).where(NotesSearch.id == search.id).values(**values))


async def give_up(session: AsyncSession, search: NotesSearch) -> None:
    """The meeting is gone from your calendars: there is nothing to tell of it."""
    await _end(session, search, "none", told_at=clock.now())
