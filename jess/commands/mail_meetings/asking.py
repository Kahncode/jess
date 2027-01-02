"""
What the emails leave unclear of a meeting is asked, one thing on each card (features §14): never guessed.

Your answer stays on the card, and the account's next run, started at once, goes on from there.
"""

import re
from datetime import date, datetime, time, timedelta
from typing import Any, override
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import FillInAnswer, FillInField, FillInPayload, Template
from jess.commands.decisions.views import Answered, DecisionView, InvalidAnswerError, get_decision
from jess.commands.layer import Command, Executed
from jess.commands.mail_meetings.reading import Detail
from jess.commands.own_events.saying import day_name, named, plain
from jess.commands.secrets.client import SecretsClient
from jess.commands.series.rules import comes_at
from jess.db.mail_meeting_models import MailMeeting
from jess.db.models import Decision
from jess.jobs import defer, job

KIND = "mail.meeting"
_LINE = "The emails agree to meet, but aren't clear on this. Once I know, I prepare the event and its invitation."
# As people write it: with a colon, a dot or an h, or in halves of the day
_TIME = re.compile(r"(\d{1,2})(?:[:.h](\d{2})?)?\s*(am|pm)?", re.IGNORECASE)
_LONGEST_MINUTES = 1440
_OPEN_FOR = timedelta(days=7)
_NOON = 12


def read_time(said: str) -> time | None:
    if (found := _TIME.fullmatch(said.strip())) is None:
        return None
    hour, minute, half = int(found[1]), int(found[2] or 0), (found[3] or "").lower()
    if half:
        if not 1 <= hour <= _NOON:
            return None
        hour = hour % _NOON + (_NOON if half == "pm" else 0)
    try:
        return time(hour, minute)
    except ValueError:
        return None


def _asks(meeting: MailMeeting, detail: Detail) -> tuple[str, FillInField]:
    """A day and a time are asked on the clocks the emails name, and say so: the other of the two is on them already."""
    title = named(meeting.title)
    match detail:
        case "day":
            label = f"Day, in the time zone {meeting.zone}" if meeting.zone else "Day"
            return f"What day is {title}?", FillInField(label=label, kind="date")
        case "time":
            on = f" on {day_name(meeting.day)}" if meeting.day else ""
            label = f"Time, in the time zone {meeting.zone}" if meeting.zone else "Time, on your clock"
            return f"What time is {title}{on}?", FillInField(label=label, kind="text")
        case "length":
            return f"How long is {title}?", FillInField(label="Length", kind="number", unit="minutes")
        case "place":
            return f"Where is {title}?", FillInField(label="Place", kind="text")


def question(meeting: MailMeeting, detail: Detail, now: datetime, zone: ZoneInfo) -> RaiseDecision:
    """To be decided by the start of its day, once that is known. `zone`: of the clocks its day is on."""
    title, field = _asks(meeting, detail)
    return RaiseDecision(
        kind=KIND,
        matter_key=f"{KIND}:{meeting.id}",
        # Asked again once an email leaves it unclear anew
        material=f"{detail}:{meeting.seen_at.isoformat()}",
        payload=FillInPayload(title=title, line=_LINE, field=field),
        decide_by=max(now, comes_at(meeting.day, None, zone)) if meeting.day else None,
        expires_at=now + _OPEN_FOR,
        about={"meeting_id": str(meeting.id), "detail": detail},
    )


def fill_in(meeting: MailMeeting, card: Decision) -> None:
    """What you said of it, in its row. Undone before a run read it, your answer is as if it never was."""
    detail, value = (card.about or {})["detail"], (card.answer or {})["value"]
    for name, said in read_answer(detail, value).items():
        setattr(meeting, name, said)
    meeting.unclear = [each for each in meeting.unclear if each != detail]
    meeting.state = "settled"


def read_answer(detail: Detail, value: str) -> dict[str, Any]:
    """In the columns of a meeting. Raises `InvalidAnswerError`."""
    match detail:
        case "day":
            return {"day": date.fromisoformat(value)}
        case "time":
            if (at := read_time(value)) is None:
                words = "Give a time, such as 16:00"
                raise InvalidAnswerError(words)
            return {"at_time": at}
        case "length":
            minutes = int(float(value))
            if not 5 <= minutes <= _LONGEST_MINUTES:  # noqa: PLR2004 - as short as a meeting gets
                words = "Give a number of minutes, from 5 to a day"
                raise InvalidAnswerError(words)
            return {"minutes": minutes}
        case "place":
            return {"place": plain(value)[:200]}


class MeetingDetail(DecisionKind):
    """The answer is the card's own: the account's next run reads it there, so an undo takes it back."""

    name = KIND
    own_times = ("expires_at",)
    template = Template.FILL_IN
    undated = "Nobody said yet when the meeting is"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        return None

    @override
    async def carry_out(
        self, session: AsyncSession, client: SecretsClient, card: DecisionView, answer: AnyAnswer
    ) -> Executed[Answered] | None:
        """Refuses what can't be read, and has the run start once the answer is kept."""
        assert isinstance(answer, FillInAnswer)  # noqa: S101 - its template's
        about = (await get_decision(session, card.id)).about or {}
        read_answer(about["detail"], answer.value)
        of = select(MailMeeting.connection_id).where(MailMeeting.id == UUID(about["meeting_id"]))
        if (connection_id := (await session.execute(of)).scalar_one_or_none()) is not None:
            await defer(session, go_on, connection_id=str(connection_id))
        return None


register_kind(MeetingDetail())


@job(name="mail.meeting_go_on")
async def go_on(session: AsyncSession, connection_id: str) -> None:
    """With what you said. While the account's mail is being sorted, the routine takes it up after."""
    from jess.commands.mail_sorting.routine import start_sorting  # noqa: PLC0415 - which looks at the meetings

    await start_sorting(session, UUID(connection_id))
