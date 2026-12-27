"""
The run that makes the notes (tech §1.3, §4.2): the reader, tainted, with no tools and no grant, one call a meeting.

What it reads is checked for orders to Jess first, and what is held back is left out. What an email said is kept nowhere
but in the lines it gave. The run may use no command: whatever it read, all it leaves is its notes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic_ai.models import Model
from sqlalchemy import text, update

from jess.assistant import assistant_name
from jess.commands.calendars.days import zone_or_utc
from jess.commands.calendars.saving import your_addresses
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.injection.checked import Verdict
from jess.commands.layer import CommandError
from jess.commands.mail.opening import open_mail
from jess.commands.meeting_notes.choosing import claimed, give_back, others_at
from jess.commands.meeting_notes.gathering import Known, RecentEmail, gather
from jess.commands.meeting_notes.reading import (
    NotesRead,
    beside,
    label_of_email,
    lines,
    problem,
    words_of_email,
    words_of_event,
    words_of_item,
)
from jess.commands.meeting_notes.views import EmailSource, EventSource, ItemSource, MeetingNotes, NoteSource
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.db.calendar_models import CalendarEventRow
from jess.db.meeting_note_models import MeetingNotesRow
from jess.db.user import require_user
from jess.providers.problems import ProviderError
from jess.settings import get_settings

NAME = "calendar.notes"


@dataclass(frozen=True)
class _Reader:
    model: Model
    instructions: str
    zone: ZoneInfo
    language: str | None
    yours: frozenset[str]


@agent_job(name="calendar.notes_run")
async def make_notes(held: HeldRun) -> Outcome:
    from jess.ai.failures import (  # noqa: PLC0415 - `jess.ai` uses the commands
        InvalidOutputError,
        ModelCallError,
        RequestRefusedError,
    )

    # What it costs, the checks for orders included, is the routine's, as is its limit
    held.routine = NAME
    async with held.record.transaction() as session:
        meetings = await claimed(session, held.id)
    made, failed = 0, 0
    for at, event in enumerate(meetings):
        try:
            made += await _make(held, await _reader(held), event)
        except InvalidOutputError, RequestRefusedError, ProviderError:
            # Of this meeting's alone: the others go on
            failed += 1
        except (ModelCallError, CommandError) as error:
            async with held.work().transaction() as session:
                await give_back(session, held.id, [each.id for each in meetings[at:]])
            return Outcome(result=RunResult.FAILED, output=f"{_said(made)}. {error}. The rest waits")
    waits = len(meetings) - made
    if failed or waits:
        return Outcome(result=RunResult.FAILED, output=f"{_said(made)}. {waits} couldn't be made now")
    return Outcome(result=RunResult.PROGRESS if made else RunResult.SILENT, output=_said(made))


def _said(made: int) -> str:
    return f"Made the notes of {made} {'meeting' if made == 1 else 'meetings'}"


async def _reader(held: HeldRun) -> _Reader:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    async with held.record.transaction() as session:
        name = await assistant_name(session, get_settings().data.root)
        zone, language = await zone_or_utc(session), (await read_settings(session)).locale
        yours, user_id = await your_addresses(session), await require_user(session)
    purpose = Purpose(Role.CLASSIFIER, routine=NAME, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    return _Reader(model, prompt("meeting-notes", name), zone, language, yours)


async def _make(held: HeldRun, reader: _Reader, event: CalendarEventRow) -> bool:
    """Whether they were made: not when a text couldn't be checked for orders, which waits for the next time."""
    now = clock.now()
    async with held.record.transaction() as session:
        known = await gather(session, event, reader.yours, now)
    texts = await _texts(held, known.emails)
    if (read := await _read(held, reader, event, known, texts)) is None:
        return False
    said, sources = read
    notes = MeetingNotes(
        about=lines(said.about, sources),
        open=lines(said.open, sources),
        people=list(known.people),
        more_people=known.more_people,
        made_at=now,
    )
    row = MeetingNotesRow
    async with held.work().transaction() as session:
        kept = update(row).where(row.event_id == event.id, row.run_id == held.id)
        await session.execute(kept.values(notes=notes.model_dump(mode="json"), made_at=now))
        # An open Week shows them
        await session.execute(text("SELECT jess_calendar_changed()"))
    return True


async def _texts(held: HeldRun, emails: Sequence[RecentEmail]) -> list[tuple[RecentEmail, str]]:
    """What each email says, but those deleted, or moved to Spam or the trash. A `ProviderError`."""
    found, boxes = [], {}
    for each in emails:
        if (connection_id := each.row.connection_id) not in boxes:
            async with held.record.transaction() as session:
                boxes[connection_id] = await open_mail(session, held.client, connection_id)
        if (email := await boxes[connection_id].read_email(each.row.external_id)) is not None:
            found.append((each, "\n".join(part.text for part in email.text)))
    return found


async def _read(
    held: HeldRun, reader: _Reader, event: CalendarEventRow, known: Known, texts: Sequence[tuple[RecentEmail, str]]
) -> tuple[NotesRead, dict[int, NoteSource]] | None:
    from jess.outside.reader import Material, read_several  # noqa: PLC0415 - as in `_reader`

    await _note_sources(held, event.id, {each.id for each in known.items})
    others = others_at(event, reader.yours)
    found: list[tuple[Material, NoteSource]] = [
        (
            Material(
                FoundIn(place="event", id=event.id, name=event.title, who=event.author, at=event.starts_at),
                "The meeting's event",
                words_of_event(event, others),
            ),
            EventSource(event_id=event.id),
        )
    ]
    for each, words in texts:
        where = FoundIn(place="email", id=each.row.id, name=each.row.subject, who=each.row.sender)
        source = EmailSource(subject=each.row.subject, at=each.row.at, link=each.link)
        found.append((Material(where, label_of_email(each.row, reader.zone), words_of_email(each.row, words)), source))
    for each in known.items:
        if each.outside:
            where = FoundIn(place="item", id=each.id, name=each.title)
            found.append(
                (Material(where, "An open task", words_of_item(each)), ItemSource(item_id=each.id, title=each.title))
            )
    sources = dict(enumerate(source for _, source in found))
    own = {len(found) + at: each for at, each in enumerate(each for each in known.items if not each.outside)}
    sources |= {number: ItemSource(item_id=each.id, title=each.title) for number, each in own.items()}
    told = _beside(reader, event, clock.now(), {number: words_of_item(each) for number, each in own.items()})
    answer, verdicts = await read_several(
        held,
        reader.model,
        reader.instructions,
        [material for material, _ in found],
        NotesRead,
        beside=told,
        problem=lambda said, numbers: problem(said, [*numbers, *own]),
    )
    return None if Verdict.UNCHECKED in verdicts else (answer or NotesRead(), sources)


def _beside(reader: _Reader, event: CalendarEventRow, now: datetime, own: dict[int, str]) -> str:
    assert event.starts_at is not None  # noqa: S101 - only meetings at a time are chosen
    return beside(now, reader.zone, reader.language, event.starts_at, own)


async def _note_sources(held: HeldRun, event_id: UUID, item_ids: set[UUID]) -> None:
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        await record_sources(session, held.id, Loaded(items=item_ids, events={event_id}, untrusted=True))
