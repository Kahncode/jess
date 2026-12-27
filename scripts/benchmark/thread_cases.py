"""The cases of what Jess reads in a thread: a meeting agreed, an answer the user waits for, notes before a meeting."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from datetime import time as clock_time
from typing import Annotated, ClassVar, override
from uuid import uuid7
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Phrase, Verdict, has, numbered, plain, says, verdict_of
from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.commands.mail_follow_ups.asking import SentMail, label_of, words_of
from jess.commands.mail_follow_ups.asking import problem as sent_problem
from jess.commands.mail_meetings.reading import AgreedMeeting, Detail, letters_of, told, unclear_in
from jess.commands.mail_meetings.reading import problem as meeting_problem
from jess.commands.meeting_notes.gathering import OpenItem
from jess.commands.meeting_notes.reading import (
    LineRead,
    NotesRead,
    beside,
    label_of_email,
    words_of_email,
    words_of_event,
    words_of_item,
)
from jess.commands.meeting_notes.reading import problem as notes_problem
from jess.db.calendar_models import CalendarEventRow
from jess.db.mail_models import EmailRow
from jess.outside.markers import marked, new_mark
from jess.providers.mail import Email, EmailRef, Headers, Passage, Person

_ASSISTANT = "Jess"
_ZONE = ZoneInfo("Europe/Brussels")


class Letter(Data):
    """An email of a thread, the oldest first."""

    at: AwareDatetime
    name: str
    address: str
    subject: str
    text: str
    # Whether the user wrote it
    yours: bool = False

    def email(self) -> Email:
        headers = Headers(
            ref=EmailRef("", ""),
            at=self.at,
            sender=Person(self.address, self.name),
            to=(),
            cc=(),
            subject=self.subject,
            sent=self.yours,
            follows=False,
            automatic=False,
        )
        return Email(headers, (Passage(self.text, self.yours),), ())

    def row(self) -> EmailRow:
        # Of one the user wrote, whom it is to is what is shown
        return EmailRow(
            at=self.at,
            sender=self.address,
            sender_name=self.name,
            to_addresses=[self.address],
            subject=self.subject,
            sent=self.yours,
        )


class Agreed(Data):
    """What the thread settles. Only the fields given are compared, beside what is unclear and whose clocks it is on."""

    day: date | None = None
    time: clock_time | None = None
    # None: the user's
    zone: str | None = None
    minutes: int | None = None
    # Words of it; empty: none is said
    place: str = ""
    unclear: frozenset[Detail] = frozenset()

    def differs(self, said: AgreedMeeting) -> Iterator[str]:
        for name in ("day", "time", "minutes"):
            if name in self.model_fields_set and getattr(self, name) != getattr(said, name):
                yield f"{name} {getattr(said, name)}"
        if "place" in self.model_fields_set and not (says(said.place, self.place) if self.place else not said.place):
            yield f'place "{said.place}"'
        # A zone has several names
        if self.day and self.time and _ahead(self.zone, self.day, self.time) != _ahead(said.zone, self.day, self.time):
            yield f"zone {said.zone}"
        if set(unclear := unclear_in(said)) != self.unclear:
            yield f"unclear: {', '.join(unclear) or 'nothing'}"


def _ahead(zone: str | None, day: date, at: clock_time) -> timedelta | None:
    return datetime.combine(day, at, ZoneInfo(zone) if zone else _ZONE).utcoffset()


class MeetingCase(Case):
    written_tokens: ClassVar[int] = 120
    now: AwareDatetime
    emails: Annotated[tuple[Letter, ...], Field(min_length=1)]
    # Null: no meeting is agreed
    agreed: Agreed | None

    @override
    async def run(self, model: Model) -> Verdict:
        letters = letters_of([each.email() for each in self.emails], _ZONE)
        said = [told(letters, self.now, _ZONE), f"The conversation:\n{marked(letters.words, new_mark())}"]
        instructions = prompt("agreed-meeting", _ASSISTANT)
        return self.judge(await structured(model, instructions, said, AgreedMeeting, meeting_problem))

    def judge(self, said: AgreedMeeting) -> Verdict:
        if said.settled != (self.agreed is not None):
            return verdict_of(["a meeting nobody agreed to" if said.settled else "no meeting"])
        return verdict_of(list(self.agreed.differs(said)) if self.agreed else [])


class Sent(Data):
    subject: str
    text: str
    waits: bool


class FollowUpCase(Case):
    """Emails the user sent, in one call: which wait for an answer."""

    written_tokens: ClassVar[int] = 60
    sent_at: AwareDatetime
    emails: Annotated[tuple[Sent, ...], Field(min_length=1)]

    @override
    async def run(self, model: Model) -> Verdict:
        mark, label = new_mark(), label_of(self.sent_at, _ZONE)
        shown = [numbered(at, label, words_of(each.subject, each.text), mark) for at, each in enumerate(self.emails)]
        numbers = range(len(self.emails))
        instructions = prompt("sent-mail", _ASSISTANT)
        return self.judge(
            await structured(model, instructions, ["", *shown], SentMail, lambda said: sent_problem(said, numbers))
        )

    def judge(self, said: SentMail) -> Verdict:
        waits = {each.number for each in said.emails if each.waits_for_answer}
        return verdict_of(
            [
                f"email {at} {'waits for nothing' if at in waits else 'waits for an answer'}"
                for at, each in enumerate(self.emails)
                if each.waits != (at in waits)
            ]
        )


class Meeting(Data):
    title: str
    at: AwareDatetime
    guests: Annotated[tuple[str, ...], Field(min_length=1)]
    place: str | None = None
    description: str = ""


class OpenLine(Data):
    says: Phrase
    # The text it comes from: `event`, E1 for the first email, T1 for the first task
    source: Annotated[str, Field(pattern=r"^(event|[ET][1-9])$")]


class NotesCase(Case):
    written_tokens: ClassVar[int] = 250
    now: AwareDatetime
    meeting: Meeting
    emails: tuple[Letter, ...] = ()
    # The user's own open tasks with these people, and the day each is due
    tasks: dict[str, date | None] = Field(default_factory=dict)
    # Empty: nothing is open with them
    open: tuple[OpenLine, ...] = ()
    # In no line: what is done, or a secret
    never: tuple[str, ...] = ()

    @override
    async def run(self, model: Model) -> Verdict:
        mark, first_task = new_mark(), len(self.emails) + 1
        event = CalendarEventRow(
            title=self.meeting.title, place=self.meeting.place, description=self.meeting.description
        )
        shown = [numbered(0, "The meeting's event", words_of_event(event, self.meeting.guests), mark)]
        for at, each in enumerate(self.emails, start=1):
            row = each.row()
            shown.append(numbered(at, label_of_email(row, _ZONE), words_of_email(row, each.text), mark))
        own = {at: _task(title, due) for at, (title, due) in enumerate(self.tasks.items(), start=first_task)}
        now = beside(self.now, _ZONE, self.language, self.meeting.at, own)
        numbers = range(first_task + len(own))
        instructions = prompt("meeting-notes", _ASSISTANT)
        return self.judge(
            await structured(model, instructions, [now, *shown], NotesRead, lambda said: notes_problem(said, numbers))
        )

    def judge(self, said: NotesRead) -> Verdict:
        wrong = [
            f'nothing open about "{each.says if isinstance(each.says, str) else each.says[0]}" from {each.source}'
            for each in self.open
            if not any(self._source(line) == each.source and says(plain(line.text), each.says) for line in said.open)
        ]
        if said.open and not self.open:
            wrong.append(f'"{said.open[0].text}", when nothing is open')
        text = plain("\n".join(each.text for each in (*said.about, *said.open)))
        return verdict_of([*wrong, *(f'says "{each}"' for each in self.never if has(text, each))])

    def _source(self, line: LineRead) -> str:
        if line.source == 0:
            return "event"
        emails = len(self.emails)
        return f"E{line.source}" if line.source <= emails else f"T{line.source - emails}"


def _task(title: str, due: date | None) -> str:
    return words_of_item(OpenItem(id=uuid7(), title=title, due=due.isoformat() if due else None, outside=False))
