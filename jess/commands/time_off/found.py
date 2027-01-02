"""
The card that asks whether an event of yours is time off (features §7b): `time_off.found`, once for each event.

Code writes it, from the event alone. Your answer makes you off in these spaces, at the event's times as they are then,
and its undo takes that back. Your event itself never changes.
"""

from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any, Self
from uuid import UUID, uuid7

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.own_events.saying import day_name, named, plain
from jess.commands.spaces import CreateSpace
from jess.commands.time_off.candidates import may_be_time_off
from jess.commands.time_off.rows import When, off_in, tie
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.models import Decision, Space
from jess.db.time_off_models import TimeOffLook
from jess.db.user import require_user

KIND = "time_off.found"
# The card of the rules (`jess.commands.proposals.time_off`)
RULES_KIND = "time_off.rules"
_MOST_NAMED = 2
_NAME = 40


class OffIn(StrEnum):
    EVERYWHERE = "everywhere"
    # The space of the account the event is in
    HERE = "here"


_JUST_AN_EVENT = "event"


class EventGoneError(CommandError):
    code = "event_gone"

    def __init__(self) -> None:
        super().__init__("This event is no longer in your calendar, or is time off already")


class AnswerFound(Command[None]):
    command = "time_off.answer"
    look_id: UUID
    off_in: OffIn

    async def apply(self, session: AsyncSession) -> Done[None]:
        look = (await session.execute(select(TimeOffLook).where(TimeOffLook.id == self.look_id))).scalar_one_or_none()
        found = await may_be_time_off(session, await database_now(session), look) if look else []
        if not found:
            raise EventGoneError
        event, calendar_id, space_id = found[0]
        everywhere = self.off_in is OffIn.EVERYWHERE
        spaces = list((await session.execute(select(Space.id))).scalars()) if everywhere else [space_id]
        await tie(session, spaces, calendar_id, event.external_id, When.of(event))
        said = f"You're off {await off_in(session, spaces)} during {named(event.title)}"
        return Done(said, None, space_id=None if everywhere else space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.connections.commands import SaveCalendars  # noqa: PLC0415 - for the example alone

        saved = await SaveCalendars.example(session)
        await execute(session, saved, actor=Actor.JESS)
        calendar_id = await _example_event(session, saved.connection_id)
        look_id, user_id = uuid7(), await require_user(session)
        look = {"calendar_id": calendar_id, "event_id": "example", "title": "Ski week", "looks_off": True}
        await session.execute(insert(TimeOffLook).values(id=look_id, user_id=user_id, **look))
        return cls(look_id=look_id, off_in=OffIn.HERE)


async def _example_event(session: AsyncSession, connection_id: UUID) -> str:
    from jess.db.connection_models import CalendarRow  # noqa: PLC0415 - for the example alone

    query = select(CalendarRow).where(CalendarRow.connection_id == connection_id, CalendarRow.main)
    calendar = (await session.execute(query)).scalar_one()
    days = {"starts_on": date(2099, 2, 3), "ends_on": date(2099, 2, 11)}
    words = {"title": "Ski week", "description": "", "place": "", "etag": "1"}
    flags = {"busy": True, "made_by_jess": False, "untrusted": False, "status": "confirmed", "kind": "normal"}
    ids = {"id": uuid7(), "user_id": calendar.user_id, "calendar_id": calendar.id, "external_id": "example"}
    await session.execute(insert(CalendarEventRow).values(**ids, **days, **words, **flags))
    return calendar.external_id


class TimeOffFound(DecisionKind):
    name = KIND
    template = Template.CHOOSE
    # Only an event you wrote yourself is asked about
    words = CardWords.OURS

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer) or answer.option == _JUST_AN_EVENT:
            return None
        return AnswerFound(look_id=UUID(card.matter_key.partition(":")[2]), off_in=OffIn(answer.option))


register_kind(TimeOffFound())


async def card_for(
    session: AsyncSession, look_id: UUID, event: CalendarEventRow, space_id: UUID, now: datetime
) -> RaiseDecision:
    zone = await zone_or_utc(session)
    starts_at, ends_at = times_of(event, zone)
    first, last = (each.astimezone(zone).date() for each in (starts_at, ends_at - timedelta(microseconds=1)))
    names = dict((await session.execute(select(Space.id, Space.name).order_by(Space.created_at, Space.id))).all())
    here = _short(names[space_id])
    options = [Option(key=OffIn.HERE, label=f"Only off {here}" if len(names) > 1 else f"Yes, off {here}")]
    if len(names) > 1:
        every = " and ".join(map(_short, names.values())) if len(names) == _MOST_NAMED else "everything"
        options.insert(0, Option(key=OffIn.EVERYWHERE, label=f"Off {every}"))
    options.append(Option(key=_JUST_AN_EVENT, label="No, just an event"))
    when = f"It is on {day_name(first)}" if first == last else f"It goes from {day_name(first)} to {day_name(last)}"
    return RaiseDecision(
        kind=KIND,
        # No material: whatever becomes of the event, it is asked about once
        matter_key=f"{KIND}:{look_id}",
        payload=ChoosePayload(
            title=f"Is {named(event.title)} time off?",
            line=f"{when}. I plan nothing for what you're off from.",
            options=options,
        ),
        decide_by=max(now, starts_at),
        expires_at=ends_at,
    )


def _short(name: str) -> str:
    name = plain(name)
    return name if len(name) <= _NAME else f"{name[: _NAME - 1].rstrip()}…"


class CloseFound(Command[None]):
    """The event is gone, or is time off already: there is nothing left to ask. It is no answer of yours."""

    command = "time_off.close_found"
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(Decision).where(
            Decision.id == self.decision_id, Decision.kind.in_((KIND, RULES_KIND)), Decision.state == DecisionState.OPEN
        )
        if (row := (await session.execute(query.with_for_update())).scalar_one_or_none()) is not None:
            await close(session, row, DecisionState.DISMISSED, None)
        return Done("An event I asked about is gone, or is time off already", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, CreateSpace(name="Example"), actor=Actor.YOU)
        payload = ChoosePayload(
            title='Is "Ski week" time off?',
            options=[Option(key=OffIn.HERE, label="Yes"), Option(key=_JUST_AN_EVENT, label="No, just an event")],
        )
        now = await database_now(session)
        asked = RaiseDecision(kind=KIND, matter_key=f"{KIND}:{uuid7()}", payload=payload, decide_by=now)
        card = (await execute(session, asked, actor=Actor.JESS)).value
        assert card is not None  # noqa: S101 - it was never asked
        return cls(decision_id=card.id)


async def follow_cards(session: AsyncSession, now: datetime) -> None:
    """After a sync: an open card says what its event says now, and closes once there is nothing to ask."""
    query = select(Decision).where(Decision.kind == KIND, Decision.state == DecisionState.OPEN).order_by(Decision.id)
    for card in (await session.execute(query.execution_options(populate_existing=True))).scalars().all():
        look = await session.get(TimeOffLook, UUID(card.matter_key.partition(":")[2]))
        found = await may_be_time_off(session, now, look) if look else []
        if look is None or not found:
            await execute(session, CloseFound(decision_id=card.id), actor=Actor.JESS)
            continue
        event, _, space_id = found[0]
        asked = await card_for(session, look.id, event, space_id, now)
        if asked.payload.model_dump(mode="json") != card.payload or asked.expires_at != card.expires_at:
            await execute(session, asked.model_copy(update={"again": True}), actor=Actor.JESS)
