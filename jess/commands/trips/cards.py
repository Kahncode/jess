"""
The cards about trips (features §7b, §9b). Until a yes, nothing of a trip exists: no time of yours moves.

- `trips.found`: a trip in your calendar. Plan there in its time, keep home's time, or you aren't going.
- `trips.changed`: new events make a trip of yours longer, shorter, or at other times.
- `trips.moved`: a flight of a trip moved, and the trip with it. It only tells, and can put the trip back.
- `trips.off`: everything of a trip is gone from your calendar.

What an answer does is read from what code kept with the card (`about`), never from its words.
"""

from collections.abc import Collection
from typing import Any, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.items.common import OPEN_STATUSES, Preset
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.runs.cards import as_markdown, day_words
from jess.commands.trips.commands import AddTrip, ChangeTrip, RemoveTrip, TripView, is_open_project
from jess.commands.trips.travels import Away, Part, PartOfTrip, days_away, same_clock
from jess.db.models import Decision, Item
from jess.db.trip_models import Trip

FOUND, CHANGED, MOVED, OFF = "trips.found", "trips.changed", "trips.moved", "trips.off"
THERE, HOME_TIME, NOT_GOING = "there", "home_time", "not_going"
CHANGE, LEAVE = "change", "leave"
GOOD, BACK = "good", "back"
GONE, STILL_ON = "gone", "still_on"
# Of a place in a title, which holds 120 characters: the longest has 55 of its own, or the place twice
_PLACE_IN_TITLE = 45


class FoundTrip(BaseModel):
    """A trip as code made it of the calendar's events: what a yes adds."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    place: str
    time_zone: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    base_address: str | None
    space_id: UUID
    # One of yours that seems to be for it. None: a new one is made
    project_id: UUID | None
    untrusted: bool
    events: tuple[PartOfTrip, ...]


class TripTimes(BaseModel):
    """A trip of yours, and the times it gets on a yes. `ends_at` None: as open as it was."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    trip_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None
    # None: as they are
    events: tuple[PartOfTrip, ...] | None = None


class AnswerTripCard(Command[TripView | None]):
    """What your answer to a card about a trip does."""

    command = "trips.answer"
    only_yours = True
    decision_id: UUID
    option: str

    async def apply(self, session: AsyncSession) -> Done[TripView | None]:
        card = await session.get_one(Decision, self.decision_id, populate_existing=True)
        command: Command[Any]
        if card.kind == FOUND:
            found = FoundTrip.model_validate(card.about)
            project_id = found.project_id
            if project_id is not None and not await is_open_project(session, project_id):
                project_id = None
            given = found.model_dump() | {"project_id": project_id, "home_time": self.option == HOME_TIME}
            command = AddTrip.model_validate(given)
        elif card.kind == OFF:
            command = RemoveTrip(trip_id=TripTimes.model_validate(card.about).trip_id)
        else:
            command = ChangeTrip.model_validate(TripTimes.model_validate(card.about).model_dump())
        done = await command.apply(session)
        return Done(done.summary, done.value)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        trip = await AddTrip.example(session)
        assert trip.ends_at is not None and trip.space_id is not None  # noqa: S101, PT018 - the example's
        kept = trip.model_dump(exclude={"home_time"}) | {"untrusted": True}
        card = found_card(FoundTrip.model_validate(kept), ZoneInfo("Europe/Paris"), None, trip.starts_at)
        raised = (await execute(session, card, actor=Actor.JESS)).value
        assert raised is not None  # noqa: S101 - a new matter
        return cls(decision_id=raised.id, option=THERE)


class TripCard(DecisionKind):
    template = Template.CHOOSE
    # The answers that do something
    acts: frozenset[str]

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if isinstance(answer, ChooseAnswer) and answer.option in self.acts:
            return AnswerTripCard(decision_id=card.id, option=answer.option)
        return None


class TripFound(TripCard):
    name = FOUND
    acts = frozenset({THERE, HOME_TIME})

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        if isinstance(answer, ChooseAnswer) and answer.option == NOT_GOING:
            return "I leave your calendar as it is, and won't ask about this one again."
        return None


