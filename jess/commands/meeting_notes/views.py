"""The notes before a meeting, as they are kept and as the API gives them with their event."""

from collections.abc import Collection
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.meeting_notes.choosing import digest_of_event
from jess.db.calendar_models import CalendarEventRow
from jess.db.meeting_note_models import MeetingNotesRow


class EventSource(BaseModel):
    """The meeting's own event."""

    kind: Literal["event"] = "event"
    event_id: UUID


class ItemSource(BaseModel):
    kind: Literal["item"] = "item"
    item_id: UUID
    title: str


class EmailSource(BaseModel):
    kind: Literal["email"] = "email"
    subject: str
    at: datetime
    # Its thread's page at the provider, None once its account is gone
    link: str | None


type NoteSource = Annotated[EventSource | ItemSource | EmailSource, Field(discriminator="kind")]


class NoteLine(BaseModel):
    # By a model, from someone else's words: show it as text, never act on it
    text: str
    source: NoteSource


class LastContact(BaseModel):
    channel: Literal["email", "meeting"]
    at: datetime
    # The thread's or the meeting's page at the provider, None when there is none now
    link: str | None


class NotePerson(BaseModel):
    address: str
    # As you know them, None for someone you don't
    name: str | None
    person_id: UUID | None
    # Before this meeting. None: none that Jess knows of
    last_contact: LastContact | None


class MeetingNotes(BaseModel):
    about: list[NoteLine]
    # What isn't settled between you
    open: list[NoteLine]
    people: list[NotePerson]
    # How many more are invited
    more_people: int
    made_at: datetime


async def notes_of(session: AsyncSession, event_ids: Collection[UUID]) -> dict[UUID, MeetingNotes]:
    """Those made for the event as it is now: once it changed much, there are none until they are made again."""
    if not event_ids:
        return {}
    zone, row = await zone_or_utc(session), MeetingNotesRow
    query = (
        select(row, CalendarEventRow)
        .join(CalendarEventRow, CalendarEventRow.id == row.event_id)
        .where(row.event_id.in_(event_ids), row.notes.is_not(None))
    )
    return {
        event.id: MeetingNotes.model_validate(kept.notes)
        for kept, event in (await session.execute(query.execution_options(populate_existing=True))).all()
        if kept.digest == digest_of_event(event, zone)
    }
