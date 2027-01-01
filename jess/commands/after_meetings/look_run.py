"""
One look for a meeting's notes (tech §1.3): the reader, tainted, with no tools and no grant of its own.

It asks each place that gave none yet, but for a service that asked to wait longer. One that fails has none for now: the
next look asks it again.
"""

from uuid import UUID

from jess.commands.after_meetings.attached import drives_with_notes, look_attached
from jess.commands.after_meetings.found import Looked
from jess.commands.after_meetings.in_service import look_in_service
from jess.commands.after_meetings.meetings import Meeting, read_meeting
from jess.commands.after_meetings.searching import find_search, found_in, give_up, settle, waits_in
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.db.fencing import RunStoppedError
from jess.db.notes_search_models import NotesSearch
from jess.db.pause import JessIsUpdatingError
from shared.core.logging import get_logger


@agent_job(name="meetings.look_run")
async def look_for_notes(held: HeldRun) -> Outcome:
    async with held.work().transaction() as session:
        if (search := await find_search(session, _mine(held), lock=True)) is None:
            return Outcome(result=RunResult.SILENT, output="Another run looks for them")
        if (meeting := await read_meeting(session, search.key)) is None:
            await give_up(session, search)
            return Outcome(result=RunResult.SILENT, output="The meeting isn't in the calendar any more")
        passed_over = {each.connection_id for each in await found_in(session, search.id)}
        passed_over |= (await waits_in(session, search.id, clock.now())).keys()
        drives = await drives_with_notes(session)
    events = {connection_id: event for connection_id, event in meeting.copies if connection_id in drives}
    places = [*events, *search.servers]
    looked = {each: await _look(held, each, meeting) for each in places if each not in passed_over}
    async with held.work().transaction() as session:
        if (search := await find_search(session, _mine(held), lock=True)) is None:
            raise RunStoppedError
        await settle(session, search, places, looked, clock.now())
    found = any(each.notes is not None for each in looked.values())
    return Outcome(result=RunResult.SILENT, output="Found notes of a meeting" if found else "No notes yet")


def _mine(held: HeldRun):  # noqa: ANN202 - a condition of a query
    return (NotesSearch.run_id == held.id) & (NotesSearch.state == "looking")


async def _look(held: HeldRun, place: UUID, meeting: Meeting) -> Looked:
    event = next((event for connection_id, event in meeting.copies if connection_id == place), None)
    try:
        if event is None:
            return await look_in_service(held, place, meeting)
        return await look_attached(held, place, event, meeting)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops one place, the others may have them
        get_logger().warning("A place could not be searched for notes", run=str(held.id), error=type(error).__name__)
        return Looked()