class TripChanged(TripCard):
    name = CHANGED
    acts = frozenset({CHANGE})


class TripMoved(TripCard):
    name = MOVED
    acts = frozenset({BACK})
    undated = "It only tells: the trip moved already, with your calendar"


class TripOff(TripCard):
    name = OFF
    acts = frozenset({GONE})


for _kind in (TripFound(), TripChanged(), TripMoved(), TripOff()):
    register_kind(_kind)


def days_words(when: Away, parts: tuple[PartOfTrip, ...], home: ZoneInfo, there: ZoneInfo) -> str:
    """Such as "Mon 11/01 to Fri 15/01"."""
    first, last = days_away(when, parts, home, there)
    return f"{day_words(first)} to {day_words(last)}"


def in_title(place: str) -> str:
    """Cut short: a place may be as long as someone else wrote it, and a card's title may not."""
    return place if len(place) <= _PLACE_IN_TITLE else f"{place[: _PLACE_IN_TITLE - 1].rstrip()}…"


def matter_of(first_event: UUID) -> str:
    """A trip that is found is known by its first event, until you answer."""
    return f"{FOUND}:{first_event}"


def found_card(trip: FoundTrip, home: ZoneInfo, project: str | None, now: AwareDatetime) -> RaiseDecision:
    there, when = ZoneInfo(trip.time_zone), Away(starts_at=trip.starts_at, ends_at=trip.ends_at)
    days = days_words(when, trip.events, home, there)
    if same_clock(home, there, now):
        title = f"A trip to {in_title(trip.place)}, {days}?"
        options = [Option(key=THERE, label="Yes, a trip")]
    else:
        title = f"You're in {in_title(trip.place)} {days}: plan in its time?"
        options = [
            Option(key=THERE, label=f"Plan in {trip.place} time"),
            Option(key=HOME_TIME, label="Keep home time"),
        ]
    options.append(Option(key=NOT_GOING, label="I'm not going"))
    kept = f'I keep it under your project "{project}".' if project else "I make a project for it."
    return RaiseDecision(
        kind=FOUND,
        matter_key=matter_of(trip.events[0].event_id),
        material=f"{trip.time_zone}:{days}",
        payload=ChoosePayload(title=title, line=as_markdown(f"{_where_from(trip.events)} {kept}"), options=options),
        decide_by=max(now, trip.starts_at),
        expires_at=trip.ends_at,
        about=trip.model_dump(mode="json"),
    )


def _where_from(events: tuple[PartOfTrip, ...]) -> str:
    parts = {each.part for each in events}
    words = {Part.GOES: "the way there", Part.STAYS: "where you stay", Part.RETURNS: "the way back"}
    said = [words[part] for part in Part if part in parts]
    listed = said[0] if len(said) == 1 else f"{', '.join(said[:-1])} and {said[-1]}"
    return f"Your calendar has {listed}."


def changed_card(trip: TripView, to: TripTimes, days: str, now: AwareDatetime) -> RaiseDecision:
    return RaiseDecision(
        kind=CHANGED,
        matter_key=f"{CHANGED}:{trip.id}",
        material=days,
        payload=ChoosePayload(
            title=f"Is your trip to {in_title(trip.place)} {days} now?",
            line="Your calendar says something else than when you said yes. Until you answer, the trip stays as it is.",
            options=[Option(key=CHANGE, label="Change the trip"), Option(key=LEAVE, label="Leave it")],
        ),
        decide_by=max(now, min(trip.starts_at, to.starts_at)),
        about=to.model_dump(mode="json"),
    )


def moved_card(was: TripView, days: str, material: str) -> RaiseDecision:
    return RaiseDecision(
        kind=MOVED,
        matter_key=f"{MOVED}:{was.id}",
        material=material,
        payload=ChoosePayload(
            title=f"Your trip to {in_title(was.place)} moved: {days}",
            line="Its flight or its stay moved in your calendar, so what follows your time moved with it.",
            options=[Option(key=GOOD, label="Good"), Option(key=BACK, label="Put it back")],
        ),
        expires_at=was.ends_at,
        about=TripTimes(trip_id=was.id, starts_at=was.starts_at, ends_at=was.ends_at).model_dump(mode="json"),
    )


