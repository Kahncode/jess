"""
The threads that may settle a meeting, looked at in the run that sorts the mail (features §14, tech §1.3).

Each is read once more, whole, by one typed call with no tools. Code then works out the moment, looks for an event that
is there already, and asks: what is unclear first, then one card with the event and its invitation.
"""

from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic_ai.models import Model
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.calendars.days import zone_or_utc
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.views import database_now
from jess.commands.effects.actions import EffectFailedError, Recipient
from jess.commands.effects.doing import act
from jess.commands.effects.requesting import DeclinedError, RequestEffect
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mail_meetings.asking import fill_in, question
from jess.commands.mail_meetings.closing import CloseMeetingCard
from jess.commands.mail_meetings.matching import event_for, event_on
from jess.commands.mail_meetings.reading import DETAILS, AgreedMeeting, letters_of, problem, told
from jess.commands.mail_meetings.settling import AN_HOUR, When, clocks_of, moment_of, others_in, usual_minutes
from jess.commands.mail_meetings.waiting import is_calendar_known, last_seen, to_look_at
from jess.commands.own_events.finding import Found, find_main_calendar
from jess.commands.own_events.inviting import MOST_INVITED, CreateEventWithGuests
from jess.commands.own_events.recording import RecordToldChange
from jess.commands.people.from_mail import own_addresses
from jess.commands.runs.leases import HeldRun
from jess.db.mail_meeting_models import MailMeeting
from jess.db.models import Decision
from jess.providers.mail import Email, MailProvider, Person, Thread
from jess.settings import get_settings
from shared.calendar_contract import EventTime

_COMMANDS = frozenset(
    {RaiseDecision.command, RequestEffect.command, RecordToldChange.command, CloseMeetingCard.command}
)


async def look_at_meetings(held: HeldRun, connection_id: UUID, mail: MailProvider, model: Model) -> None:
    """Raises what stops a model or the mailbox: those not looked at wait for the next run."""
    async with held.record.transaction() as session:
        meetings = await to_look_at(session, connection_id)
    for each in meetings:
        if each.state in {"settled", "asking"} or await _read(held, mail, model, each):
            await _settle(held, each.id)


async def _read(held: HeldRun, mail: MailProvider, model: Model, meeting: MailMeeting) -> bool:
    """Whether its thread settles a meeting with someone else: what it says is then kept."""
    from jess.ai.failures import InvalidOutputError, RequestRefusedError  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.outside.reader import HeldBackError  # noqa: PLC0415 - as above

    thread = await mail.read_thread(meeting.thread_id)
    if thread is None or not thread.emails:
        await _drop(held, meeting.id, "left", "The emails are gone")
        return False
    last = thread.emails[-1]
    async with held.record.transaction() as session:
        people = others_in(last.headers, await own_addresses(session, [each.headers for each in thread.emails]))
        seen_at = await last_seen(session, meeting, last.headers.at)
    if not 0 < len(people) <= MOST_INVITED:
        await _drop(held, meeting.id, "left", "The emails are with nobody to invite now", seen_at)
        return False
    try:
        said = await _ask_model(held, model, meeting, thread, last)
    except HeldBackError, InvalidOutputError, RequestRefusedError:
        await _drop(held, meeting.id, "unread", "The emails can't be read any more", seen_at)
        return False
    if not said.settled:
        # Your next answer may settle it
        await _drop(held, meeting.id, "proposed", "The emails settle no meeting now", seen_at)
        return False
    await _keep_said(held, meeting.id, said, people, seen_at)
    return True


async def _ask_model(held: HeldRun, model: Model, meeting: MailMeeting, thread: Thread, last: Email) -> AgreedMeeting:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.outside.reader import Material, read_outside  # noqa: PLC0415 - as above

    async with held.record.transaction() as session:
        now, zone = await database_now(session), await zone_or_utc(session)
        name = await assistant_name(session, get_settings().data.root)
    letters, sender = letters_of(thread.emails, zone), last.headers.sender
    found_in = FoundIn(place="email", id=meeting.id, name=last.headers.subject, who=sender.address if sender else None)
    material = Material(found_in, "The conversation", letters.words)
    beside, instructions = told(letters, now, zone), prompt("agreed-meeting", name)
    return await read_outside(held, model, instructions, material, AgreedMeeting, beside=beside, problem=problem)


async def _keep_said(
    held: HeldRun, meeting_id: UUID, said: AgreedMeeting, people: list[Person], seen_at: datetime
) -> None:
    unclear = {*said.unclear, *(("day",) if said.day is None else ()), *(("time",) if said.time is None else ())}
    await _keep(
        held,
        meeting_id,
        state="settled",
        seen_at=seen_at,
        title=said.title,
        place="" if "place" in unclear else said.place,
        day=None if "day" in unclear else said.day,
        at_time=None if "time" in unclear else said.time,
        zone=said.zone,
        minutes=None if "length" in unclear else said.minutes,
        # In the order they are asked
        unclear=[each for each in DETAILS if each in unclear],
        people=[each.address for each in people],
        names=[each.name for each in people],
        starts_at=None,
        ends_at=None,
    )


