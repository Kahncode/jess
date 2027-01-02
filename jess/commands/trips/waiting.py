"""
What waits until you are home (features §7b): a task that can only be done there isn't planned during a trip.

Code says so of those with a place in your city (`placing`), and one typed call of the others (`wait_run`). It holds at
once, and one card for each trip lists them: you untick those you can do there. What you said stays so.
"""

import hashlib
import uuid
from collections.abc import Collection, Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.trip import WaitingTask, WaitsBeside
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.followers import follow_tables
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.items.create import example_item
from jess.commands.items.projects import project_of
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.runs.cards import as_markdown
from jess.commands.series import clock
from jess.commands.trips.cards import in_title
from jess.commands.trips.commands import TripView, example_trip, get_trip, list_trips
from jess.commands.zones import zone_or_utc
from jess.db.models import Decision, Item, PlannedBlock, Space
from jess.db.trip_models import Trip, TripItem
from jess.db.user import require_user

WAITS = "trips.waits"
# As many as an answer may leave out
MOST_LISTED = 100
_NAMED = 10
# Of a trip with no end yet
_FAR = datetime.max.replace(tzinfo=UTC)


class Judged(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    item_id: UUID
    waits: bool
    # By where it is; None: by its title
    place_id: UUID | None = None


class HoldTasks(Command[int]):
    """What was judged of each. Those that wait lose their blocks during the trip. How many wait now that didn't."""

    command = "trips.hold"
    trip_id: UUID
    judged: tuple[Judged, ...]

    async def apply(self, session: AsyncSession) -> Done[int]:
        trip, row = await get_trip(session, self.trip_id, lock=True), TripItem
        open_ = select(Item.id).where(Item.id.in_([each.item_id for each in self.judged]))
        there = set((await session.execute(open_.where(Item.status.in_(OPEN_STATUSES)))).scalars())
        before = await _waiting(session, trip.id)
        owner = {"user_id": await require_user(session), "trip_id": trip.id}
        for each in (one for one in self.judged if one.item_id in there):
            new = insert(row).values(id=uuid.uuid7(), **owner, **each.model_dump())
            again = new.on_conflict_do_update(
                index_elements=["trip_id", "item_id"],
                set_={"waits": new.excluded.waits, "place_id": new.excluded.place_id},
                where=~row.yours,
            )
            await session.execute(again)
        held = {item.id for item in await _waiting(session, trip.id)} - {item.id for item in before}
        await keep_off(session, trip, held)
        return Done(f"{_tasks(len(held))} until you're back from {trip.place}", len(held))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Pick up the keys")
        return cls(trip_id=(await example_trip(session)).id, judged=(Judged(item_id=item.id, waits=True),))


def _tasks(number: int) -> str:
    return "1 task waits" if number == 1 else f"{number} tasks wait"


async def _waiting(session: AsyncSession, trip_id: UUID, *, yours: bool | None = None) -> list[Item]:
    """The open tasks that wait for home, those due first before the others."""
    query = select(Item).join(TripItem, TripItem.item_id == Item.id)
    query = query.where(TripItem.trip_id == trip_id, TripItem.waits, Item.status.in_(OPEN_STATUSES))
    if yours is not None:
        query = query.where(TripItem.yours.is_(yours))
    return list((await session.execute(query.order_by(Item.due.nulls_last(), Item.id))).scalars())


async def keep_off(session: AsyncSession, trip: TripView, item_ids: Collection[UUID]) -> None:
    """Their times during the trip go. One due by its end is looked at anew, as it is to be done before you leave."""
    from jess.commands.planning.arriving import note_new  # noqa: PLC0415 - planning reads the trips
    from jess.commands.planning.freeing import free_times  # noqa: PLC0415

    if not item_ids:
        return
    await free_times(session, item_ids, trip.starts_at, trip.ends_at or _FAR)
    zone = await zone_or_utc(session)
    last = (trip.ends_at - timedelta(microseconds=1)).astimezone(zone).date() if trip.ends_at else date.max
    due = select(Item.id).where(Item.id.in_(item_ids), Item.due <= last).order_by(Item.id)
    for item_id in (await session.execute(due)).scalars():
        await note_new(session, item_id)


async def _follow_dates(session: AsyncSession) -> None:
    """A trip that got longer, or moved, or is back by an undo: what waits for home is planned in none of its days."""
    block = PlannedBlock
    for trip in await list_trips(session):
        ends_at = trip.ends_at or _FAR
        if ends_at <= clock.now() or not (waiting := [each.id for each in await _waiting(session, trip.id)]):
            continue
        there = block.starts_at > clock.now(), block.ends_at > trip.starts_at, block.starts_at < ends_at
        planned = select(block.item_id).where(block.item_id.in_(waiting), *there, ~block.pinned)
        await keep_off(session, trip, set((await session.execute(planned)).scalars()))


class _About(BaseModel):
    """What code keeps with the card: a trip, and the tasks it lists."""

    trip_id: UUID
    listed: tuple[UUID, ...]


async def _about(session: AsyncSession, decision_id: UUID) -> _About:
    about = select(Decision.about).where(Decision.id == decision_id, Decision.kind == WAITS)
    return _About.model_validate((await session.execute(about)).scalar_one())


class AnswerWaits(Command[None]):
    """
    Your answer on those a card lists: those you left out are planned on the trip, and the others wait.

    One that no longer waits isn't shown, so you said nothing of it.
    """

    command = "trips.answer_waits"
    only_yours = True
    decision_id: UUID
    # False: none of them waits
    confirmed: bool
    left_out: tuple[UUID, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        from jess.commands.planning.arriving import note_new  # noqa: PLC0415 - as above

        about, row = await _about(session, self.decision_id), TripItem
        trip = await get_trip(session, about.trip_id, lock=True)
        shown = {each.id for each in await _waiting(session, trip.id)} & set(about.listed)
        freed = sorted(shown & set(self.left_out) if self.confirmed else shown)
        answered = update(row).where(row.trip_id == trip.id, row.item_id.in_(shown))
        await session.execute(answered.values(yours=True, waits=row.item_id.not_in(freed)))
        for item_id in freed:
            await note_new(session, item_id)
        left = len(shown) - len(freed)
        return Done(f"{_tasks(left) if left else 'Nothing waits'} until you're back from {trip.place}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        hold = await HoldTasks.example(session)
        await execute(session, hold, actor=Actor.JESS)
        card = await waits_card(session, hold.trip_id)
        assert card is not None  # noqa: S101 - one waits
        raised = (await execute(session, card, actor=Actor.JESS)).value
        assert raised is not None  # noqa: S101 - a new matter
        return cls(decision_id=raised.id, confirmed=True, left_out=tuple(each.item_id for each in hold.judged))


async def named(session: AsyncSession, items: Iterable[Item]) -> list[WaitingTask]:
    spaces = {each.id: each.name for each in await session.execute(select(Space.id, Space.name))}
    return [
        WaitingTask(
            item_id=each.id,
            title=each.title,
            where=await project_of(session, each.parent_id) or spaces[each.space_id],
        )
        for each in items
    ]


class TripWaits(DecisionKind):
    name = WAITS
    template = Template.CONFIRM
    words = CardWords.ITEMS

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ConfirmAnswer):
            return None
        return AnswerWaits(decision_id=card.id, confirmed=answer.confirmed, left_out=answer.left_out or ())

    async def beside(self, session: AsyncSession, card: DecisionView) -> WaitsBeside | None:
        about = await _about(session, card.id)
        found = {each.id: each for each in await _waiting(session, about.trip_id)}
        listed = [found[item_id] for item_id in about.listed if item_id in found]
        return WaitsBeside(trip_id=about.trip_id, items=await named(session, listed))


register_kind(TripWaits())


async def waits_card(session: AsyncSession, trip_id: UUID) -> RaiseDecision | None:
    """On those you said nothing of yet. None: there is none."""
    trip = await get_trip(session, trip_id)
    listed = (await _waiting(session, trip.id, yours=False))[:MOST_LISTED]
    if not listed:
        return None
    ids = [each.id for each in listed]
    names = [f'"{each.title}"' for each in listed[:_NAMED]]
    more = len(listed) - len(names)
    line = f"They can't be done there: {', '.join(names)}{f', and {more} more' if more else ''}."
    return RaiseDecision(
        kind=WAITS,
        matter_key=f"{WAITS}:{trip.id}",
        material=hashlib.sha256(repr(sorted(ids)).encode()).hexdigest(),
        payload=ConfirmPayload(
            title=f"{_tasks(len(listed))} until you're back from {in_title(trip.place)}",
            line=as_markdown(f"{line} I plan nothing of them before."),
            yes_label="Good",
            no_label="Plan them there",
        ),
        decide_by=max(clock.now(), trip.starts_at),
        expires_at=trip.ends_at,
        about={"trip_id": str(trip.id), "listed": [str(each) for each in ids]},
    )


async def is_outdated(session: AsyncSession, card: RaiseDecision) -> bool:
    """Whether the open card for the trip lists others than this one. False: none is open."""
    query = select(Decision.material).where(Decision.matter_key == card.matter_key)
    asked = (await session.execute(query.where(Decision.state == DecisionState.OPEN))).scalar_one_or_none()
    return asked is not None and asked != card.material


async def _close_over(session: AsyncSession) -> None:
    """The cards of a trip that is gone or over, or on which nothing waits any more."""
    query = select(Decision).where(Decision.kind == WAITS, Decision.state == DecisionState.OPEN).order_by(Decision.id)
    for card in (await session.execute(query.with_for_update())).scalars().all():
        trip_id = _About.model_validate(card.about).trip_id
        on = select(Trip.id).where(Trip.id == trip_id, or_(Trip.ends_at.is_(None), Trip.ends_at > clock.now()))
        if (await session.execute(on)).first() and await _waiting(session, trip_id, yours=False):
            continue
        # Never a no: it is no longer a question. Asked again if they wait after all
        await close(session, card, DecisionState.EXPIRED, None)
        await session.execute(update(Decision).where(Decision.id == card.id).values(material=""))


follow_tables({"trips", "trip_items"}, _follow_dates)
follow_tables({"trips", "trip_items"}, _close_over)