def off_card(trip: TripView, now: AwareDatetime) -> RaiseDecision:
    return RaiseDecision(
        kind=OFF,
        matter_key=f"{OFF}:{trip.id}",
        payload=ChoosePayload(
            title=f"Is your trip to {in_title(trip.place)} off?",
            line="Its flights and its stay are gone from your calendar. Until you answer, the trip stays.",
            options=[Option(key=GONE, label="It's off"), Option(key=STILL_ON, label="I'm still going")],
        ),
        decide_by=max(now, trip.starts_at),
        about=TripTimes(trip_id=trip.id, starts_at=trip.starts_at, ends_at=trip.ends_at).model_dump(mode="json"),
    )


async def open_found(session: AsyncSession) -> list[tuple[Decision, FoundTrip]]:
    """The trips found that wait for your answer."""
    query = select(Decision).where(Decision.kind == FOUND, Decision.state == DecisionState.OPEN).order_by(Decision.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    return [(row, FoundTrip.model_validate(row.about)) for row in rows]


async def project_for(session: AsyncSession, place: str) -> tuple[UUID, str] | None:
    """An open project of yours with the place in its title, when there is one alone that no trip has."""
    query = select(Item.id, Item.title).where(Item.preset == Preset.PROJECT, Item.status.in_(OPEN_STATUSES))
    query, words = query.where(Item.id.not_in(select(Trip.project_id))), _words(place)
    named = [(each.id, each.title) for each in await session.execute(query) if _has(_words(each.title), words)]
    return named[0] if len(named) == 1 else None


def _words(text: str) -> list[str]:
    return "".join(each if each.isalnum() else " " for each in text.casefold()).split()


def _has(said: list[str], words: list[str]) -> bool:
    """As whole words: "Nice" isn't in "A nicer kitchen"."""
    return bool(words) and any(said[at : at + len(words)] == words for at in range(len(said)))


class CloseFoundTrips(Command[int]):
    """Close cards on trips that aren't so any more: no answer of yours, so a trip may be found anew. How many."""

    command = "trips.close_cards"
    decision_ids: tuple[UUID, ...]

    async def apply(self, session: AsyncSession) -> Done[int]:
        query = select(Decision).where(Decision.id.in_(self.decision_ids), Decision.kind == FOUND)
        query = query.where(Decision.state == DecisionState.OPEN).order_by(Decision.id).with_for_update()
        rows = (await session.execute(query)).scalars().all()
        for row in rows:
            await close(session, row, DecisionState.EXPIRED, None)
        return Done("Your calendar says something else of a trip now", len(rows))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(decision_ids=((await AnswerTripCard.example(session)).decision_id,))


async def was_closed_by_code(session: AsyncSession, matter: str) -> bool:
    """Whether the last card on it closed without you, as its events changed: the same trip may then be asked again."""
    query = select(Decision.state).where(Decision.matter_key == matter).order_by(Decision.id.desc()).limit(1)
    return (await session.execute(query)).scalar_one_or_none() == DecisionState.EXPIRED


async def settled_events(session: AsyncSession) -> set[UUID]:
    """The events of the trips you answered about, or dismissed: none is asked about again."""
    closed = (DecisionState.ANSWERED, DecisionState.DISMISSED)
    query = select(Decision.about).where(Decision.kind == FOUND, Decision.state.in_(closed))
    found = (await session.execute(query)).scalars()
    return {each.event_id for about in found for each in FoundTrip.model_validate(about).events}


async def close_found(session: AsyncSession, decision_ids: Collection[UUID]) -> None:
    if decision_ids:
        await execute(session, CloseFoundTrips(decision_ids=tuple(decision_ids)), actor=Actor.JESS)