async def _keep(held: HeldRun, meeting_id: UUID, **values: object) -> None:
    async with held.work().transaction() as session:
        await session.execute(update(MailMeeting).where(MailMeeting.id == meeting_id).values(**values))


async def _drop(held: HeldRun, meeting_id: UUID, state: str, why: str, seen_at: datetime | None = None) -> None:
    """The emails, read again, settle nothing to ask about: what was asked from them before is closed."""
    async with held.work(_COMMANDS).transaction() as session:
        meeting = await session.get_one(MailMeeting, meeting_id, populate_existing=True)
        meeting.seen_at = seen_at or meeting.seen_at
        await _end(session, meeting, state, why)


async def _settle(held: HeldRun, meeting_id: UUID) -> None:
    async with held.work(_COMMANDS).transaction() as session:
        meeting = await session.get_one(MailMeeting, meeting_id, populate_existing=True)
        if meeting.state == "asking":
            fill_in(meeting, await session.get_one(Decision, meeting.decision_id))
        if not await is_calendar_known(session, meeting_id):
            return  # it stays `settled`: the next run after the calendars were read takes it up
        now, zone = await database_now(session), await zone_or_utc(session)
        when = await _when(session, meeting, zone, now)
        if await _is_there(session, meeting, when, zone):
            await _end(session, meeting, "there", "The meeting is in your calendar already")
            return
        if _is_over(meeting, when, zone, now):
            await _end(session, meeting, "left", "The meeting is over")
            return
        if when is None or meeting.unclear:
            await _question(session, meeting, now)
            return
        meeting.starts_at, meeting.ends_at = when.starts_at, when.ends_at
        try:
            found = await find_main_calendar(session, meeting.connection_id)
        except CommandError:
            await _end(session, meeting, "left", "There is no calendar of yours to put the meeting in")
            return
    await _ask(held, meeting, when, found)


async def _when(session: AsyncSession, meeting: MailMeeting, yours: ZoneInfo, now: datetime) -> When | None:
    """None while its day or its time isn't clear."""
    if meeting.day is None or meeting.at_time is None:
        return None
    starts_at = moment_of(meeting.day, meeting.at_time, clocks_of(meeting, yours))
    if starts_at is None:
        meeting.at_time, meeting.unclear = None, ["time", *meeting.unclear]
        return None
    minutes, meeting.length_from = meeting.minutes, "said"
    if minutes is None:
        minutes = await usual_minutes(session, meeting.people, now)
        meeting.length_from = "default" if minutes is None else "usual"
    minutes = minutes or AN_HOUR
    return When(starts_at, starts_at + timedelta(minutes=minutes))


async def _is_there(session: AsyncSession, meeting: MailMeeting, when: When | None, zone: ZoneInfo) -> bool:
    if when is not None:
        found = await event_for(session, meeting.people, starts_at=when.starts_at, ends_at=when.ends_at)
        return found is not None
    return (
        meeting.day is not None
        and await event_on(session, meeting.people, meeting.day, clocks_of(meeting, zone)) is not None
    )


def _is_over(meeting: MailMeeting, when: When | None, zone: ZoneInfo, now: datetime) -> bool:
    if when is not None:
        return when.starts_at <= now
    return meeting.day is not None and meeting.day < now.astimezone(clocks_of(meeting, zone)).date()


async def _question(session: AsyncSession, meeting: MailMeeting, now: datetime) -> None:
    raised = await execute(session, question(meeting, DETAILS[meeting.unclear[0]], now), actor=Actor.JESS)
    before, asked = meeting.decision_id, raised.value.id if raised.value else None
    if before is not None and before != asked:
        await _close(session, before, "The emails say something else now")
    meeting.state, meeting.decision_id = "asking" if asked else "left", asked


async def _end(session: AsyncSession, meeting: MailMeeting, state: str, why: str) -> None:
    if meeting.decision_id is not None:
        await _close(session, meeting.decision_id, why)
    meeting.state = state


async def _close(session: AsyncSession, decision_id: UUID, why: str) -> None:
    await execute(session, CloseMeetingCard(decision_id=decision_id, why=why), actor=Actor.JESS)


async def _ask(held: HeldRun, meeting: MailMeeting, when: When, found: Found) -> None:
    """One card with the event and its invitation, or at once where a rule of yours names them all."""
    effect = CreateEventWithGuests(
        connection=found.connection,
        space_id=found.space_id,
        calendar=found.calendar,
        zone=found.zone.key,
        name=meeting.title,
        calendar_name=found.calendar_name,
        place=meeting.place,
        starts=EventTime(at=when.starts_at),
        ends=EventTime(at=when.ends_at),
        guests=tuple(
            Recipient(address=address, name=name.strip()[:200] or None)
            for address, name in zip(meeting.people, meeting.names, strict=True)
        ),
    )
    asked = None
    try:
        acted = await act(held.work(_COMMANDS), held.client, effect)
        asked = acted.card.id if acted.card else None
        state = "asked"
    except DeclinedError, EffectFailedError:
        state = "left"
    async with held.work(_COMMANDS).transaction() as session:
        kept = await session.get_one(MailMeeting, meeting.id)
        if kept.decision_id is not None and kept.decision_id != asked:
            await _close(session, kept.decision_id, "The emails say something else now")
        kept.state, kept.decision_id = state, asked
